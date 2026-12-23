"""Hard clipping: find the flat tops and redraw them.

A flat top is three or more samples in a row at the recording's own ceiling, with the wave clearly on
its way up into it (the top of a clean low note is nearly flat too, but it gets there gently). Each
one is redrawn with a cubic spline through the good samples either side, kept on the clipped side of
the ceiling and at most CLIP_MAX_OVER_DB above it. These are estimates of what was there, not
recoveries. The redrawn peaks go over full scale, so everything after this stays in float until the
limiter brings them down.
"""
import numpy as np
from scipy.interpolate import CubicSpline

from aud_2_sbd import constants

STEP = 1.5 / 32768          # flat to within one 16-bit step
APPROACH = 8.0 / 32768      # the wave moves at least this much in the sample before or after


def runs(x, ceiling):
    """[(start, end)] of flat tops in one channel."""
    hot = np.abs(x) >= ceiling - STEP
    d = np.diff(np.concatenate(([0], hot.astype(np.int8), [0])))
    starts, ends = np.where(d == 1)[0], np.where(d == -1)[0]
    keep = ends - starts >= constants.CLIP_RUN_MIN_SAMPLES
    starts, ends = starts[keep], ends[keep]
    if not len(starts):
        return []
    top = np.abs(x[starts])
    before = top - np.abs(x[np.maximum(starts - 1, 0)]) * np.sign(x[np.maximum(starts - 1, 0)] * x[starts])
    after = top - np.abs(x[np.minimum(ends, len(x) - 1)]) * np.sign(x[np.minimum(ends, len(x) - 1)] * x[starts])
    steep = (before >= APPROACH) | (after >= APPROACH)
    return list(zip(starts[steep].tolist(), ends[steep].tolist()))


def peak(x, chunk=1 << 21):
    return max((float(np.abs(np.asarray(x[i:i + chunk])).max()) for i in range(0, x.shape[0], chunk)), default=0.0)


def count(x, chunk=1 << 21):
    """{'samples', 'runs', 'longest'} over a (memmapped) recording, all channels."""
    ceiling = peak(x)
    out = {"samples": 0, "runs": 0, "longest": 0}
    if ceiling < 1e-3:
        return out
    pad = 64
    for i in range(0, x.shape[0], chunk):
        a = max(i - pad, 0)
        block = np.asarray(x[a:i + chunk + pad], dtype=np.float32)
        for c in range(block.shape[1]):
            for s, e in runs(block[:, c], ceiling):
                if i <= a + s < i + chunk:             # a run belongs to the chunk it starts in
                    out["samples"] += e - s
                    out["runs"] += 1
                    out["longest"] = max(out["longest"], e - s)
    return out


def _redraw(x, s, e, bad, ceiling):
    left = np.arange(max(s - 3 * constants.CLIP_CONTEXT, 0), s)
    right = np.arange(e, min(e + 3 * constants.CLIP_CONTEXT, len(x)))
    left = left[~bad[left]][-constants.CLIP_CONTEXT:]
    right = right[~bad[right]][:constants.CLIP_CONTEXT]
    if len(left) < 2 or len(right) < 2:
        return
    k = np.concatenate([left, right])
    y = CubicSpline(k, x[k].astype(np.float64))(np.arange(s, e))
    sign = np.sign(x[s])
    x[s:e] = sign * np.clip(sign * y, abs(x[s]), ceiling * 10 ** (constants.CLIP_MAX_OVER_DB / 20))


def process(block, ceiling):
    """A copy of the block with every flat top redrawn. A block with none comes back bit for bit."""
    out = np.array(block, dtype=np.float32)
    for c in range(out.shape[1]):
        found = runs(out[:, c], ceiling)
        if not found:
            continue
        bad = np.zeros(len(out), dtype=bool)
        for s, e in found:
            bad[s:e] = True
        x = out[:, c].copy()
        for s, e in found:
            _redraw(x, s, e, bad, ceiling)
        out[:, c] = x
    return out
