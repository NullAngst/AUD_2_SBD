"""Streaming IIR filtering: scipy second-order sections with state carried between blocks."""
import numpy as np
from scipy import signal


class SosStream:
    def __init__(self, sos, channels=2):
        self.sos = np.asarray(sos, dtype=np.float64)
        self.channels = channels
        self.zi = np.zeros((self.sos.shape[0], 2, channels))

    def process(self, block):
        y, self.zi = signal.sosfilt(self.sos, np.asarray(block, dtype=np.float64), axis=0, zi=self.zi)
        return y.astype(np.float32)

    def reset(self):
        self.zi[:] = 0.0


def butter(order, freq, kind, sr):
    nyq = sr / 2
    if isinstance(freq, (list, tuple)):
        freq = [min(max(f, 1.0), nyq * 0.99) for f in freq]
    else:
        freq = min(max(freq, 1.0), nyq * 0.99)
    return signal.butter(order, freq, btype=kind, fs=sr, output="sos")
