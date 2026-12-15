"""Dense alignment of one source onto the timeline: follows tape drift, finds edits, places each cut.

Place (core/matrix_place.py) fits one straight line per file. That is not enough when a tape's
speed wanders inside a file: on a soundboard against a VHS-sourced video, the speed ratio moved
from 1.006 to 1.019 over the show and the straight lines landed up to 1.7 s off. Drift tracking
used to search only 40 ms around those lines, so it could not pull that back, and it never saw
the video's two edits (3.4 s and 8.6 s of the show missing).

This works from the placement in three passes, each searching less widely and measuring more
densely (8 s windows searched 2.5 s each way, then 6 s / 0.3 s, then 4 s / 0.12 s). Windows are
matched by spectrum shape (core/spectral_match.py), which works on pairs whose waveforms never
agree in phase. After each pass the measurements are split into segments wherever the offset
steps and stays stepped: an edit in either recording, or audio lost at a file join. Each cut is
then placed exactly: by a blank in the recording that was cut if there is one, else by a file
join, else where the before-cut and after-cut alignments trade places.

Maps are lists of segments, each a pair of arrays: source time t -> timeline time u, rising.
"""
import numpy as np
from scipy import signal

from aud_2_sbd import constants
from aud_2_sbd.core import spectral_match

SR = constants.SPECTRAL_SR
FIND_PASSES = ((12.0, 10.0, 5.0), (8.0, 2.5, 2.5))   # window s, search s, hop s: find segments and edits
MIN_QUALITY = 1.3           # a window's peak over its best rival. Music repeats (a chorus, a riff), so
                            # rivals are common; what really keeps a bad window out is that it has to
                            # agree with its neighbours (_clean, refine_segment, confidence)
REFINE_PASSES = ((6.0, 0.4, 1.0), (4.0, 0.3, 1.0))   # refine inside the segments; the search stays wide
                                                # enough that a window's quality still means something
STEP_TOL_S = 0.025          # smoothing drops points this far off the segment's own median
STRAY_SPAN_S = 5.0
STRAY_TOL_S = 0.08
STEP_SPAN_S = 15.0          # line fits either side of a candidate step use this much
STEP_OVER_SPREAD = 4.0
JOIN_OVER_SPREAD = 2.0      # at a known join a smaller step is believable
JOIN_NEAR_S = 3.0
REFINE_TOL_S = 0.06
MIN_SEGMENT_POINTS = 4
SMOOTH_S = 3.0
CUT_WINDOW_S = 1.5
CUT_STEP_S = 0.25
BLANK_MIN_S = 0.3


# ---------------------------------------------------------------- maps

def extend(t, u, x):
    """u at source time x, straight on past the ends at the end slopes."""
    t, u = np.asarray(t), np.asarray(u)
    if len(t) == 1:
        return u[0] + (np.asarray(x) - t[0])
    k = min(10, len(t) - 1)
    s0 = (u[k] - u[0]) / (t[k] - t[0])
    s1 = (u[-1] - u[-1 - k]) / (t[-1] - t[-1 - k])
    x = np.asarray(x, dtype=float)
    y = np.interp(x, t, u)
    y = np.where(x < t[0], u[0] + (x - t[0]) * s0, y)
    return np.where(x > t[-1], u[-1] + (x - t[-1]) * s1, y)


def inverse(t, u, y):
    """Source time where segment (t, u) reaches timeline time y, straight on past the ends."""
    return extend(u, t, y)


def from_runs(runs):
    return [(np.asarray(r["knots_t"], dtype=float), np.asarray(r["knots_v"], dtype=float)) for r in runs]


# ---------------------------------------------------------------- measuring

def _window(x, start_s, length_s):
    a = int(round(start_s * SR))
    b = a + int(round(length_s * SR))
    if a < 0 or b > len(x):
        return None
    return x[a:b]


