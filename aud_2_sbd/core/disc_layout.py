"""Lay a show out as CDs: which tracks go on which disc, and where each track is cut.

The fewest discs that hold every track whole. Disc changes go at a track marked as a break first (an
encore or a set break), then where the recording changes, then wherever the discs come out closest in
length. Tracks are cut on CD frames (588 samples) counted from the start of their disc, so a player or
a burner has nothing to pad and the discs play without gaps; each disc is filled up with silence to a
whole frame.
"""
import math

import numpy as np

from aud_2_sbd import constants

FRAME = constants.CD_FRAME


def _greedy(lengths, limit):
    discs, now = 1, 0.0
    for n in lengths:
        if now and now + n > limit:
            discs, now = discs + 1, 0.0
        now += n
    return discs


def _edge_cost(tracks, i):
    """How good it is to change discs before track i: 0 at a break, 1 where the recording changes, 2 elsewhere."""
    if tracks[i - 1].get("break"):
        return 0.0
    if tracks[i].get("break"):
        return 0.1
    return 1.0 if tracks[i].get("switch") else 2.0


def plan(tracks, limit_s):
    """Indices of the first track of every disc after the first. tracks: [{"start", "end" (seconds),
    "break", "switch"}]. Raises ValueError when one track alone is longer than a disc."""
    lengths = [t["end"] - t["start"] for t in tracks]
    if any(n > limit_s for n in lengths):
        k = next(i for i, n in enumerate(lengths) if n > limit_s)
        raise ValueError(f"Track {k + 1} is longer than a disc. Split it first.")
    n, discs = len(tracks), _greedy(lengths, limit_s)
    if n == 0 or discs == 1:
        return []
    total = np.concatenate([[0.0], np.cumsum(lengths)])
    even = total[-1] / discs
    best = {(0, 0): (0.0, 0.0, [])}          # (discs closed, tracks placed) -> (edge cost, imbalance, starts)
    for d in range(1, discs + 1):
        for j in range(1, n + 1):
            for i in range(j):
                before = best.get((d - 1, i))
                if before is None or total[j] - total[i] > limit_s:
                    continue
                edge = _edge_cost(tracks, i) if i else 0.0
                cand = (before[0] + edge, before[1] + (total[j] - total[i] - even) ** 2, before[2] + ([i] if i else []))
                if (d, j) not in best or cand[:2] < best[(d, j)][:2]:
                    best[(d, j)] = cand
    return best[(discs, n)][2]


def groups(count, breaks):
    """[(first, one past last)] track indices per disc."""
    edges = [0] + sorted({b for b in breaks if 0 < b < count}) + [count]
    return list(zip(edges, edges[1:]))


def lengths(tracks, breaks):
    """Seconds per disc."""
    return [tracks[b - 1]["end"] - tracks[a]["start"] for a, b in groups(len(tracks), breaks)] if tracks else []


def move(breaks, index, step, count):
    """Breaks with one of them moved by a track, kept in order and inside the show."""
    out = sorted(breaks)
    lo = out[index - 1] + 1 if index else 1
    hi = out[index + 1] - 1 if index + 1 < len(out) else count - 1
    out[index] = min(max(out[index] + step, lo), hi)
    return out


class DiscAudio:
    """One disc of the finished master, read like an array: its own frames, silence to fill the last CD
    frame, and the fades at its ends if there are any."""

    def __init__(self, master, start, end, fade_in=0, fade_out=0, pad=True):
        self.master, self.start, self.own = master, start, end - start
        frames = math.ceil(self.own / FRAME) * FRAME if pad else self.own
        self.shape = (frames, master.shape[1])
        self.fade_in, self.fade_out = min(fade_in, self.own // 2), min(fade_out, self.own // 2)

    def __len__(self):
        return self.shape[0]

    def __getitem__(self, key):
        a, b, _ = key.indices(self.shape[0])
        out = np.zeros((max(b - a, 0), self.shape[1]), dtype=np.float32)
        hi = min(b, self.own)
        if hi > a:
            out[:hi - a] = self.master[self.start + a:self.start + hi]
            t = np.arange(a, hi)
            if self.fade_in and a < self.fade_in:
                out[:hi - a] *= np.sin(np.clip(t / self.fade_in, 0, 1) * np.pi / 2).astype(np.float32)[:, None]
            if self.fade_out and hi > self.own - self.fade_out:
                out[:hi - a] *= np.sin(np.clip((self.own - t) / self.fade_out, 0, 1) * np.pi / 2).astype(np.float32)[:, None]
        return out


def cut(tracks, breaks, sr, total_frames, fades=True):
    """[{"start", "end" (frames of the master), "cuts": [frames from the disc start, one more than
    tracks], "tracks": (first, last + 1), "fade_in", "fade_out"}] per disc. Every cut is a multiple of
    588; the last one includes the silence that fills the disc."""
    out = []
    spans = groups(len(tracks), breaks)
    edges = [int(round(tracks[a]["start"] * sr)) for a, _ in spans] + [min(int(round(tracks[-1]["end"] * sr)), total_frames)]
    for d, (a, b) in enumerate(spans):
        start, end = edges[d], edges[d + 1]
        cuts = [0] + [int(round((tracks[k]["start"] * sr - start) / FRAME)) * FRAME for k in range(a + 1, b)]
        cuts.append(math.ceil((end - start) / FRAME) * FRAME)
        out.append({"start": start, "end": end, "cuts": cuts, "tracks": (a, b),
                    "fade_in": int(constants.DISC_FADE_IN_S * sr) if fades and d > 0 else 0,
                    "fade_out": int(constants.DISC_FADE_OUT_S * sr) if fades and d < len(spans) - 1 else 0})
    return out
