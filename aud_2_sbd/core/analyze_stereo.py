"""Stereo checks: correlation, side vs mid level, channel balance, DC offset."""
import numpy as np


def analyze(x, chunk=1 << 21):
    if x.shape[1] < 2:
        return {"correlation": 1.0, "side_vs_mid_db": -np.inf, "balance_db": 0.0, "dc": [0.0], "mono": True}
    sll = srr = slr = smid = sside = 0.0
    sl = sr_ = 0.0
    n = 0
    for i in range(0, x.shape[0], chunk):
        b = np.asarray(x[i:i + chunk], dtype=np.float64)
        left, right = b[:, 0], b[:, 1]
        sll += float(left @ left)
        srr += float(right @ right)
        slr += float(left @ right)
        mid, side = (left + right) / 2, (left - right) / 2
        smid += float(mid @ mid)
        sside += float(side @ side)
        sl += float(left.sum())
        sr_ += float(right.sum())
        n += len(left)
    corr = slr / np.sqrt(sll * srr) if sll > 0 and srr > 0 else 0.0
    return {
        "correlation": float(corr),
        "side_vs_mid_db": float(10 * np.log10((sside + 1e-20) / (smid + 1e-20))),
        "balance_db": float(10 * np.log10((srr + 1e-20) / (sll + 1e-20))),
        "dc": [sl / max(n, 1), sr_ / max(n, 1)],
        "mono": sside < 1e-9 * max(smid, 1e-20),
    }
