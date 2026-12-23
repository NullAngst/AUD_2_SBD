"""A true-peak limiter that needs no plugin: used when LSP Plugins are not there, and by the limiter
guard to see how hard any limiter would have to work.

Peaks are read at 4x oversampling. The gain that keeps them at the ceiling is spread over a 5 ms
lookahead (a minimum filter, then a box average), so the attack is a ramp that ends at the peak, and
recovers over 80 ms. The gain never exceeds what the oversampled peak allows.

The recovery is the one loop numpy cannot do at once; numba compiles it (librosa needs numba too, so
nothing new to install).
"""
import numpy as np
from numba import njit
from scipy import signal
from scipy.ndimage import minimum_filter1d, uniform_filter1d

from aud_2_sbd import constants

PAD = 64        # samples of context the oversampling filter needs on each side


@njit(nogil=True)
def _release(target, coeff, state, out):
    g = state
    for i in range(len(target)):
        g = 1.0 - (1.0 - g) * coeff
        if target[i] < g:
            g = target[i]
        out[i] = g
    return g


def sample_peaks(x):
    """The highest of the 4x oversampled points at each sample, over both channels."""
    u = np.abs(signal.resample_poly(np.asarray(x, dtype=np.float32), 4, 1, axis=0)).max(axis=1)
    return u.reshape(-1, 4).max(axis=1)


def _coeff(sr, release_ms):
    return float(np.exp(-1.0 / (release_ms * sr / 1000)))


def target_gain(peaks, sr, ceiling_db, lookahead_ms=constants.LIMITER_LOOKAHEAD_MS):
    """Gain with the lookahead ramp, before the release. Good from half a lookahead in from either end."""
    ceiling = 10 ** ((ceiling_db - constants.LIMITER_MARGIN_DB) / 20)
    need = np.minimum(1.0, ceiling / np.maximum(peaks, 1e-9)).astype(np.float32)
    n = max(int(lookahead_ms * sr / 1000) | 1, 3)
    ramp = uniform_filter1d(minimum_filter1d(need, n + 2, mode="nearest"), n, mode="nearest")
    return np.minimum(ramp, need).astype(np.float32)


class Limiter:
    """Streaming: the same number of frames out as in, `latency` samples late. Any block size gives the
    same output."""

    def __init__(self, sr, ceiling_db=constants.TRUE_PEAK_CEILING_DB, channels=2):
        self.sr, self.ceiling_db = sr, float(ceiling_db)
        self.side = PAD + (int(constants.LIMITER_LOOKAHEAD_MS * sr / 1000) | 1) + 4
        self.channels = channels
        self.reset()

    @property
    def latency(self):
        return self.side

    def reset(self):
        self.hist = np.zeros((2 * self.side, self.channels), dtype=np.float32)
        self.state = 1.0

    def process(self, block):
        x = np.concatenate([self.hist, np.asarray(block, dtype=np.float32)])
        n, m = len(block), self.side
        t = target_gain(sample_peaks(x), self.sr, self.ceiling_db)[m:m + n]
        g = np.empty(n, dtype=np.float32)
        self.state = _release(t, _coeff(self.sr, constants.LIMITER_RELEASE_MS), self.state, g)
        self.hist = x[n:].copy()
        return x[m:m + n] * g[:, None]


def peak_envelope(src, sr, factor=8, chunk_s=constants.STREAM_CHUNK_S, progress=None):
    """Oversampled peaks of a whole (memmapped) recording, the highest of every `factor` samples."""
    frames = src.shape[0]
    chunk = int(chunk_s * sr) // factor * factor
    out = []
    for a in range(0, frames, chunk):
        b = min(a + chunk, frames)
        lo, hi = max(a - PAD, 0), min(b + PAD, frames)
        p = sample_peaks(np.asarray(src[lo:hi], dtype=np.float32))[a - lo:a - lo + (b - a)]
        if len(p) % factor:
            p = np.pad(p, (0, factor - len(p) % factor))
        out.append(p.reshape(-1, factor).max(axis=1))
        if progress:
            progress(b / frames)
    return np.concatenate(out) if out else np.zeros(0, dtype=np.float32)


def gain_from_envelope(env, env_sr, gain_db, ceiling_db):
    """The limiter's gain over a peak envelope raised by gain_db (a number or one per point)."""
    raised = env * np.asarray(10 ** (np.asarray(gain_db, dtype=np.float32) / 20), dtype=np.float32)
    t = target_gain(raised, env_sr, ceiling_db)
    g = np.empty(len(t), dtype=np.float32)
    _release(t, _coeff(env_sr, constants.LIMITER_RELEASE_MS), 1.0, g)
    return g
