"""Measure the gaps between master files (video parts, tape flips, a power cut) from a later source.

When Source 1 comes in parts, the time between part A's end and part B's start is unknown.
A later source that plays straight through the gap knows it. measure_dense does this with
spectrum matching (core/spectral_match.py): windows of the follower are matched against
Source 1 just before and just after each join, a line is fitted on each side, and the two lines
say where on the follower's clock A ends and B starts. The difference, on Source 1's clock, is
the gap. In testing, a gap of several minutes against a recording that kept rolling came out within
a few ms of a hand alignment.

Three things keep it fast. A file of the follower that could not be placed with confidence gets its
position from its neighbours, since the follower runs on without a break: from the end of the file
before it and from the start of the one after it, which differ when Source 1's gap falls inside it.
Each join starts with a few windows a side and stops there when both lines hold. And joins are
measured side by side in two processes, with the answers cached.

When the follower is one long file and the gap falls inside it, no placement of the file is right on
both sides of the join. Then the first music past the join is looked for in the follower itself, up to
GAP_SCAN_FAR_S away from where the other side ended.

measure_gap is the older envelope method, which needs one follower file to cover both sides.
"""
import hashlib
import json
import os
import tempfile
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import numpy as np

from aud_2_sbd import constants
from aud_2_sbd.core import matrix_speed_sweep, spectral_match

HOP = matrix_speed_sweep.HOP
GAP_WINDOW_S = 5.0      # the follower only overlaps each master part partly, so full 20 s windows rarely fit
GAP_STEP_S = 2.5


def _fit_overlap(master_env, follower_env, coarse):
    """Line fit (master = a + b * follower) using only the follower stretch that lies on this master part."""
    ratio, start = coarse["ratio"], coarse["start"]
    t_lo = max(0.0, -start / ratio)
    t_hi = min(len(follower_env) * HOP, (len(master_env) * HOP - start) / ratio)
    i0, i1 = int(t_lo / HOP) + 1, int(t_hi / HOP) - 1
    if i1 - i0 < int(2 * GAP_WINDOW_S / HOP):
        return {"a": start, "b": ratio}
    fit = matrix_speed_sweep.linear_refine(master_env, follower_env[i0:i1], ratio, start + i0 * HOP * ratio,
                                           win_s=GAP_WINDOW_S, step_s=GAP_STEP_S)
    return {"a": fit["a"] - fit["b"] * i0 * HOP, "b": fit["b"]}


def measure_gap(env_a, len_a_s, env_b, follower_env, min_score=0.1):
    """Gap in seconds between the end of A and the start of B, or None if the follower does not
    clearly cover both."""
    pa = matrix_speed_sweep.coarse_place(env_a, follower_env)
    pb = matrix_speed_sweep.coarse_place(env_b, follower_env)
    if pa["score"] < min_score or pb["score"] < min_score:
        return None
    if pa["score"] < 1.5 * pa["next_best"] or pb["score"] < 1.5 * pb["next_best"]:
        return None
    # the coarse sweep is only good to tens of ms; the windowed line fit pins it down
    fa = _fit_overlap(env_a, follower_env, pa)
    fb = _fit_overlap(env_b, follower_env, pb)
    # follower time t maps to A time a_A + b_A t, and to B time a_B + b_B t.
    # B's time 0 happens at follower time t0 = -a_B / b_B; on A's clock that is a_A + b_A t0.
    t0 = -fb["a"] / fb["b"]
    b_start_on_a = fa["a"] + fa["b"] * t0
    return float(b_start_on_a - len_a_s)


def measure_all(master_envs, master_lengths, follower_envs):
    """For each boundary between consecutive master files, the first follower file that measures it."""
    gaps = []
    for i in range(len(master_envs) - 1):
        found = None
        for fe in follower_envs:
            g = measure_gap(master_envs[i], master_lengths[i], master_envs[i + 1], fe)
            if g is not None:
                found = g
                break
        gaps.append(found)
    return gaps


def _confident(p):
    return p["score"] >= constants.PLACE_SURE_SCORE and p["score"] >= constants.PLACE_SURE_RATIO * p["next_best"]


