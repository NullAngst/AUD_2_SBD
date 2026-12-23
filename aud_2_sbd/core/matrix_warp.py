"""Render a source onto the timeline through its time map.

The map is piecewise linear, so each segment between knots is resampled with soxr at its
own ratio (pitch follows timing, the way a clock error behaves) and the segments are
crossfaded over a few ms where they meet. Output and weights go to memmaps, so length is
limited by disk, not RAM.
"""
from pathlib import Path

import numpy as np
import soxr

from aud_2_sbd import constants
from aud_2_sbd.core import working_file


def timeline_frames(runs_by_source, sr, extra_s=1.0):
    end = 0.0
    for runs in runs_by_source:
        for r in runs:
            end = max(end, r["knots_v"][-1])
    return int(np.ceil((end + extra_s) * sr))


def split_long(runs, max_s):
    """Extra knots on the same straight line every max_s seconds of source, so no piece resampled at
    once is longer than that. A 2-hour file in one piece needs gigabytes; the map is unchanged."""
    out = []
    for r in runs:
        kt, kv = list(r["knots_t"]), list(r["knots_v"])
        nt, nv = [kt[0]], [kv[0]]
        for k in range(len(kt) - 1):
            n = int((kt[k + 1] - kt[k]) // max_s)
            for j in range(1, n + 1):
                f = j * max_s / (kt[k + 1] - kt[k])
                if f < 1 - 1e-9:
                    nt.append(kt[k] + f * (kt[k + 1] - kt[k])); nv.append(kv[k] + f * (kv[k + 1] - kv[k]))
            nt.append(kt[k + 1]); nv.append(kv[k + 1])
        out.append(dict(r, knots_t=nt, knots_v=nv))
    return out


def render(src, runs, sr, out_path, total_frames, delay_s=0.0, margin_s=constants.WARP_MARGIN_S, progress=None):
    """Warp src (frames x channels, source time) onto the timeline. Returns (audio memmap, coverage path).

    Coverage is stored as a float32 weight track next to the audio: 1 inside the source, 0 outside.
    """
    out_path = Path(out_path)
    channels = src.shape[1]
    acc, acc_tmp = working_file.create(out_path, total_frames, channels)
    acc[:] = 0.0
    wpath = out_path.with_name(out_path.stem + "_weight.npy")
    wsum, w_tmp = working_file.create(wpath, total_frames, 1)
    wsum[:] = 0.0
    m = int(margin_s * sr)
    runs = split_long(runs, constants.WARP_PIECE_S)
    segments = [(r, k) for r in runs for k in range(len(r["knots_t"]) - 1)]
    for n_done, (r, k) in enumerate(segments):
        kt, kv = r["knots_t"], r["knots_v"]
        t0, t1 = kt[k], kt[k + 1]
        v0, v1 = kv[k] + delay_s, kv[k + 1] + delay_s
        if t1 <= t0:
            continue
        ratio = (v1 - v0) / (t1 - t0)
        s0 = max(0, int(round(t0 * sr)) - m)
        s1 = min(src.shape[0], int(round(t1 * sr)) + m)
        if s1 - s0 < 16:
            continue
        y = soxr.resample(np.ascontiguousarray(src[s0:s1], dtype=np.float32), sr, sr * ratio, quality="VHQ")
        o0 = int(round((v0 + (s0 / sr - t0) * ratio) * sr))
        n = len(y)
        w = np.ones(n, dtype=np.float32)
        ramp = min(2 * m, n // 2)
        if ramp > 0:
            if k > 0:
                w[:ramp] = np.linspace(0, 1, ramp, dtype=np.float32)
            if k < len(kt) - 2:
                w[-ramp:] = np.linspace(1, 0, ramp, dtype=np.float32)
        # trim the outer margins of a run's first and last segment, so the run ends where it should
        if k == 0:
            cut = int(round((t0 * sr - s0) * ratio))
            w[:cut] = 0.0
        if k == len(kt) - 2:
            cut = int(round((s1 - t1 * sr) * ratio))
            if cut > 0:
                w[-cut:] = 0.0
        a, b = max(o0, 0), min(o0 + n, total_frames)
        if b > a:
            acc[a:b] += y[a - o0:b - o0] * w[a - o0:b - o0, None]
            wsum[a:b, 0] += w[a - o0:b - o0]
        if progress:
            progress((n_done + 1) / len(segments))
    block = 1 << 20
    for i in range(0, total_frames, block):
        ws = np.asarray(wsum[i:i + block, 0])
        covered = ws > 1e-6
        if covered.any():
            part = np.asarray(acc[i:i + block])
            part[covered] /= ws[covered, None]
            acc[i:i + block] = part
        wsum[i:i + block, 0] = covered.astype(np.float32)
    audio = working_file.finish(acc, acc_tmp, out_path)
    working_file.finish(wsum, w_tmp, wpath)
    return audio, wpath


def edge_fades(audio_path, weight_path, sr, fade_s=0.01):
    """Short fades where a source starts or stops, so nothing clicks."""
    from scipy.ndimage import uniform_filter1d
    audio = np.load(audio_path, mmap_mode="r+")
    weight = np.load(weight_path, mmap_mode="r")
    k = max(1, int(fade_s * sr))
    block = 1 << 20
    for i in range(0, audio.shape[0], block):
        a, b = max(0, i - k), min(audio.shape[0], i + block + k)
        cov = np.asarray(weight[a:b, 0])
        g = np.minimum(uniform_filter1d(cov, size=2 * k + 1), cov)[i - a:i - a + min(block, audio.shape[0] - i)]
        audio[i:i + len(g)] *= g[:, None]
    audio.flush()