def measure(ref, mov, segs, win_s, search_s, hop_s, spans=None):
    """Matches along each segment. ref: timeline audio, mov: the source's own audio, both mono at
    SPECTRAL_SR. spans: optional (t_from, t_to) per segment to keep windows inside. Returns rows of
    (source t at the window centre, timeline u it sits at, quality)."""
    rows = []
    for i, (t, u) in enumerate(segs):
        lo, hi = spans[i] if spans else (t[0], t[-1])
        for t0 in np.arange(lo, hi - win_s, hop_s):
            u0, u1 = extend(t, u, [t0, t0 + win_s])
            if u1 - u0 < win_s * 0.5:
                continue
            ref_w = _window(ref, u0 - search_s, (u1 - u0) + 2 * search_s)
            if ref_w is None:
                continue
            n = int(round((u1 - u0) * SR))
            pos = t0 * SR + np.arange(n) * (win_s / (u1 - u0))
            a, b = int(pos[0]) - 2, int(pos[-1]) + 3
            if a < 0 or b > len(mov):
                continue
            mov_w = np.interp(pos, np.arange(a, b), mov[a:b]).astype(np.float32)
            if np.std(mov_w) < 1e-4 or np.std(ref_w) < 1e-4:
                continue
            lag, q = spectral_match.match(ref_w, mov_w, search_s)
            rows.append((t0 + win_s / 2, (u0 + u1) / 2 + lag, q))
    return np.array(rows) if rows else np.zeros((0, 3))


# ---------------------------------------------------------------- segments

def _clean(p):
    """Drop strays: points whose offset sits far from the median of their neighbours within 5 s."""
    o = p[:, 1] - p[:, 0]
    keep = np.ones(len(p), dtype=bool)
    for i in range(len(p)):
        near = np.abs(p[:, 0] - p[i, 0]) <= STRAY_SPAN_S
        keep[i] = abs(o[i] - np.median(o[near])) <= STRAY_TOL_S
    return p[keep]


def _step_at(p, m, span):
    """Offset step at source time m from line fits on each side, and the larger side's scatter.
    Each side uses up to `span` of points from the one nearest m, so a step across a stretch with
    no lock (where the placement was too far off to match) is still seen."""
    o = p[:, 1] - p[:, 0]
    lt, rt = p[p[:, 0] < m, 0], p[p[:, 0] > m, 0]
    if not len(lt) or not len(rt):
        return 0.0, np.inf
    left = (p[:, 0] < m) & (p[:, 0] >= lt.max() - span)
    right = (p[:, 0] > m) & (p[:, 0] <= rt.min() + span)
    if left.sum() < MIN_SEGMENT_POINTS or right.sum() < MIN_SEGMENT_POINTS:
        return 0.0, np.inf
    fl = np.polyfit(p[left, 0], o[left], 1)
    fr = np.polyfit(p[right, 0], o[right], 1)
    spread = max(np.std(o[left] - np.polyval(fl, p[left, 0])), np.std(o[right] - np.polyval(fr, p[right, 0])))
    return float(np.polyval(fr, m) - np.polyval(fl, m)), float(spread)


def split_segments(rows, joins=(), min_quality=MIN_QUALITY):
    """Locked measurements grouped into segments, split where the offset steps and stays stepped:
    by EDIT_MIN_STEP_S or more anywhere, or JOIN_STEP_S or more next to one of the source's own
    file joins (a DVD part loses about 32 ms there). Each side of a step must be steadier than the
    step itself, and only the biggest step within STEP_SPAN_S counts."""
    p = rows[rows[:, 2] >= min_quality]
    p = p[np.argsort(p[:, 0])]
    if len(p) < MIN_SEGMENT_POINTS:
        return []
    p = _clean(p)
    joins = np.asarray(joins, dtype=float)
    # each side of a step needs a few points: a coarse pass (5 s hops) looks further either side
    span = max(STEP_SPAN_S, 2.5 * MIN_SEGMENT_POINTS * float(np.median(np.diff(p[:, 0]))))
    found = []
    for i in range(len(p) - 1):
        m = (p[i, 0] + p[i + 1, 0]) / 2
        step, spread = _step_at(p, m, span)
        near_join = len(joins) and np.min(np.abs(joins - m)) <= JOIN_NEAR_S
        limit = constants.JOIN_STEP_S if near_join else constants.EDIT_MIN_STEP_S
        over = JOIN_OVER_SPREAD if near_join else STEP_OVER_SPREAD
        if abs(step) >= limit and abs(step) >= over * spread:
            found.append((m, abs(step)))
    cuts = []
    for m, size in sorted(found, key=lambda f: -f[1]):
        if all(abs(m - c) > span for c in cuts):
            cuts.append(m)
    edges = [-np.inf] + sorted(cuts) + [np.inf]
    segs = [p[(p[:, 0] > edges[k]) & (p[:, 0] < edges[k + 1])] for k in range(len(edges) - 1)]
    return [s for s in segs if len(s) >= MIN_SEGMENT_POINTS]


def refine_segment(rows, seg, span, tol=REFINE_TOL_S):
    """This pass's points for one segment: inside its span, locked, close to the previous fit."""
    t, u = seg
    p = rows[(rows[:, 0] >= span[0]) & (rows[:, 0] <= span[1]) & (rows[:, 2] >= MIN_QUALITY)]
    p = p[np.abs(p[:, 1] - extend(t, u, p[:, 0])) <= tol]
    return p[np.argsort(p[:, 0])] if len(p) else p


