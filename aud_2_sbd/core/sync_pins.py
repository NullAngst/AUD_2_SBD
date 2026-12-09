"""Manual lineup: sync pins and end marks placed by ear on two lanes, turned into a time map.

Track 1 is the timeline (the master, or the matrix built so far). Track 2 is the source being
lined up. The user works through the show and, at the same hit in both, presses
"Add sync pin track 1" with the cursor on lane 1 and "Add sync pin track 2" with the cursor on
lane 2, in either order. Each press completes the open pair or starts a new one, so there is
never more than one half-made pair. Song-end marks are not part of this: a source may cut a song
early, so they are guidelines and split points (core/track_ends.py), never sync points.

Every completed pair is a knot in a piecewise linear map from track 2 time to timeline time:
- no pairs: nothing to map
- one pair: an offset, with the speed from automatic placement (or 1.0 when there is none)
- two or more: the speed between each pair of knots comes from the pins themselves, and the
  ends extend with the nearest segment's speed

A segment whose speed is more than MAX_PIN_DEVIATION off is not drift: it is a cut, tape flip
or splice in one of the sources. The map breaks there into separate runs, at a file boundary
when one falls inside the segment, else halfway. A pair that crosses another (later on one
track, earlier on the other) is a mis-pin and is reported instead of used.

Pure functions on plain dicts; the state is saved in project.json with the source.
"""
from aud_2_sbd import constants


def new_state():
    return {"pairs": []}


def add_pin(state, lane, t):
    """Pin lane (1 or 2) at time t. Completes the open pair if there is one missing this lane,
    else opens a new pair. Returns the pair's index."""
    key = _key(lane)
    for i, pair in enumerate(state["pairs"]):
        if pair[key] is None:
            pair[key] = float(t)
            return i
    state["pairs"].append({"t1": None, "t2": None, key: float(t)})
    return len(state["pairs"]) - 1


def move_pin(state, index, lane, t):
    state["pairs"][index][_key(lane)] = float(t)


def remove_pin(state, index, lane):
    """Remove one side of a pair; a pair with neither side left goes away."""
    pair = state["pairs"][index]
    pair[_key(lane)] = None
    if pair["t1"] is None and pair["t2"] is None:
        del state["pairs"][index]


def open_pair(state):
    """(index, lane still needed) for the half-made pair, or None."""
    for i, pair in enumerate(state["pairs"]):
        if pair["t1"] is None:
            return i, 1
        if pair["t2"] is None:
            return i, 2
    return None


def complete_pairs(state):
    """Completed pairs as (t1, t2, label), sorted by t2."""
    out = [(p["t1"], p["t2"], f"pin {i + 1}") for i, p in enumerate(state["pairs"])
           if p["t1"] is not None and p["t2"] is not None]
    return sorted(out, key=lambda p: p[1])


def crossings(pairs):
    """Labels of pairs that cross a neighbour: later on track 2 but earlier on track 1."""
    bad = set()
    for a, b in zip(pairs, pairs[1:]):
        if b[0] <= a[0]:
            bad.update((a[2], b[2]))
    return sorted(bad)


