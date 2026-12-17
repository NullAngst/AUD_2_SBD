"""Loudness (BS.1770 integrated LUFS), true peak, and noise floor, in float32 chunks.

pyloudnorm supplies the K-weighting filter coefficients; the measuring runs here in chunks,
since pyloudnorm on a full show makes several 64-bit copies and runs out of memory.
"""
import numpy as np
import pyloudnorm as pyln
from scipy import signal

BLOCK_S = 0.4
STEP_S = 0.1


def k_weighting_sos(sr):
    meter = pyln.Meter(sr)
    return np.vstack([signal.tf2sos(f.b, f.a) for f in meter._filters.values()])


def block_powers(x, sr, chunk=1 << 21, block_s=BLOCK_S):
    """Mean-square K-weighted power of block_s blocks (400 ms by default) every 100 ms, summed over channels.

    Works from 100 ms sub-block sums carried across chunks, so memory stays flat for any length.
    """
    sos = k_weighting_sos(sr)
    step = int(STEP_S * sr)
    per_block = int(round(block_s / STEP_S))
    frames, channels = x.shape
    subs_all = None
    for c in range(channels):
        zi = np.zeros((sos.shape[0], 2))
        leftover = np.zeros(0)
        subs = []
        for i in range(0, frames, chunk):
            y, zi = signal.sosfilt(sos, np.asarray(x[i:i + chunk, c], dtype=np.float64), zi=zi)
            sq = np.concatenate([leftover, y * y])
            whole = len(sq) // step
            if whole:
                subs.append(sq[:whole * step].reshape(whole, step).sum(axis=1))
            leftover = sq[whole * step:]
        subs = np.concatenate(subs) if subs else np.zeros(0)
        subs_all = subs if subs_all is None else subs_all + subs
    if subs_all is None or len(subs_all) < per_block:
        return np.zeros(0)
    window = np.convolve(subs_all, np.ones(per_block), mode="valid")
    return window / (per_block * step)


def integrated_from_powers(z):
    if len(z) == 0:
        return -np.inf
    lk = -0.691 + 10 * np.log10(z + 1e-20)
    z1 = z[lk > -70]
    if len(z1) == 0:
        return -np.inf
    rel = -0.691 + 10 * np.log10(z1.mean()) - 10
    z2 = z1[(-0.691 + 10 * np.log10(z1 + 1e-20)) > rel]
    return float(-0.691 + 10 * np.log10(z2.mean())) if len(z2) else -np.inf


def integrated_lufs(x, sr):
    return integrated_from_powers(block_powers(x, sr))


def loudness_range(x, sr):
    """EBU R128 loudness range (LRA) in LU: the spread of 3 s short-term loudness between its 10th
    and 95th percentiles, gated at -70 LUFS and 20 LU under the gated mean."""
    z = block_powers(x, sr, block_s=3.0)
    if len(z) == 0:
        return float("nan")
    lk = -0.691 + 10 * np.log10(z + 1e-20)
    z1 = z[lk > -70]
    if len(z1) == 0:
        return float("nan")
    rel = -0.691 + 10 * np.log10(z1.mean()) - 20
    l2 = lk[(lk > -70) & (lk > rel)]
    if len(l2) < 2:
        return 0.0
    return float(np.percentile(l2, 95) - np.percentile(l2, 10))


def true_peak_db(x, chunk_s=30.0, sr=48000):
    """4x oversampled peak, chunk by chunk."""
    x = np.asarray(x) if not hasattr(x, "shape") else x
    peak = 0.0
    n = int(chunk_s * sr)
    for i in range(0, x.shape[0], n):
        seg = np.asarray(x[max(0, i - 32):i + n + 32], dtype=np.float32)
        if len(seg) < 8:
            continue
        peak = max(peak, float(np.max(np.abs(signal.resample_poly(seg, 4, 1, axis=0)))))
    return 20 * np.log10(peak) if peak > 0 else -np.inf


def sample_peak_db(x, chunk=1 << 21):
    peak = 0.0
    for i in range(0, x.shape[0], chunk):
        peak = max(peak, float(np.max(np.abs(np.asarray(x[i:i + chunk])))))
    return 20 * np.log10(peak) if peak > 0 else -np.inf


def noise_floor_db(x, sr, window_s=0.5):
    """Quietest non-silent half second, in dBFS RMS."""
    n = int(window_s * sr)
    best = np.inf
    for i in range(0, x.shape[0] - n, n):
        r = float(np.sqrt(np.mean(np.asarray(x[i:i + n], dtype=np.float64) ** 2)))
        if 1e-7 < r < best:
            best = r
    return 20 * np.log10(best) if np.isfinite(best) else -np.inf


def analyze(x, sr):
    return {
        "integrated_lufs": integrated_lufs(x, sr),
        "true_peak_db": true_peak_db(x, sr=sr),
        "sample_peak_db": sample_peak_db(x),
        "noise_floor_db": noise_floor_db(x, sr),
    }
