"""Were two performances played to the same click?

Many bands do, and then two nights run at exactly the same tempo: the offset between them is flat, and
only changes where the arrangement does (a longer break, talk in the middle of a song). Such a pair
needs no stretching at all, only one plain shift per flat stretch, so every sample of the second night
stays an original sample.

The beat map's sections are joined where their offsets agree, and each stretch is measured again on a
fine onset grid. A stretch counts as locked when its onsets sit close to a line and that line is flat
enough for a plain shift to hold from one end to the other. A song can be part locked, part free.
"""
import numpy as np

from aud_2_sbd import constants
from aud_2_sbd.core import beat_map

SR = constants.BEAT_SR


def stretches(sections):
    """[(first s, last s, offset)] of the sections in the first performance's time, neighbours with the
    same offset joined."""
    out = []
    for s in sections:
        off = float(np.median(s[:, 1] - s[:, 0]))
        if out and abs(out[-1][2] - off) < constants.CLICK_JOIN_S:
            a, b, o, n = out[-1]
            out[-1] = (a, float(s[-1, 0]), (o * n + off * len(s)) / (n + len(s)), n + len(s))
        else:
            out.append((float(s[0, 0]), float(s[-1, 0]), off, len(s)))
    return [(a, b, o) for a, b, o, _ in out]


def fit(oa, ob, start, end, offset):
    """{'offset', 'drift_ppm', 'scatter_s', 'points'} of a stretch from fine onset matches, or None."""
    fr = constants.CLICK_HOP / SR
    half, search = int(constants.CLICK_WINDOW_S / fr), int(constants.CLICK_SEARCH_S / fr)
    middle, whole = int((start + end) / 2 / fr), int((end - start) / 2 / fr)
    hit = beat_map.local_lag(oa, ob, middle, middle + int(round(offset / fr)), whole, int(constants.CLICK_FIND_S / fr))
    if hit:
        offset = round(offset / fr) * fr + hit[0] * fr
    pts = []
    for c in np.arange(start + 2, end - 2, constants.CLICK_EVERY_S):
        ia, ib = int(c / fr), int((c + offset) / fr)
        hit = beat_map.local_lag(oa, ob, ia, ib, half, search)
        if hit and hit[1] > 0.25 and abs(hit[0]) < search:
            pts.append((c, (ib + hit[0]) * fr - ia * fr, hit[1]))
    if len(pts) < 5:
        return None
    t, o, q = np.array(pts).T
    w = q.copy()
    for _ in range(8):                              # points far from the line count less each round
        slope, start_at = np.polyfit(t - t.mean(), o, 1, w=w)
        r = o - (slope * (t - t.mean()) + start_at)
        w = q / (1 + (r / constants.CLICK_MAX_SCATTER_S) ** 2)
    flat = float(np.average(o, weights=w))
    return {"offset": flat, "drift_ppm": float(slope * 1e6), "points": len(pts),
            "scatter_s": float(np.median(np.abs(o - (slope * (t - t.mean()) + start_at))))}


def is_locked(f, seconds):
    return (f is not None and f["scatter_s"] <= constants.CLICK_MAX_SCATTER_S
            and abs(f["drift_ppm"]) * 1e-6 * seconds / 2 <= constants.CLICK_MAX_END_S)


def split(a, b, sections):
    """(locked stretches [{'start', 'end', 'offset', 'drift_ppm', ...}], the sections that are not in one).
    a, b: mono at BEAT_SR."""
    oa, ob = beat_map.onsets(a, constants.CLICK_HOP), beat_map.onsets(b, constants.CLICK_HOP)
    locked = []
    for start, end, offset in stretches(sections):
        if end - start < constants.CLICK_MIN_STRETCH_S:
            continue
        f = fit(oa, ob, start, end, offset)
        if is_locked(f, end - start):
            locked.append(dict(f, start=start, end=end))
    free = [s for s in sections if not any(k["start"] - 1e-6 <= s[0, 0] and s[-1, 0] <= k["end"] + 1e-6 for k in locked)]
    return locked, free


def reach(locked, free, len_a, len_b):
    """The locked stretches with BEAT_EDGE_S more at each end, inside both recordings and clear of their
    neighbours."""
    edge = constants.BEAT_EDGE_S
    taken = sorted([(s["start"], s["end"]) for s in locked] + [(s[0, 0], s[-1, 0]) for s in free])
    out = []
    for s in locked:
        before = max([e for _, e in taken if e <= s["start"] + 1e-6], default=-np.inf)
        after = min([b for b, _ in taken if b >= s["end"] - 1e-6], default=np.inf)
        lo = max(0.0, -s["offset"], s["start"] - edge, (before + s["start"]) / 2)
        hi = min(len_a, len_b - s["offset"], s["end"] + edge, (after + s["end"]) / 2)
        out.append(dict(s, start=lo, end=hi))
    return out