def solve(state, source_length, file_lengths=None, default_speed=None, trim=None):
    """The time map for track 2. trim is (start, end) in track 2 time, either side None, for
    audio to leave out (tuning, tape leader, a second show on the tape).

    Returns {"runs": [...], "segments": [{"from", "to", "speed", "cut"}], "problems": [...],
    "pairs": n}. Runs use the matrix format (knots_t in track 2 time, knots_v on the timeline,
    files, file_lengths, file_starts) that the warp and the adjusted export read.
    """
    file_lengths = list(file_lengths) if file_lengths else [float(source_length)]
    pairs = complete_pairs(state)
    problems = []
    bad = crossings(pairs)
    if bad:
        problems.append("These pins cross each other, so one of them is on the wrong hit: " + ", ".join(bad))
        pairs = [p for p in pairs if p[2] not in bad]
    open_ = open_pair(state)
    if open_ is not None:
        problems.append(f"Pin {open_[0] + 1} still needs its track {open_[1]} side")
    base = float(default_speed) if default_speed else 1.0
    if not pairs:
        return {"runs": [], "segments": [], "problems": problems, "pairs": 0}

    # speed between consecutive pairs, and where the map has to break
    segs = []
    for a, b in zip(pairs, pairs[1:]):
        speed = (b[0] - a[0]) / (b[1] - a[1])
        cut = abs(speed - 1.0) > constants.MAX_PIN_DEVIATION
        segs.append({"from": a[2], "to": b[2], "speed": speed, "cut": cut})
        if cut:
            problems.append(f"Between {a[2]} and {b[2]} the speed would be {(speed - 1) * 100:+.2f}%: "
                            "treated as a cut or tape flip, not drift")

    # group pairs into continuous stretches between cuts
    groups, current = [], [0]
    for i, seg in enumerate(segs):
        if seg["cut"]:
            groups.append(current)
            current = [i + 1]
        else:
            current.append(i + 1)
    groups.append(current)

    starts = [sum(file_lengths[:i]) for i in range(len(file_lengths))]
    boundaries = []
    for gi in range(len(groups) - 1):
        lo, hi = pairs[groups[gi][-1]][1], pairs[groups[gi + 1][0]][1]
        inside = [s for s in starts[1:] if lo < s < hi]
        boundaries.append(inside[0] if inside else (lo + hi) / 2)

    runs = []
    for gi, group in enumerate(groups):
        t_lo = 0.0 if gi == 0 else boundaries[gi - 1]
        t_hi = float(source_length) if gi == len(groups) - 1 else boundaries[gi]
        kt = [pairs[i][1] for i in group]
        kv = [pairs[i][0] for i in group]
        first_speed = segs[group[0]]["speed"] if len(group) > 1 else base
        last_speed = segs[group[-1] - 1]["speed"] if len(group) > 1 else base
        if t_lo < kt[0]:
            kv.insert(0, kv[0] - (kt[0] - t_lo) * first_speed)
            kt.insert(0, t_lo)
        if t_hi > kt[-1]:
            kv.append(kv[-1] + (t_hi - kt[-1]) * last_speed)
            kt.append(t_hi)
        kt, kv = _clip_before_zero(kt, kv)
        if len(kt) < 2:
            continue
        files = [i for i, s in enumerate(starts) if s < kt[-1] and s + file_lengths[i] > kt[0]]
        runs.append({"files": files, "file_lengths": [file_lengths[i] for i in files],
                     "file_starts": [starts[i] for i in files], "knots_t": kt, "knots_v": kv,
                     "manual": True})
    if trim:
        runs = clip_runs(runs, *trim)
    return {"runs": runs, "segments": segs, "problems": problems, "pairs": len(pairs)}


def clip_runs(runs, start=None, end=None):
    """Runs cut to source time start..end (either None for no cut), knots interpolated at the cuts."""
    out = []
    for r in runs:
        kt, kv = list(r["knots_t"]), list(r["knots_v"])
        a = kt[0] if start is None else max(kt[0], float(start))
        b = kt[-1] if end is None else min(kt[-1], float(end))
        if b <= a:
            continue
        inner = [(t, v) for t, v in zip(kt, kv) if a < t < b]
        nt = [a] + [t for t, _ in inner] + [b]
        nv = [_interp(a, kt, kv)] + [v for _, v in inner] + [_interp(b, kt, kv)]
        out.append({**r, "knots_t": nt, "knots_v": nv})
    return out


def _interp(t, kt, kv):
    for k in range(len(kt) - 1):
        if kt[k] <= t <= kt[k + 1]:
            return kv[k] + (t - kt[k]) * (kv[k + 1] - kv[k]) / (kt[k + 1] - kt[k])
    return kv[0] if t < kt[0] else kv[-1]


def _clip_before_zero(kt, kv):
    """Drop the part of a run that would land before the timeline starts."""
    if kv[0] >= 0:
        return kt, kv
    for k in range(len(kv) - 1):
        if kv[k] < 0 <= kv[k + 1]:
            frac = (0 - kv[k]) / (kv[k + 1] - kv[k])
            t0 = kt[k] + frac * (kt[k + 1] - kt[k])
            return [t0] + kt[k + 1:], [0.0] + kv[k + 1:]
    return [], []


def _key(lane):
    if lane not in (1, 2):
        raise ValueError(f"lane must be 1 or 2, not {lane!r}")
    return f"t{lane}"
