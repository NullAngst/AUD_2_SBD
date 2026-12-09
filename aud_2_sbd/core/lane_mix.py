"""Track 1 and track 2 played together through the current lineup, computed as it plays.

The playback engine reads it like an array (mix[a:b]). Each lane's audio is read through its time
map and resampled with linear interpolation. That is plenty for judging a lineup by ear, and it
means every new sync pin is heard at once, with no warp render. The finished matrix uses the
proper soxr warp (matrix_warp.py).
"""
import numpy as np

from aud_2_sbd.core import run_map


class LaneMix:
    def __init__(self, sr, length_frames):
        self.sr = sr
        self.lanes = []           # [audio, runs, gain]
        self.shape = (int(length_frames), 2)

    def add(self, audio, runs, gain=1.0):
        self.lanes.append([audio, runs, float(gain)])

    def set_gains(self, gains):
        for lane, g in zip(self.lanes, gains):
            lane[2] = float(g)

    def set_runs(self, index, runs):
        self.lanes[index][1] = runs

    def __getitem__(self, key):
        a, b, _ = key.indices(self.shape[0])
        n = max(0, b - a)
        out = np.zeros((n, 2), dtype=np.float32)
        if n == 0:
            return out
        v = (a + np.arange(n)) / self.sr
        for audio, runs, gain in self.lanes:
            if gain == 0.0:
                continue
            pos = run_map.to_source(runs, v) * self.sr
            ok = np.isfinite(pos) & (pos >= 0) & (pos < audio.shape[0] - 1)
            if not ok.any():
                continue
            p = pos[ok]
            lo = int(np.floor(p.min()))
            hi = int(np.ceil(p.max())) + 2
            block = np.asarray(audio[lo:hi], dtype=np.float32)
            if block.ndim == 1:
                block = block[:, None]
            if block.shape[1] == 1:
                block = np.repeat(block, 2, axis=1)
            rel = p - lo
            i0 = np.minimum(np.floor(rel).astype(np.int64), len(block) - 2)
            frac = (rel - i0)[:, None].astype(np.float32)
            out[ok] += gain * (block[i0, :2] * (1 - frac) + block[i0 + 1, :2] * frac)
        return out