def predictions(placements, follower_starts):
    """[(file index, start on the gap-free timeline, speed, search)] for every place each follower file
    may sit. A confident file has one. A doubtful one gets the places its neighbours give it, plus its
    own, each with the normal search. The wide search is added only where a confident neighbour is
    missing on a side, and is the last thing tried."""
    out = []
    lengths = np.diff(follower_starts)
    near_s = constants.GAP_SCAN_SEARCH_S
    for k, p in enumerate(placements):
        f = p["index"]
        if _confident(p):
            out.append((f, p["start"], p["speed"], near_s))
            continue
        places = []
        if k > 0 and _confident(placements[k - 1]):
            q = placements[k - 1]
            places.append((q["start"] + lengths[q["index"]] * q["speed"], q["speed"]))
        if k + 1 < len(placements) and _confident(placements[k + 1]):
            q = placements[k + 1]
            places.append((q["start"] - lengths[f] * q["speed"], q["speed"]))
        wide = len(places) < 2
        places.append((p["start"], p["speed"]))
        kept = []
        for start, speed in places:
            if all(abs(start - other) > near_s / 2 for other, _ in kept):
                kept.append((start, speed))
        out += [(f, start, speed, near_s) for start, speed in kept]
        if wide:
            out.append((f, p["start"], p["speed"], constants.GAP_SCAN_WIDE_S))
    return out


def windows_near(preds, follower_starts, join):
    """(left, right) lists of (follower t, predicted master u, speed, search, which prediction) for the
    windows either side of a Source 1 join."""
    w, hop, look = constants.GAP_SCAN_WINDOW_S, constants.GAP_SCAN_HOP_S, constants.GAP_SCAN_LOOK_S
    left, right = [], []
    for n, (f, start, speed, search) in enumerate(preds):
        a0, a1 = follower_starts[f], follower_starts[f + 1]
        t = np.arange(a0 + 0.5, a1 - 0.5 - w / speed, hop)
        u = start + (t - a0) * speed
        for side, sel in ((left, (u >= join - look - w - search) & (u + w <= join + search)),
                          (right, (u >= join - search) & (u <= join + look + search))):
            side += [(float(tt), float(uu), speed, search, n) for tt, uu in zip(t[sel], u[sel])]
    return left, right


def _match_window(master8, follower8, window):
    sr, w = spectral_match.SR, constants.GAP_SCAN_WINDOW_S
    t, pred, speed, search, _ = window
    seg = np.asarray(follower8[int(t * sr):int((t + w / speed) * sr) + 8])
    mov = np.interp(np.arange(int(w * sr)) / speed, np.arange(len(seg)), seg).astype(np.float32)
    lo = max(0.0, pred - search)
    hi = min(len(master8) / sr, pred + w + search)
    ref = np.asarray(master8[int(lo * sr):int(hi * sr)])
    if len(ref) <= len(mov) + 16 or np.std(mov) <= 1e-4 or np.std(ref) <= 1e-4:
        return None
    lag, q = spectral_match.match(ref, mov, 0.0)
    return t, lo + lag, q


def _sides(rows, b):
    """Good rows fully before and fully after the join at master time b."""
    w, look = constants.GAP_SCAN_WINDOW_S, constants.GAP_SCAN_LOOK_S
    good = rows[rows[:, 2] >= constants.GAP_SCAN_MIN_QUALITY] if len(rows) else rows
    return (good[(good[:, 1] + w <= b - 0.2) & (good[:, 1] >= b - look - w)],
            good[(good[:, 1] >= b + 0.2) & (good[:, 1] <= b + look)])


def _quick_side(match, windows, join, side, speed):
    """Rows of a few evenly spread windows on one side, for the first prediction whose line holds, or None."""
    w, look, n = constants.GAP_SCAN_WINDOW_S, constants.GAP_SCAN_LOOK_S, constants.GAP_SCAN_FIRST_WINDOWS
    for which in sorted({x[4] for x in windows if x[3] == constants.GAP_SCAN_SEARCH_S}):
        own = [x for x in windows if x[4] == which and
               (join - look - w + 0.5 <= x[1] <= join - w - 0.5 if side == 0 else
                join + 0.5 <= x[1] <= join + look - 0.5)]
        if len(own) < n:
            continue
        pick = [own[i] for i in np.linspace(0, len(own) - 1, n).round().astype(int)]
        rows = np.array([r for r in map(match, pick) if r])
        if len(rows) and _line(_sides(rows, join)[side], speed) is not None:
            return rows
    return None


