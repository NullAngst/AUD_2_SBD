"""Time maps between a source and the timeline, vectorized for drawing and playback.

A source's runs map its own time (knots_t) to timeline time (knots_v), piecewise linear. None
for runs means the source is not placed yet and is shown as is, starting at 0.
"""
import numpy as np


def to_source(runs, v):
    """Timeline times (array) to source times; NaN where no run covers the time."""
    v = np.asarray(v, dtype=np.float64)
    if runs is None:
        return v.copy()
    out = np.full(v.shape, np.nan)
    for r in runs:
        kv, kt = np.asarray(r["knots_v"]), np.asarray(r["knots_t"])
        m = (v >= kv[0]) & (v <= kv[-1])
        if m.any():
            out[m] = np.interp(v[m], kv, kt)
    return out


def to_timeline(runs, t):
    """Source times (array) to timeline times; NaN where no run covers the time."""
    t = np.asarray(t, dtype=np.float64)
    if runs is None:
        return t.copy()
    out = np.full(t.shape, np.nan)
    for r in runs:
        kt, kv = np.asarray(r["knots_t"]), np.asarray(r["knots_v"])
        m = (t >= kt[0]) & (t <= kt[-1])
        if m.any():
            out[m] = np.interp(t[m], kt, kv)
    return out


def end_time(runs, source_seconds):
    """Where the source ends on the timeline."""
    if runs is None:
        return float(source_seconds)
    return max((r["knots_v"][-1] for r in runs), default=0.0)
