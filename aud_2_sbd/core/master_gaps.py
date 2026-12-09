"""Measure the gaps between master files (video parts, tape flips) from a later source.

When Source 1 comes in parts, the time between part A's end and part B's start is unknown.
A later source that plays straight through the gap knows it: place that source's file
against A and against B separately, and the two fits put B's start on A's clock.
"""
from aud_2_sbd.core import matrix_speed_sweep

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
