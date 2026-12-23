"""The long-term spectrum of a stretch of audio, smoothed to 1/3 octave, on one fixed frequency grid.

Shared by everything that compares how two stretches sound: tone match, level and tone across a set,
the release EQ and the recording cards.
"""
import numpy as np
from scipy import signal

from aud_2_sbd import constants

GRID_HZ = 20.0 * 2 ** (np.arange(0, 121) / 12)       # 20 Hz to 20.5 kHz in 1/12 octaves
NPERSEG = 16384
CHUNK_S = 30.0


def power(x, sr, start=0, end=None, every_s=0.0, window_s=0.0):
    """(f, mean power spectrum of the mono mix) over frames start..end. every_s with window_s: only
    window_s seconds out of every every_s, for a quick look at a whole show."""
    end = x.shape[0] if end is None else min(end, x.shape[0])
    n = int((window_s or CHUNK_S) * sr)
    step = int(every_s * sr) if every_s else n
    size = min(NPERSEG, max(end - start, 256))
    acc, weight = None, 0
    for i in range(start, end, step):
        block = np.asarray(x[i:min(i + n, end)], dtype=np.float64)
        block = block.mean(axis=1) if block.ndim == 2 else block
        if len(block) < size:
            if acc is not None or i + step < end:
                continue
            block = np.pad(block, (0, size - len(block)))
        f, p = signal.welch(block, sr, nperseg=size)
        acc = p * len(block) if acc is None else acc + p * len(block)
        weight += len(block)
    return f, acc / weight


def third_octave(f, p):
    """Power spectrum to dB on GRID_HZ, each point the mean power within 1/6 octave either side."""
    total = np.concatenate([[0.0], np.cumsum(p)])
    lo = np.searchsorted(f, GRID_HZ / 2 ** (1 / 6))
    hi = np.maximum(np.searchsorted(f, GRID_HZ * 2 ** (1 / 6)), lo + 1)
    lo, hi = np.minimum(lo, len(p) - 1), np.minimum(hi, len(p))
    return 10 * np.log10((total[hi] - total[lo]) / np.maximum(hi - lo, 1) + 1e-20)


def measure(x, sr, start=0, end=None, every_s=0.0, window_s=0.0):
    """dB on GRID_HZ for frames start..end of x."""
    return third_octave(*power(x, sr, start, end, every_s, window_s))


def average(spectra, weights):
    """Power average of several dB spectra."""
    w = np.asarray(weights, dtype=float)
    return 10 * np.log10((10 ** (np.asarray(spectra) / 10) * w[:, None]).sum(axis=0) / w.sum() + 1e-20)


def centred(diff, band=constants.TONE_CENTRE_HZ):
    """A difference curve moved so its median over the band is 0: it changes tone, not level."""
    sel = (GRID_HZ >= band[0]) & (GRID_HZ <= band[1])
    return diff - np.median(diff[sel])


def limited(diff, amount, cap_db, lo_hz, hi_hz, cut_db=None):
    """Scaled, capped, and eased to 0 over a third of an octave outside lo_hz..hi_hz."""
    out = np.clip(diff * amount, -(cap_db if cut_db is None else cut_db), cap_db)
    edge = np.clip(np.log2(GRID_HZ / lo_hz) * 3 + 1, 0, 1) * np.clip(np.log2(hi_hz / GRID_HZ) * 3 + 1, 0, 1)
    return out * edge


def fir(db, sr, taps=constants.SHAPE_FIR_TAPS):
    """Linear-phase filter for a curve on GRID_HZ. Its delay is (taps - 1) / 2 samples."""
    f = np.concatenate([[0.0], GRID_HZ[GRID_HZ < sr / 2 * 0.98], [sr / 2]])
    g = 10 ** (np.asarray(db)[:len(f) - 2] / 20)
    return signal.firwin2(taps, f, np.concatenate([[g[0]], g, [g[-1]]]), nfreqs=1 << 15 | 1, fs=sr).astype(np.float32)


def at(db, hz):
    return float(np.interp(np.log2(hz), np.log2(GRID_HZ), db))