def measure_join(master8, follower8, follower_starts, preds, join, speed):
    """(gap or None, windows matched) at one Source 1 join: a few windows a side first, all of them
    only when those do not settle it."""
    done = {}

    def match(x):
        if x not in done:
            done[x] = _match_window(master8, follower8, x)
        return done[x]
    left, right = windows_near(preds, follower_starts, join)
    quick = [_quick_side(match, ws, join, side, speed) for side, ws in enumerate((left, right))]
    if all(r is not None for r in quick):
        gap = gap_at(np.vstack(quick), join, speed)
        if gap is not None:
            return gap, len(done)
    if (quick[0] is None) != (quick[1] is None):
        side = 1 if quick[1] is None else 0
        found = _far_side(master8, follower8, follower_starts, quick[1 - side], join, side, speed)
        if found:
            rows = _quick_side(match, windows_near([found], follower_starts, join)[side], join, side, speed)
            gap = gap_at(np.vstack([rows, quick[1 - side]]), join, speed) if rows is not None else None
            if gap is not None:
                return gap, len(done)
    narrow = [x for x in left + right if x[3] == constants.GAP_SCAN_SEARCH_S]
    for ws in (narrow, left + right):
        rows = [r for r in map(match, ws) if r]
        gap = gap_at(np.array(rows) if rows else np.zeros((0, 3)), join, speed)
        if gap is not None:
            return gap, len(done)
    return None, len(done)


def _far_side(master8, follower8, follower_starts, known, join, side, speed):
    """A prediction (like predictions() makes) for the side of a join nothing was found on: windows of
    Source 1 there, looked for in the follower beyond where the known side ends. None when they do not
    agree on a place. known: rows of the other side."""
    sr, w = spectral_match.SR, constants.GAP_SCAN_WINDOW_S
    line = _line(_sides(known, join)[1 - side], speed)
    if line is None:
        return None
    t_edge = (join - line[1]) / line[0]                  # follower time where the known side reaches the join
    starts = join + np.array([1.0, 8.0, 15.0]) if side else join - w - np.array([1.0, 8.0, 15.0])
    offsets = []
    for u in starts:
        mov = np.asarray(master8[int(u * sr):int((u + w) * sr)]) if u >= 0 else np.zeros(0)
        if len(mov) < w * sr - 1 or np.std(mov) < 1e-4:
            continue
        best = None
        piece = constants.GAP_SCAN_FAR_PIECE_S
        for k in range(int(np.ceil(constants.GAP_SCAN_FAR_S / piece))):
            a = t_edge + k * piece - 2 if side else t_edge - (k + 1) * piece - 2
            b = a + piece + w + 4
            ref = np.asarray(follower8[int(max(a, 0) * sr):int(max(b, 0) * sr)])
            if len(ref) < len(mov) * 2:
                continue
            lag, q = spectral_match.match(ref, mov, 0.0)
            if best is None or q > best[1]:
                best = (max(a, 0) + lag, q)
        if best and best[1] >= constants.GAP_SCAN_MIN_QUALITY:
            offsets.append(best[0] - u / speed)
    if len(offsets) < 2:
        return None
    mid = float(np.median(offsets))
    if sum(abs(o - mid) < 0.5 for o in offsets) < 2:
        return None
    t = join / speed + mid                               # follower time of the join as this side sees it
    f = int(np.clip(np.searchsorted(follower_starts, t, side="right") - 1, 0, len(follower_starts) - 2))
    return f, join - (t - follower_starts[f]) * speed, speed, constants.GAP_SCAN_SEARCH_S


def _join_in_process(args):
    m_path, f_path, starts, preds, join, speed = args
    return measure_join(np.load(m_path, mmap_mode="r"), np.load(f_path, mmap_mode="r"), starts, preds, join, speed)