def smooth(points, grid_s=1.0):
    """A segment's points as knots on a grid_s grid: a straight line plus the median of what is left
    within SMOOTH_S, lightly smoothed. Wobble slower than a few seconds is followed."""
    t, u = points[:, 0], points[:, 1]
    if len(t) < 3 or t[-1] - t[0] < 2 * grid_s:
        return t.copy(), u.copy()
    b, a = np.polyfit(t, u, 1)
    r = u - (a + b * t)
    kernel = min(9, len(r) if len(r) % 2 else len(r) - 1)
    dev = np.abs(r - signal.medfilt(r, kernel))
    keep = dev < max(STEP_TOL_S, 3 * float(np.median(dev)))     # a wide pass scatters more than a narrow one
    if keep.sum() < 3:
        return np.array([t[0], t[-1]]), a + b * np.array([t[0], t[-1]])
    t, u, r = t[keep], u[keep], r[keep]
    grid = np.arange(t[0], t[-1] + 1e-9, grid_s)
    med = np.array([np.median(r[np.abs(t - g) <= SMOOTH_S]) if (np.abs(t - g) <= SMOOTH_S).sum() >= 2 else np.nan
                    for g in grid])
    ok = ~np.isnan(med)
    med = np.interp(grid, grid[ok], med[ok])
    if len(med) > 7:
        med = signal.savgol_filter(med, 7, 2)
    return grid, a + b * grid + med


# ---------------------------------------------------------------- cuts

def blanks(x, lo_s, hi_s):
    """(start, end) of stretches quieter than EDIT_BLANK_DB within [lo_s, hi_s] of mono audio x."""
    a, b = max(int(lo_s * SR), 0), min(int(hi_s * SR), len(x))
    if b - a < SR // 10:
        return []
    h = SR // 50
    seg = x[a:b]
    n = len(seg) // h
    lev = 20 * np.log10(np.sqrt((seg[:n * h].reshape(n, h) ** 2).mean(axis=1)) + 1e-9)
    quiet = lev < constants.EDIT_BLANK_DB
    out, i = [], 0
    while i < n:
        if quiet[i]:
            j = i
            while j < n and quiet[j]:
                j += 1
            if (j - i) * h / SR >= BLANK_MIN_S:
                out.append((lo_s + i * h / SR, lo_s + j * h / SR))
            i = j
        else:
            i += 1
    return out


def _score(ref, mov, t, u, at, along_source):
    """How well the mapping (t, u) fits a short window at `at` (source time if along_source, else timeline)."""
    if along_source:
        t0, u0 = at, float(extend(t, u, at))
    else:
        u0, t0 = at, float(inverse(t, u, at))
    m = _window(mov, t0, CUT_WINDOW_S)
    r = _window(ref, u0 - 0.02, CUT_WINDOW_S + 0.04)
    if m is None or r is None or np.std(m) < 1e-4 or np.std(r) < 1e-4:
        return 0.0
    return spectral_match.similarity(r, m, 0.02)


def locate_cut(ref, mov, seg_a, seg_b, mov_joins=()):
    """Where to switch from seg_a's mapping to seg_b's. Returns a dict: kind "source" (the source lost
    content: switch at source time `at`) or "timeline" (Source 1's side lost content: switch at
    timeline time `at`), plus `skipped` seconds and how it was placed."""
    (ta, ua), (tb, ub) = seg_a, seg_b
    mid = (ta[-1] + tb[0]) / 2
    step = float(extend(tb, ub, mid) - extend(ta, ua, mid))
    along_source = step > 0
    if along_source:
        lo, hi = ta[-1] - 2.0, tb[0] + 2.0
        candidates = [b for b in blanks(mov, lo, hi)]
    else:
        lo, hi = ua[-1] - 2.0, ub[0] + 2.0
        candidates = [b for b in blanks(ref, lo, hi)]
    how = "blank"
    if candidates:
        at = max(candidates, key=lambda b: b[1] - b[0])[0]
    else:
        joins = [j for j in mov_joins if lo <= j <= hi] if along_source else []
        if joins:
            at, how = joins[0], "file join"
        else:
            grid = np.arange(lo, hi, CUT_STEP_S)
            sa = np.array([_score(ref, mov, ta, ua, g, along_source) for g in grid])
            sb = np.array([_score(ref, mov, tb, ub, g, along_source) for g in grid])
            total = [sa[:i].sum() + sb[i:].sum() for i in range(len(grid) + 1)]
            i = int(np.argmax(total))
            at = float(grid[min(i, len(grid) - 1)] if i < len(grid) else hi)
            how = "match"
    return {"kind": "source" if along_source else "timeline", "at": float(at), "skipped": abs(step), "how": how}


