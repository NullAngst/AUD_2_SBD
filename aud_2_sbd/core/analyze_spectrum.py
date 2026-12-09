"""Long-term average spectrum, 1/3-octave bands, and a resonance finder."""
import numpy as np
from scipy import signal

from aud_2_sbd import constants

THIRD_OCTAVES = np.array([25, 31.5, 40, 50, 63, 80, 100, 125, 160, 200, 250, 315, 400, 500, 630, 800, 1000,
                          1250, 1600, 2000, 2500, 3150, 4000, 5000, 6300, 8000, 10000, 12500, 16000, 20000])


def ltas(x, sr, nperseg=constants.ANALYSIS_NPERSEG, chunk_s=60.0):
    """Welch power spectrum of the mono mix, averaged over the whole file chunk by chunk."""
    n = int(chunk_s * sr)
    acc, count, f = None, 0, None
    for i in range(0, x.shape[0], n):
        m = np.asarray(x[i:i + n], dtype=np.float64).mean(axis=1)
        if len(m) < nperseg:
            continue
        f, p = signal.welch(m, sr, nperseg=nperseg)
        acc = p * len(m) if acc is None else acc + p * len(m)
        count += len(m)
    if acc is None:
        m = np.asarray(x, dtype=np.float64).mean(axis=1)
        f, p = signal.welch(m, sr, nperseg=min(nperseg, max(256, len(m))))
        return f, p
    return f, acc / count


def to_db(p):
    return 10 * np.log10(np.asarray(p) + 1e-20)


def smooth_fraction_octave(f, db, fraction=3):
    out = np.empty_like(db)
    for i, fc in enumerate(f):
        if fc <= 0:
            out[i] = db[i]
            continue
        lo, hi = fc / 2 ** (1 / (2 * fraction)), fc * 2 ** (1 / (2 * fraction))
        m = (f >= lo) & (f <= hi)
        out[i] = db[m].mean() if m.any() else db[i]
    return out


def third_octave_bands(f, p, sr):
    bands = THIRD_OCTAVES[THIRD_OCTAVES < sr / 2 * 0.95]
    levels = []
    for fc in bands:
        lo, hi = fc / 2 ** (1 / 6), fc * 2 ** (1 / 6)
        m = (f >= lo) & (f < hi)
        levels.append(10 * np.log10(np.sum(p[m]) + 1e-20) if m.any() else -200.0)
    return bands, np.array(levels)


def normalize_mid(bands, levels):
    """Level-match two spectra by their 500 Hz to 2 kHz average."""
    m = (bands >= 500) & (bands <= 2000)
    return levels - levels[m].mean()


def resonances(f, p, min_hz=60.0, max_hz=8000.0, min_rise_db=4.0, top=8):
    """Narrow peaks standing above their 1/3-octave neighbourhood: candidates for notch bands."""
    db = to_db(p)
    smooth = smooth_fraction_octave(f, db, 3)
    narrow = smooth_fraction_octave(f, db, 24)
    rise = narrow - smooth
    band = (f >= min_hz) & (f <= max_hz)
    peaks, props = signal.find_peaks(np.where(band, rise, -99), height=min_rise_db, distance=8)
    order = np.argsort(props["peak_heights"])[::-1][:top]
    return [{"hz": float(f[peaks[i]]), "rise_db": float(props["peak_heights"][i])} for i in sorted(order)]
