"""Snap a lane cursor to the nearest hit (drum, pick attack), so sync pins land on the same moment.

Looks within SNAP_WINDOW_S of the click for the sharpest rise in a 1 ms energy envelope of the
high-passed signal. High-passing keeps a bass note's swell from winning over the click of a stick.
Returns the click time unchanged when nothing in the window rises clearly above the background.
"""
import numpy as np
from scipy import signal

from aud_2_sbd import constants


def snap(audio, sr, t, window_s=None):
    window_s = constants.SNAP_WINDOW_S if window_s is None else window_s
    centre = int(round(t * sr))
    half = int(window_s * sr)
    a, b = max(0, centre - half), min(audio.shape[0], centre + half)
    if b - a < int(0.004 * sr):
        return t
    block = np.asarray(audio[a:b], dtype=np.float32)
    mono = block.mean(axis=1) if block.ndim == 2 else block
    sos = signal.butter(2, constants.SNAP_HIGHPASS_HZ, "high", fs=sr, output="sos")
    hp = signal.sosfilt(sos, mono)
    hop = max(1, int(0.001 * sr))
    k = len(hp) // hop
    if k < 4:
        return t
    energy = np.log10(np.square(hp[:k * hop]).reshape(k, hop).mean(axis=1) + 1e-10)
    rise = np.diff(energy)
    i = int(np.argmax(rise))
    if rise[i] < np.median(np.abs(rise)) * constants.SNAP_MIN_CONTRAST:
        return t
    return (a + (i + 1) * hop) / sr