# ---------------------------------------------------------------- whole job

def _segments_with_cuts(ref, mov, segs_pts, mov_joins):
    segs = [smooth(s) for s in segs_pts]
    cuts = [locate_cut(ref, mov, segs[i], segs[i + 1], mov_joins) for i in range(len(segs) - 1)]
    return segs, cuts


def _spans(segs, cuts, t_lo, t_hi):
    """Source-time range each segment owns, given the cuts."""
    spans = []
    for i, (t, u) in enumerate(segs):
        lo = t_lo if i == 0 else _cut_source(segs, cuts, i - 1)[1]
        hi = t_hi if i == len(segs) - 1 else _cut_source(segs, cuts, i)[0]
        spans.append((lo, hi))
    return spans


def _cut_source(segs, cuts, i):
    """(source time where segment i ends, source time where segment i+1 starts)."""
    c = cuts[i]
    if c["kind"] == "source":
        return c["at"], c["at"]
    (ta, ua), (tb, ub) = segs[i], segs[i + 1]
    return float(inverse(ta, ua, c["at"])), float(inverse(tb, ub, c["at"]))


def align(ref, mov, runs, mov_joins=(), progress=None):
    """Full alignment. ref: timeline audio, mov: the source's audio, mono at SPECTRAL_SR. runs: the
    placement. mov_joins: source times of the source's own file joins. Returns (segs, spans, cuts,
    rows of the last pass)."""
    init = from_runs(runs)
    t_lo = min(t[0] for t, _ in init)
    t_hi = max(t[-1] for t, _ in init)
    total = len(FIND_PASSES) + len(REFINE_PASSES)
    segs, spans, cuts, rows = init, None, [], np.zeros((0, 3))
    for k, (win, search, hop) in enumerate(FIND_PASSES):
        rows = measure(ref, mov, segs, win, search, hop, spans)
        pts = split_segments(rows, mov_joins)
        if not pts:
            break
        segs, cuts = _segments_with_cuts(ref, mov, pts, mov_joins)
        spans = _spans(segs, cuts, t_lo, t_hi)
        if progress:
            progress((k + 1) / total)
    if spans is None:
        return init, [(t[0], t[-1]) for t, _ in init], [], rows
    for k, (win, search, hop) in enumerate(REFINE_PASSES, start=len(FIND_PASSES)):
        rows = measure(ref, mov, segs, win, search, hop, spans)
        new = []
        for seg, span in zip(segs, spans):
            p = refine_segment(rows, seg, span)
            new.append(smooth(p) if len(p) >= MIN_SEGMENT_POINTS else seg)
        segs = new
        cuts = [locate_cut(ref, mov, segs[i], segs[i + 1], mov_joins) for i in range(len(segs) - 1)]
        spans = _spans(segs, cuts, t_lo, t_hi)
        if progress:
            progress((k + 1) / total)
    return segs, spans, cuts, rows


def to_runs(segs, spans, file_starts, file_lengths, grid_s=constants.WARP_SEGMENT_S):
    """Runs (knots every grid_s of source time) from aligned segments, one run per segment."""
    runs = []
    ends = np.asarray(file_starts) + np.asarray(file_lengths)
    for (t, u), (lo, hi) in zip(segs, spans):
        if hi - lo <= 0.01:
            continue
        kt = np.unique(np.concatenate([np.arange(lo, hi, grid_s), t[(t > lo) & (t < hi)][::max(1, int(grid_s))],
                                       [lo, hi]]))
        kv = extend(t, u, kt)
        files = [i for i, (s, e) in enumerate(zip(file_starts, ends)) if e > lo and s < hi]
        runs.append({"files": files, "file_lengths": [float(file_lengths[i]) for i in files],
                     "knots_t": kt.tolist(), "knots_v": kv.tolist()})
    return runs


def confidence(rows, segs, spans, tol=0.005):
    """Share of the last pass's windows that locked and agree with the final map within tol."""
    if not len(rows):
        return 0.0
    good = 0
    for t, u, q in rows:
        for (st, su), (lo, hi) in zip(segs, spans):
            if lo <= t <= hi:
                good += q >= MIN_QUALITY and abs(float(extend(st, su, t)) - u) <= tol
                break
    return good / len(rows)
