"""Some width for a recording that is all but mono.

Widening multiplies what the sides already hold, so it does nothing to mono. This adds a quiet copy of
the centre to the sides instead, 11 ms late and without its low end. The copy has opposite signs left
and right, so the mono sum is exactly what it was. Off unless chosen, and the report says so.
"""
import numpy as np
from scipy import signal

from aud_2_sbd import constants


def width(x):
    """Side over mid (RMS) of a stereo stretch, 0 for mono."""
    x = np.asarray(x, dtype=np.float64)
    if x.ndim < 2 or x.shape[1] < 2:
        return 0.0
    mid, side = (x[:, 0] + x[:, 1]) / 2, (x[:, 0] - x[:, 1]) / 2
    return float(np.sqrt(np.mean(side ** 2)) / (np.sqrt(np.mean(mid ** 2)) + 1e-12))


def is_near_mono(w):
    return w < constants.PSEUDO_MONO_WIDTH


def process(block, sr):
    """Needs about 50 ms of audio before the part that is kept."""
    mid = block.mean(axis=1)
    d = int(constants.PSEUDO_DELAY_MS * sr / 1000)
    late = np.concatenate([np.zeros(d, dtype=mid.dtype), mid[:-d]]) if len(mid) > d else np.zeros_like(mid)
    late = signal.sosfilt(signal.butter(2, constants.PSEUDO_HIGHPASS_HZ, "highpass", fs=sr, output="sos"), late)
    side = (late * constants.PSEUDO_LEVEL).astype(np.float32)
    return np.stack([block[:, 0] + side, block[:, 1] - side], axis=1)
