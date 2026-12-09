"""Place every file of a source on the master timeline, then join files that are track splits.

A source's files are decoded and joined into one working file (source time t). Placement maps
source time to master timeline time v as a set of runs, each a piecewise-linear list of knots.
Consecutive files that land end to end (within JOIN_GAP_S) are splits of one recording, so
they share one position at the split and the map stays continuous: placed separately, track
splits missed by 5 to 84 ms in testing, which left dropouts at every track change.
"""
import numpy as np

from aud_2_sbd import constants
from aud_2_sbd.core import matrix_speed_sweep


def master_runs(file_lengths, gaps):
    """Runs for the master itself: its files laid end to end with gaps (seconds) after each file."""
    runs, t, v = [], 0.0, 0.0
    current = None
    for i, length in enumerate(file_lengths):
        if current is None:
            current = {"files": [i], "file_lengths": [length], "knots_t": [t], "knots_v": [v]}
        else:
            current["files"].append(i)
            current["file_lengths"].append(length)
        t += length
        v += length
        current["knots_t"].append(t)
        current["knots_v"].append(v)
        gap = gaps[i] if i < len(gaps) else 0.0
        if abs(gap) > 1e-6 and i < len(file_lengths) - 1:
            runs.append(current)
            current = None
            v += gap
    if current:
        runs.append(current)
    return runs


def timeline_envelope(runs, file_envs, total_s=None):
    """Envelope of the master timeline: each master file's envelope at its place, zeros in gaps."""
    hop = constants.ENVELOPE_HOP_S
    ends = [r["knots_v"][-1] for r in runs]
    total = total_s or (max(ends) if ends else 0.0)
    env = np.zeros(int(np.ceil(total / hop)) + 1)
    for r in runs:
        for k, fi in enumerate(r["files"]):
            start = int(round(r["knots_v"][k] / hop))
            e = file_envs[fi]
            n = min(len(e), len(env) - start)
            if n > 0:
                env[start:start + n] = e[:n]
    return env


def place_files(master_env, file_envs, file_lengths, overrides=None):
    """Coarse place + linear refine each file. overrides: {index: start_s} for files the user dragged."""
    placements = []
    for i, env in enumerate(file_envs):
        place = matrix_speed_sweep.coarse_place(master_env, env)
        start = place["start"]
        if overrides and i in overrides:
            start = float(overrides[i])
        fit = matrix_speed_sweep.linear_refine(master_env, env, place["ratio"], start)
        placements.append({
            "index": i, "start": fit["a"], "speed": fit["b"], "end": fit["a"] + fit["b"] * file_lengths[i],
            "score": place["score"], "next_best": place["next_best"], "residual_ms": fit["residual_ms"],
            "windows": f"{fit['windows_used']}/{fit['windows']}",
            "confident": place["score"] > 1.5 * max(place["next_best"], 0.05),
        })
    return placements


def join_runs(placements, file_lengths, join_gap_s=constants.JOIN_GAP_S):
    """Turn per-file placements into continuous runs. Returns runs and gap_to_next per file."""
    runs, current, t = [], None, 0.0
    for i, p in enumerate(placements):
        start_v, end_v = p["start"], p["end"]
        if current is not None:
            prev_end = current["knots_v"][-1]
            gap = start_v - prev_end
            placements[i - 1]["gap_to_next_ms"] = gap * 1000
            if abs(gap) < join_gap_s:
                mid = (prev_end + start_v) / 2
                current["knots_v"][-1] = mid
                current["files"].append(i)
                current["file_lengths"].append(file_lengths[i])
                current["knots_t"].append(t + file_lengths[i])
                current["knots_v"].append(end_v)
                t += file_lengths[i]
                continue
            runs.append(current)
        current = {"files": [i], "file_lengths": [file_lengths[i]], "knots_t": [t, t + file_lengths[i]],
                   "knots_v": [start_v, end_v]}
        t += file_lengths[i]
    if current:
        runs.append(current)
    return runs


def map_time(runs, t):
    """Source time to timeline time, None where t falls outside every run."""
    for r in runs:
        kt, kv = r["knots_t"], r["knots_v"]
        if kt[0] <= t <= kt[-1]:
            return float(np.interp(t, kt, kv))
    return None
