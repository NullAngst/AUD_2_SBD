"""Find clipped stretches: runs of samples sitting at the file's own maximum."""
import numpy as np

from aud_2_sbd import constants


def analyze(x, sr, chunk=1 << 21):
    peak = 0.0
    for i in range(0, x.shape[0], chunk):
        peak = max(peak, float(np.max(np.abs(np.asarray(x[i:i + chunk])))))
    if peak <= 0:
        return {"clipped_samples": 0, "clip_regions": [], "peak": 0.0}
    level = 0.999 * peak
    total = 0
    regions = []
    for i in range(0, x.shape[0], chunk):
        block = np.abs(np.asarray(x[i:i + chunk]))
        for c in range(block.shape[1]):
            hot = block[:, c] >= level
            d = np.diff(np.concatenate(([0], hot.astype(np.int8), [0])))
            starts, ends = np.where(d == 1)[0], np.where(d == -1)[0]
            lengths = ends - starts
            keep = lengths >= constants.CLIP_RUN_MIN_SAMPLES
            total += int(lengths[keep].sum())
            regions += [((i + s) / sr, (i + e) / sr) for s, e in zip(starts[keep], ends[keep])]
    regions.sort()
    return {"clipped_samples": total, "clip_regions": regions[:5000], "peak": peak}
