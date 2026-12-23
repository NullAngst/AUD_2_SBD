"""What the report says about each track: its loudness and true peak before the cleanup chain (the
blend or repaired recording) and after it (what was written). Which recordings play in it comes from
core/track_coverage.py."""
from aud_2_sbd.core import analyze_loudness


def levels(before, before_sr, after, after_sr, start_s, end_s):
    """Loudness and true peak of start_s..end_s in the unprocessed and the finished audio, which may
    run at different rates."""
    out = {}
    for key, x, sr in (("in", before, before_sr), ("out", after, after_sr)):
        if x is None:
            continue
        seg = x[int(start_s * sr):int(end_s * sr)]
        out[f"lufs_{key}"] = round(float(analyze_loudness.integrated_lufs(seg, sr)), 2)
        out[f"tp_{key}"] = round(float(analyze_loudness.true_peak_db(seg, sr=sr)), 2)
        if key == "out":
            out["lra"] = round(float(analyze_loudness.loudness_range(seg, sr)), 1)
    return out
