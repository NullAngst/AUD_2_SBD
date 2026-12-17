"""What the report says about each track: which recordings play in it, and its loudness and true
peak before the cleanup chain (the blend or repaired recording) and after it (what was written)."""
import numpy as np

from aud_2_sbd.core import analyze_loudness


def levels(before, after, sr, start, end):
    """Loudness and true peak of frames [start, end) of the unprocessed and processed audio."""
    out = {}
    for key, x in (("in", before), ("out", after)):
        if x is None:
            continue
        seg = x[start:end]
        out[f"lufs_{key}"] = round(float(analyze_loudness.integrated_lufs(seg, sr)), 2)
        out[f"tp_{key}"] = round(float(analyze_loudness.true_peak_db(seg, sr=sr)), 2)
    if after is not None:
        out["lra"] = round(float(analyze_loudness.loudness_range(after[start:end], sr)), 1)
    return out


def labels(blend_sources):
    """'SBD' style names, with the source number added where two sources share a type."""
    types = [s["type"] for s in blend_sources]
    return [t if types.count(t) == 1 else f"{t} {s['id']}" for t, s in zip(types, blend_sources)]


def coverage(blend_sources, start, end, step=4410):
    """'SBD 100%, AUD 86%': how much of [start, end) each recording plays in. A recording with
    under 0.5% is left out."""
    if not blend_sources:
        return ""
    parts = []
    for name, s in zip(labels(blend_sources), blend_sources):
        w = np.asarray(s["weight"][start:end:step, 0]) > 0.5
        pct = 100.0 * w.mean() if len(w) else 0.0
        if pct >= 0.5:
            parts.append(f"{name} {pct:.0f}%")
    return ", ".join(parts)
