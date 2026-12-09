"""Meters for playback: sample peak, short-term and integrated LUFS, stereo correlation."""
import numpy as np
from scipy import signal

from aud_2_sbd.core import analyze_loudness


class LevelMeter:
    def __init__(self, sr):
        self.sr = sr
        self.sos = analyze_loudness.k_weighting_sos(sr)
        self.reset()

    def reset(self):
        self.zi = np.zeros((self.sos.shape[0], 2, 2))
        self.hist = []                 # 100 ms K-weighted powers
        self.pending = np.zeros((0,))
        self.blocks = []               # 400 ms block powers for integrated
        self.peak_db = -np.inf
        self.correlation = 0.0
        self.short_term = -np.inf

    def feed(self, block):
        x = np.asarray(block, dtype=np.float64)
        if x.shape[1] == 1:
            x = np.repeat(x, 2, axis=1)
        self.peak_db = 20 * np.log10(max(float(np.max(np.abs(x))), 1e-9))
        left, right = x[:, 0], x[:, 1]
        den = np.sqrt((left @ left) * (right @ right))
        self.correlation = float(left @ right / den) if den > 0 else 0.0
        y, self.zi = signal.sosfilt(self.sos, x, axis=0, zi=self.zi)
        p = (y * y).sum(axis=1)
        self.pending = np.concatenate([self.pending, p])
        step = int(0.1 * self.sr)
        while len(self.pending) >= step:
            self.hist.append(float(self.pending[:step].sum() / step))
            self.pending = self.pending[step:]
            if len(self.hist) >= 4:
                self.blocks.append(float(np.mean(self.hist[-4:])))
        self.hist = self.hist[-30:]
        if len(self.hist) >= 30:
            self.short_term = -0.691 + 10 * np.log10(np.mean(self.hist[-30:]) + 1e-20)

    @property
    def integrated(self):
        return analyze_loudness.integrated_from_powers(np.asarray(self.blocks))
