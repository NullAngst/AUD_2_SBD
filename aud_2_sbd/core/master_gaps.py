"""Measure the gaps between master files (video parts, tape flips, a power cut) from a later source.

When Source 1 comes in parts, the time between part A's end and part B's start is unknown.
A later source that plays straight through the gap knows it. measure_dense does this with
spectrum matching (core/spectral_match.py): windows of the follower are matched against
Source 1 just before and just after each join, a line is fitted on each side, and the two lines
say where on the follower's clock A ends and B starts. The difference, on Source 1's clock, is
the gap. Tested on a soundboard missing 4:29 at a power cut, against an audience recording that
kept rolling: measured to within a few ms of a hand alignment.

measure_gap is the older envelope method, which needs one follower file to cover both sides.
"""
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


def scan_rows(master8, follower8, follower_starts, placements, joins_u):
    """(follower t, master u, quality) for follower windows that land near a Source 1 join.
    Times in seconds; follower t is on the joined follower's clock, master u on Source 1's joined
    clock with no gaps. placements: matrix_place.place_files output on that gap-free timeline."""
    sr = spectral_match.SR
    w, hop = constants.GAP_SCAN_WINDOW_S, constants.GAP_SCAN_HOP_S
    look = constants.GAP_SCAN_LOOK_S
    joins_u = np.asarray(joins_u, dtype=float)
    rows = []
    for p in placements:
        f = p["index"]
        a0, a1 = follower_starts[f], follower_starts[f + 1]
        speed = p["speed"]
        search = constants.GAP_SCAN_SEARCH_S if _confident(p) else constants.GAP_SCAN_WIDE_S
        t = a0 + 0.5
        while t + w / speed < a1 - 0.5:
            pred = p["start"] + (t - a0) * speed
            if np.min(np.abs(joins_u - pred)) <= look + search + w:
                seg = follower8[int(t * sr):int((t + w / speed) * sr) + 8]
                mov = np.interp(np.arange(int(w * sr)) / speed, np.arange(len(seg)), seg).astype(np.float32)
                lo = max(0.0, pred - search)
                hi = min(len(master8) / sr, pred + w + search)
                ref = master8[int(lo * sr):int(hi * sr)]
                if len(ref) > len(mov) + 16 and np.std(mov) > 1e-4 and np.std(ref) > 1e-4:
                    lag, q = spectral_match.match(ref, mov, 0.0)
                    rows.append((t, lo + lag, q))
            t += hop
    return np.array(rows) if rows else np.zeros((0, 3))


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
    """Gap in seconds of Source 1 at its join b, 0.0 if nothing is missing, None if unknown."""
    w, look = constants.GAP_SCAN_WINDOW_S, constants.GAP_SCAN_LOOK_S
    good = rows[rows[:, 2] >= constants.GAP_SCAN_MIN_QUALITY] if len(rows) else rows
    if not len(good):
        return None
    left = good[(good[:, 1] + w <= b - 0.2) & (good[:, 1] >= b - look - w)]
    right = good[(good[:, 1] >= b + 0.2) & (good[:, 1] <= b + look)]
    fl, fr = _line(left, speed), _line(right, speed)
    if fl is None or fr is None:
        return None
    a_end = (b - fl[1]) / fl[0]
    a_start = (b - fr[1]) / fr[0]
    gap = (a_start - a_end) * (fl[0] + fr[0]) / 2
    if gap < -constants.GAP_SCAN_MIN_S:
        return None          # the parts overlap: not a gap, leave it to the user
    return float(gap) if gap >= constants.GAP_SCAN_MIN_S else 0.0


def measure_dense(master8, master_lengths, follower8, follower_lengths, placements):
    """Gap at each Source 1 join (seconds, 0.0, or None where the follower cannot tell)."""
    m_starts = np.concatenate([[0.0], np.cumsum(master_lengths)])
    f_starts = np.concatenate([[0.0], np.cumsum(follower_lengths)])
    joins = m_starts[1:-1]
    if not len(joins):
        return []
    rows = scan_rows(master8, follower8, f_starts, placements, joins)
    speed = float(np.median([p["speed"] for p in placements])) if placements else 1.0
    return [gap_at(rows, b, speed) for b in joins]
