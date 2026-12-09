"""Multi-resolution waveform for the timeline: min/max levels for any zoom, raw samples up close.

Level 0 holds the min and max of every PYRAMID_BASE samples (mono mix), each level above groups
PYRAMID_FACTOR bins of the one below, up to a level with only a few thousand bins. Drawing asks
for the min/max between arbitrary pixel edges given in samples. The edges do not have to be evenly
spaced, which is what lets a lined-up lane be drawn through its time map. Below one level-0 bin
per pixel the answer comes straight from the audio, so the view zooms down to single samples.

A pyramid for 3 hours at 48 kHz takes about 70 MB in memory and builds in a few seconds; it is
saved next to the audio so reopening is instant.
"""
from pathlib import Path

import numpy as np

from aud_2_sbd import constants


class Pyramid:
    def __init__(self, audio, levels):
        self.audio = audio                     # (frames, channels), memmapped
        self.frames = audio.shape[0]
        self.levels = levels                   # [(bin_size, mins, maxs)], finest first

    @classmethod
    def build(cls, audio, cache_path=None, chunk=1 << 21, progress=None):
        cache_path = Path(cache_path) if cache_path else None
        if cache_path and cache_path.exists():
            try:
                data = np.load(cache_path)
                if int(data["frames"]) == audio.shape[0]:
                    sizes = data["sizes"].tolist()
                    return cls(audio, [(int(s), data[f"min{i}"], data[f"max{i}"]) for i, s in enumerate(sizes)])
            except (OSError, KeyError, ValueError):
                pass
        base = constants.PYRAMID_BASE
        frames = audio.shape[0]
        n0 = max(1, -(-frames // base))
        mins = np.zeros(n0, dtype=np.float32)
        maxs = np.zeros(n0, dtype=np.float32)
        step = (chunk // base) * base
        for a in range(0, frames, step):
            block = np.asarray(audio[a:min(a + step, frames)], dtype=np.float32)
            mono = block.mean(axis=1) if block.ndim == 2 else block
            k = -(-len(mono) // base)
            pad = k * base - len(mono)
            if pad:
                mono = np.concatenate([mono, np.full(pad, mono[-1] if len(mono) else 0.0, dtype=np.float32)])
            shaped = mono.reshape(k, base)
            mins[a // base:a // base + k] = shaped.min(axis=1)
            maxs[a // base:a // base + k] = shaped.max(axis=1)
            if progress:
                progress(min(1.0, (a + step) / max(frames, 1)))
        levels = [(base, mins, maxs)]
        while len(levels[-1][1]) > constants.PYRAMID_TOP_BINS:
            size, lo, hi = levels[-1]
            f = constants.PYRAMID_FACTOR
            k = -(-len(lo) // f)
            pad = k * f - len(lo)
            lo = np.concatenate([lo, np.repeat(lo[-1:], pad)]).reshape(k, f).min(axis=1)
            hi = np.concatenate([hi, np.repeat(hi[-1:], pad)]).reshape(k, f).max(axis=1)
            levels.append((size * f, lo, hi))
        pyr = cls(audio, levels)
        if cache_path:
            try:
                cache_path.parent.mkdir(parents=True, exist_ok=True)
                arrays = {"frames": np.array(frames), "sizes": np.array([s for s, _, _ in levels])}
                for i, (_, lo, hi) in enumerate(levels):
                    arrays[f"min{i}"], arrays[f"max{i}"] = lo, hi
                tmp = cache_path.with_name(cache_path.name + ".tmp.npz")
                np.savez(tmp, **arrays)
                tmp.replace(cache_path)
            except OSError:
                pass
        return pyr

    def minmax(self, edges):
        """Min and max between consecutive sample positions in edges (n + 1 values, rising).
        Returns (mins, maxs, valid); valid is False for bins outside the audio."""
        edges = np.asarray(edges, dtype=np.float64)
        n = len(edges) - 1
        if n <= 0 or self.frames == 0:
            return np.zeros(max(n, 0), np.float32), np.zeros(max(n, 0), np.float32), np.zeros(max(n, 0), bool)
        valid = (edges[1:] > 0) & (edges[:-1] < self.frames)
        width = float(np.median(np.diff(edges)))
        lo_e = np.clip(edges, 0, self.frames)
        if width < self.levels[0][0]:
            return self._from_samples(lo_e, valid)
        size, lo, hi = self.levels[0]
        for s, l, h in self.levels:
            if s <= width:
                size, lo, hi = s, l, h
        idx = np.clip(np.floor(lo_e / size).astype(np.int64), 0, len(lo) - 1)
        mins = np.minimum.reduceat(lo, idx)[:n]
        maxs = np.maximum.reduceat(hi, idx)[:n]
        return mins, maxs, valid

    def _from_samples(self, edges, valid):
        a = int(np.floor(edges[0]))
        b = min(self.frames, int(np.ceil(edges[-1])) + 1)
        if b - a <= 0:
            n = len(edges) - 1
            return np.zeros(n, np.float32), np.zeros(n, np.float32), valid
        block = np.asarray(self.audio[a:b], dtype=np.float32)
        mono = block.mean(axis=1) if block.ndim == 2 else block
        idx = np.clip(np.floor(edges - a).astype(np.int64), 0, len(mono) - 1)
        mins = np.minimum.reduceat(mono, idx)[:len(edges) - 1]
        maxs = np.maximum.reduceat(mono, idx)[:len(edges) - 1]
        return mins, maxs, valid

    def samples(self, start, end):
        """Mono samples start..end (clipped to the audio), for drawing single samples up close."""
        a, b = max(0, int(start)), min(self.frames, int(end))
        if b <= a:
            return a, np.zeros(0, np.float32)
        block = np.asarray(self.audio[a:b], dtype=np.float32)
        return a, (block.mean(axis=1) if block.ndim == 2 else block)