def _line(rows, speed):
    """Line u = c + s * t through the largest group of points that agree with each other at the
    follower's speed, or None. Wrong matches (a song that restarts matches its first try too) do
    not join the group, so they cannot pull the fit."""
    if len(rows) < 4:
        return None
    best = None
    for t0, u0, _ in rows:
        agree = np.abs(rows[:, 1] - u0 - speed * (rows[:, 0] - t0)) < 0.05
        if best is None or agree.sum() > best.sum():
            best = agree
    pts = rows[best]
    if len(pts) < 4:
        return None
    fit = np.polyfit(pts[:, 0], pts[:, 1], 1)
    if np.std(pts[:, 1] - np.polyval(fit, pts[:, 0])) > 0.02 or abs(fit[0] / speed - 1) > 0.01:
        return None
    return fit


def gap_at(rows, b, speed):
    """Gap in seconds of Source 1 at its join b, 0.0 if nothing is missing, None if unknown. The time
    between the two lines is scaled by speed, the follower's speed over whole files: the slope of a
    25 s line is loose enough to be off by a tenth of a second over a gap of minutes."""
    if not len(rows):
        return None
    left, right = _sides(rows, b)
    fl, fr = _line(left, speed), _line(right, speed)
    if fl is None or fr is None:
        return None
    a_end = (b - fl[1]) / fl[0]
    a_start = (b - fr[1]) / fr[0]
    gap = (a_start - a_end) * speed
    if gap < -constants.GAP_SCAN_MIN_S:
        return None          # the parts overlap: not a gap, leave it to the user
    return float(gap) if gap >= constants.GAP_SCAN_MIN_S else 0.0


def cache_key(master_shas, follower_shas, placements, extra=()):
    """What the answers depend on: both recordings' files, where the follower was placed, the settings."""
    settings = [v for k, v in sorted(vars(constants).items()) if k.startswith(("GAP_SCAN", "SPECTRAL", "PLACE_SURE"))]
    blob = json.dumps([list(master_shas), list(follower_shas), list(extra), settings,
                       [[round(p["start"], 2), round(p["speed"], 6)] for p in placements]], default=str)
    return hashlib.sha256(blob.encode()).hexdigest()[:20]


def measure_dense(master8, master_lengths, follower8, follower_lengths, placements, progress=None, workers=None,
                  cache_file=None):
    """Gap at each Source 1 join (seconds, 0.0, or None where the follower cannot tell). cache_file:
    a .json with an earlier answer, or where to keep this one."""
    if cache_file and Path(cache_file).exists():
        return json.loads(Path(cache_file).read_text())
    m_starts = np.concatenate([[0.0], np.cumsum(master_lengths)])
    f_starts = np.concatenate([[0.0], np.cumsum(follower_lengths)])
    joins = m_starts[1:-1]
    if not len(joins):
        return []
    preds = predictions(placements, f_starts)
    sure = [p["speed"] for p in placements if _confident(p)] or [p["speed"] for p in placements]
    speed = float(np.median(sure)) if sure else 1.0
    workers = min(workers or constants.GAP_SCAN_WORKERS, os.cpu_count() or 1, len(joins))
    gaps = [None] * len(joins)
    if workers < 2:
        for k, b in enumerate(joins):
            gaps[k] = measure_join(master8, follower8, f_starts, preds, b, speed)[0]
            if progress:
                progress((k + 1) / len(joins))
    else:
        with tempfile.TemporaryDirectory(dir=Path(cache_file).parent if cache_file else None) as tmp:
            paths = [str(Path(tmp) / n) for n in ("master8.npy", "follower8.npy")]
            np.save(paths[0], master8)
            np.save(paths[1], follower8)
            with ProcessPoolExecutor(max_workers=workers) as pool:
                jobs = {pool.submit(_join_in_process, (*paths, f_starts, preds, float(b), speed)): k
                        for k, b in enumerate(joins)}
                for n, fut in enumerate(as_completed(jobs), start=1):
                    gaps[jobs[fut]] = fut.result()[0]
                    if progress:
                        progress(n / len(joins))
    if cache_file:
        Path(cache_file).write_text(json.dumps(gaps))
    return gaps
