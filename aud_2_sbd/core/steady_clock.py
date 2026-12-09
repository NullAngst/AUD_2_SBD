"""Pick the steadiest source and re-time the whole matrix on its clock.

Sources align to Source 1, but the finished matrix runs at the speed of whichever source
drifts least against the others. In testing, an SBD tape slowed by 0.25% over 20 minutes
against a video while the AUD moved by 0.08%. Ties go by type: video, DAT, other, SBD, AUD.
"""
import numpy as np

from aud_2_sbd import constants


def speed_profile(runs, grid):
    """Timeline seconds per source second, sampled on the timeline grid (NaN where uncovered)."""
    out = np.full(len(grid), np.nan)
    for r in runs:
        kt, kv = np.asarray(r["knots_t"]), np.asarray(r["knots_v"])
        for k in range(len(kt) - 1):
            if kt[k + 1] <= kt[k]:
                continue
            slope = (kv[k + 1] - kv[k]) / (kt[k + 1] - kt[k])
            m = (grid >= kv[k]) & (grid < kv[k + 1])
            out[m] = slope
    return out


def steadiness(all_runs, step_s=10.0):
    """For each source, the mean spread of its speed against every other source it overlaps.
    Lower is steadier. Returns list (None where a source overlaps nothing)."""
    end = max(r["knots_v"][-1] for runs in all_runs for r in runs)
    grid = np.arange(0.0, end, step_s)
    prof = [speed_profile(runs, grid) for runs in all_runs]
    scores = []
    for i, pi in enumerate(prof):
        spreads = []
        for j, pj in enumerate(prof):
            if i == j:
                continue
            m = np.isfinite(pi) & np.isfinite(pj)
            if m.sum() >= 3:
                spreads.append(float(np.std(np.log(pi[m] / pj[m]))))
        scores.append(float(np.mean(spreads)) if spreads else None)
    return scores


def pick(all_runs, types, tie_tolerance=0.1):
    scores = steadiness(all_runs)
    valid = [(s, i) for i, s in enumerate(scores) if s is not None]
    if not valid:
        return 0, scores
    best = min(s for s, _ in valid)
    close = [i for s, i in valid if s <= best * (1 + tie_tolerance) + 1e-6]
    order = {t: k for k, t in enumerate(constants.STEADY_TYPE_ORDER)}
    close.sort(key=lambda i: (order.get(types[i], 99), scores[i]))
    return close[0], scores


def clock_function(steady_runs):
    """Piecewise-linear map from master timeline time to steady time: inside the steady source the
    timeline follows that source's own seconds; outside it, the nearest run's speed carries on."""
    xs, ys = [], []
    runs = sorted(steady_runs, key=lambda r: r["knots_v"][0])
    base = None
    last_v, last_y, last_slope = None, None, 1.0
    for r in runs:
        kt, kv = np.asarray(r["knots_t"]), np.asarray(r["knots_v"])
        if base is None:
            y0 = kv[0]
        else:
            y0 = last_y + (kv[0] - last_v) / last_slope
        ys_run = y0 + (kt - kt[0])
        xs.extend(kv.tolist())
        ys.extend(ys_run.tolist())
        base = True
        last_v, last_y = kv[-1], ys_run[-1]
        if len(kt) >= 2 and kv[-1] > kv[-2]:
            last_slope = (kv[-1] - kv[-2]) / (kt[-1] - kt[-2])
    xs, ys = np.asarray(xs), np.asarray(ys)
    order = np.argsort(xs)
    xs, ys = xs[order], ys[order]
    if len(xs) >= 2:
        s0 = (ys[1] - ys[0]) / (xs[1] - xs[0]) if xs[1] > xs[0] else 1.0
        s1 = (ys[-1] - ys[-2]) / (xs[-1] - xs[-2]) if xs[-1] > xs[-2] else 1.0
    else:
        s0 = s1 = 1.0

    def f(v):
        v = np.asarray(v, dtype=float)
        if len(xs) == 0:
            return v
        y = np.interp(v, xs, ys)
        y = np.where(v < xs[0], ys[0] + (v - xs[0]) * s0, y)
        y = np.where(v > xs[-1], ys[-1] + (v - xs[-1]) * s1, y)
        return y
    return f


def retime(runs, f):
    """Apply the clock function to every knot, then shift everything so the timeline starts at 0."""
    return [{**r, "knots_t": list(r["knots_t"]), "knots_v": f(r["knots_v"]).tolist()} for r in runs]


def shift_to_zero(all_runs):
    start = min(r["knots_v"][0] for runs in all_runs for r in runs)
    return [[{**r, "knots_v": [v - start for v in r["knots_v"]]} for r in runs] for runs in all_runs], start
