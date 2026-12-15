"""Line two recordings up by the shape of their spectra, for pairs whose waveforms share nothing.

GCC-PHAT (core/gcc_phat.py) needs the two waveforms to agree in phase. A soundboard against a
distant camera mic or a wobbly analog tape often never does: tested on a soundboard against the
audio of a VHS-sourced video, not one window in the whole show locked with GCC-PHAT, while this
matcher locked on about 90% of them with a median error of a fraction of a millisecond.

What survives a far mic, a room and tape flutter is where the notes are: the partials of voice
and guitar. Each recording becomes a log spectrogram (5 ms frames at 8 kHz, 250 Hz to 3.5 kHz),
with the slow level per band and the spectral tilt taken out so only the partials remain, and
the two are cross-correlated in time, summed over frequency.
"""
import numpy as np
from scipy import fft, signal
from scipy.ndimage import uniform_filter1d

from aud_2_sbd import constants

SR = constants.SPECTRAL_SR
HOP = constants.SPECTRAL_HOP
NPERSEG = constants.SPECTRAL_NPERSEG


def to_rate(x, sr):
    """Mono float32 at SPECTRAL_SR."""
    x = np.asarray(x, dtype=np.float32)
    if x.ndim == 2:
        x = x.mean(axis=1)
    if sr == SR:
        return x
    g = np.gcd(int(sr), SR)
    return signal.resample_poly(x, SR // g, int(sr) // g).astype(np.float32)


def to_rate_chunked(x, sr, scale=1.0, chunk_s=120.0):
    """Long (memmapped) audio to mono at SPECTRAL_SR in chunks, so a whole show never sits in RAM
    at full rate. scale stretches time (a source with a manual speed ratio)."""
    n = x.shape[0]
    step = int(chunk_s * sr)
    out = [to_rate(np.asarray(x[i:i + step]), sr) for i in range(0, n, step)]
    y = np.concatenate(out) if out else np.zeros(0, dtype=np.float32)
    if scale != 1.0 and len(y):
        y = np.interp(np.arange(int(len(y) * scale)) / scale, np.arange(len(y)), y).astype(np.float32)
    return y


def features(x):
    """Normalized log-spectrogram partials of mono audio at SPECTRAL_SR: (bins, frames)."""
    f, _, z = signal.stft(x, SR, nperseg=NPERSEG, noverlap=NPERSEG - HOP, boundary=None, padded=False)
    sel = (f >= constants.SPECTRAL_BAND_HZ[0]) & (f <= constants.SPECTRAL_BAND_HZ[1])
    a = np.log(np.abs(z[sel]) + 1e-5)
    a -= uniform_filter1d(a, constants.SPECTRAL_LEVEL_FRAMES, axis=1)   # slow level per band
    a -= uniform_filter1d(a, 9, axis=0)                                  # spectral tilt
    a /= a.std(axis=1, keepdims=True) + 1e-6
    return a


def match(ref, mov, search_s):
    """Where `mov` sits inside `ref`, both mono at SPECTRAL_SR, ref longer by 2 * search_s.
    Returns (lag in seconds, positive meaning mov's content sits later in ref; quality, the
    peak's height over the best peak more than 100 ms away, both above the median)."""
    a, b = features(ref), features(mov)
    m = a.shape[1] - b.shape[1]
    if m < 2 or b.shape[1] < 8:
        return 0.0, 0.0
    n = fft.next_fast_len(a.shape[1] + b.shape[1])
    c = fft.irfft((fft.rfft(a, n, axis=1) * np.conj(fft.rfft(b, n, axis=1))).sum(axis=0), n)[:m + 1]
    k = int(np.argmax(c))
    d = 0.0
    if 0 < k < m:
        y0, y1, y2 = c[k - 1], c[k], c[k + 1]
        den = y0 - 2 * y1 + y2
        d = 0.5 * (y0 - y2) / den if den != 0 else 0.0
    others = c.copy()
    guard = int(0.1 * SR / HOP)
    others[max(0, k - guard):k + guard + 1] = -np.inf
    med = float(np.median(c))
    best_other = float(others.max()) if np.isfinite(others).any() else med
    q = (float(c[k]) - med) / max(best_other - med, 1e-9)
    return (k + d) * HOP / SR - search_s, q


def delay(ref, mov, sr, search):
    """Same shape as gcc_phat.delay: ref is mov's window widened by `search` samples each side, both
    at rate sr. Returns (lag in samples at sr, locked)."""
    r = to_rate(ref, sr)
    m = to_rate(mov, sr)
    lag, q = match(r, m, search / sr)
    return lag * sr, q >= constants.SPECTRAL_MIN_QUALITY


def similarity(ref, mov, search_s):
    """Best normalized correlation of mov's features inside ref (ref longer by 2 * search_s), 0..1.
    Used to compare two candidate alignments of the same short window."""
    a, b = features(ref), features(mov)
    m = a.shape[1] - b.shape[1]
    if m < 0 or b.shape[1] < 4:
        return 0.0
    nb = np.sqrt((b ** 2).sum())
    best = 0.0
    for k in range(m + 1):
        w = a[:, k:k + b.shape[1]]
        best = max(best, float((w * b).sum() / (np.sqrt((w ** 2).sum()) * nb + 1e-9)))
    return best
