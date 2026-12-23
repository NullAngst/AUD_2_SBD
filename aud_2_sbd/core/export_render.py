"""Render the live chain over a whole recording, offline, with latency compensated, and write finished
audio to files. Loudness is not part of this render: core/export_master.py sets it for the whole
release after it.
"""
import numpy as np
import soundfile as sf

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
    """Chain output without the Loudness stage, same length as src, latency removed, into a float32 memmap."""
    live_settings = dict(live_settings or {}, loudness={"enabled": False})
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


def write_file(audio, sr, path, fmt, depth, start=0, end=None, seed=0, block=1 << 18):
    """Write frames [start, end) of finished audio (anything with a shape that slices to an array) to
    FLAC or WAV. The dither comes from one seeded generator, so a rerun writes the same bits."""
    end = audio.shape[0] if end is None else end
    rng = np.random.default_rng(seed)
    with sf.SoundFile(path, "w", int(sr), audio.shape[1], subtype=export_dither.subtype(fmt, depth), format=fmt) as f:
        for i in range(start, end, block):
            f.write(export_dither.apply(np.asarray(audio[i:min(i + block, end)], dtype=np.float32), depth, rng, fmt))
    return path


def depths_for(fmt):
    return constants.FLAC_DEPTHS if fmt == "FLAC" else constants.WAV_DEPTHS
