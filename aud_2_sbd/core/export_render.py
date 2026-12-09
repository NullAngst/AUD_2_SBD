"""Render the live chain over a whole recording, offline, with latency compensated.

Two passes when loudness is on: the first measures the chain's output without the loudness
gain, the second renders with the gain that hits the target.
"""
import numpy as np
import soundfile as sf
import soxr

from aud_2_sbd import constants
from aud_2_sbd.core import export_dither, level_meter, live_chain, working_file


def measure(src, sr, live_settings, ctx=None, progress=None, block=1 << 15, include_loudness=False):
    """Integrated LUFS of the chain's output, with the loudness stage left out unless asked for."""
    chain = live_chain.build(live_settings, sr, ctx, skip=() if include_loudness else ("loudness",))
    meter = level_meter.LevelMeter(sr)
    for i in range(0, src.shape[0], block):
        meter.feed(chain.process(np.asarray(src[i:i + block], dtype=np.float32)))
        if progress:
            progress(min((i + block) / src.shape[0], 1.0))
    return meter.integrated


def render(src, sr, live_settings, out_path, ctx=None, progress=None, block=1 << 15):
    """Chain output, same length as src, latency removed, into a float32 memmap."""
    latency = live_chain.measure_latency(live_settings, sr, ctx)
    chain = live_chain.build(live_settings, sr, ctx)
    frames, channels = src.shape
    out, tmp = working_file.create(out_path, frames, 2)
    written = -latency
    i = 0
    while written < frames:
        if i < frames:
            x = np.asarray(src[i:i + block], dtype=np.float32)
            if x.shape[1] == 1:
                x = np.repeat(x, 2, axis=1)
        else:
            x = np.zeros((block, 2), dtype=np.float32)
        y = chain.process(x)
        a = max(written, 0)
        skip = a - written
        n = min(len(y) - skip, frames - a)
        if n > 0:
            out[a:a + n] = y[skip:skip + n]
        written += len(y)
        i += block
        if progress:
            progress(min(max(written, 0) / frames, 1.0))
    return working_file.finish(out, tmp, out_path)


def write_file(rendered, sr, path, fmt, depth, out_sr=None, start=0, end=None, seed=0, block=1 << 18):
    """Write frames [start, end) of a rendered memmap to FLAC or WAV, resampling and dithering."""
    end = rendered.shape[0] if end is None else end
    out_sr = out_sr or sr
    rng = np.random.default_rng(seed)
    resampler = soxr.ResampleStream(sr, out_sr, rendered.shape[1], dtype="float32", quality="VHQ") \
        if out_sr != sr else None
    with sf.SoundFile(path, "w", int(out_sr), rendered.shape[1], subtype=export_dither.subtype(fmt, depth),
                      format=fmt) as f:
        for i in range(start, end, block):
            x = np.asarray(rendered[i:min(i + block, end)], dtype=np.float32)
            if resampler is not None:
                x = resampler.resample_chunk(x, last=i + block >= end)
            f.write(export_dither.apply(x, depth, rng, fmt))
    return path


def depths_for(fmt):
    return constants.FLAC_DEPTHS if fmt == "FLAC" else constants.WAV_DEPTHS
