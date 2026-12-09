"""Envelopes, speed sweep and coarse placement of one recording against another.

Works on spectral-flux onset envelopes at 10 ms resolution, which survive lossy encoding and
the lack of phase coherence between an audience mic and a desk feed.
"""
import numpy as np
from scipy import signal

from aud_2_sbd import constants

HOP = constants.ENVELOPE_HOP_S


def envelope(audio, sr, chunk_frames=4000):
    """Onset envelope, computed chunk by chunk so long files fit in memory, clipped so one loud
    transient cannot outvote a whole song."""
    x = np.asarray(audio) if not hasattr(audio, "shape") else audio
    nfft = constants.ENVELOPE_NFFT
    win = np.hanning(nfft).astype(np.float32)
    freqs = np.fft.rfftfreq(nfft, 1 / sr)
    band = (freqs > constants.ENVELOPE_BAND_HZ[0]) & (freqs < constants.ENVELOPE_BAND_HZ[1])
    out, prev = [], None
    total = x.shape[0]
    # frame k starts at round(k * HOP * sr), so frame times stay exact when HOP * sr is not a whole
    # number of samples (220.5 at 22.05 kHz); a rounded fixed hop would run the clock 0.23% off
    n_frames = int((total - nfft) / (HOP * sr)) + 1 if total >= nfft else 0
    offs = np.arange(nfft)
    for k0 in range(0, n_frames, chunk_frames):
        pos = np.round(np.arange(k0, min(k0 + chunk_frames, n_frames)) * HOP * sr).astype(np.int64)
        pos = pos[pos + nfft <= total]
        if not len(pos):
            break
        seg = np.asarray(x[pos[0]:pos[-1] + nfft], dtype=np.float32)
        if seg.ndim == 2:
            seg = seg.mean(axis=1)
        frames = seg[(pos - pos[0])[:, None] + offs]
        mag = np.log1p(1000 * np.abs(np.fft.rfft(frames * win, axis=1)[:, band])).astype(np.float32)
        if prev is not None:
            mag = np.vstack([prev, mag])
        out.append(np.maximum(np.diff(mag, axis=0), 0).sum(axis=1))
        prev = mag[-1:]
    if not out:
        return np.zeros(1)
    fl = np.concatenate(out).astype(np.float64)
    k = int(2 / HOP)
    fl = fl - np.convolve(fl, np.ones(k) / k, mode="same")
    fl = fl / (fl.std() + 1e-9)
    fl = np.clip(fl, *constants.ENVELOPE_CLIP_STD)
    fl = fl - fl.mean()
    return fl / (fl.std() + 1e-9)


def stretch(env, ratio):
    n = max(int(round(len(env) * ratio)), 2)
    return np.interp(np.linspace(0, len(env) - 1, n), np.arange(len(env)), env)


def _score(master, follower):
    c = signal.fftconvolve(master, follower[::-1], mode="full")
    return c / np.sqrt(np.sum(follower ** 2) * np.sum(master ** 2) / len(master) * len(follower) + 1e-12)


def coarse_place(master_env, follower_env, search_pct=constants.SPEED_SEARCH_PCT,
                 step_pct=constants.SPEED_COARSE_STEP_PCT, fine_step_pct=constants.SPEED_FINE_STEP_PCT,
                 ratio_center=1.0):
    """Best (ratio, start) of follower on master. ratio > 1 means the follower must be stretched
    longer to fit, i.e. it runs fast. Also reports the best score elsewhere, so a match that is
    not clearly better than any other spot can be flagged."""
    def sweep(ratios):
        best = None
        for r in ratios:
            fi = stretch(follower_env, r)
            nrm = _score(master_env, fi)
            j = int(np.argmax(nrm))
            if best is None or nrm[j] > best[0]:
                best = (float(nrm[j]), float(r), (j - len(fi) + 1) * HOP, nrm, j)
        return best
    coarse = np.arange(ratio_center - search_pct / 100, ratio_center + search_pct / 100 + 1e-9, step_pct / 100)
    best = sweep(coarse)
    fine = np.arange(best[1] - step_pct / 100, best[1] + step_pct / 100 + 1e-9, fine_step_pct / 100)
    best = sweep(fine)
    score, ratio, start, nrm, j = best
    away = np.ones(len(nrm), dtype=bool)
    away[max(0, j - int(5 / HOP)):j + int(5 / HOP)] = False
    next_best = float(nrm[away].max()) if away.any() else 0.0
    return {"ratio": ratio, "start": float(start), "score": score, "next_best": next_best}


def linear_refine(master_env, follower_env, ratio, start, win_s=constants.REFINE_WINDOW_S,
                  step_s=constants.REFINE_STEP_S, search_s=constants.REFINE_SEARCH_S):
    """Windowed offsets fitted to a line: master_time = a + b * follower_time. Returns dict."""
    w, s, r = int(win_s / HOP), int(step_s / HOP), int(search_s / HOP)
    ts, vs, ws = [], [], []
    for st in range(0, max(len(follower_env) - w, 0) + 1, s):
        seg = stretch(follower_env[st:st + w], ratio)
        expected = start + st * HOP * ratio
        lo = int(round(expected / HOP)) - r
        if lo < 0 or lo + len(seg) + 2 * r > len(master_env):
            continue
        ref = master_env[lo:lo + len(seg) + 2 * r]
        c = signal.correlate(ref, seg, mode="valid")
        j = int(np.argmax(c))
        d = 0.0
        if 0 < j < len(c) - 1:
            den = c[j - 1] - 2 * c[j] + c[j + 1]
            d = 0.5 * (c[j - 1] - c[j + 1]) / den if den else 0.0
            if not np.isfinite(d) or abs(d) > 1:
                d = 0.0
        nrm = c[j] / np.sqrt(np.sum(seg ** 2) * np.sum(ref[j:j + len(seg)] ** 2) + 1e-12)
        if not np.isfinite(nrm):
            continue
        ts.append(st * HOP)
        vs.append((lo + j + d) * HOP)
        ws.append(max(float(nrm), 0.0))
    ts, vs, ws = map(np.asarray, (ts, vs, ws))
    keep = ws > constants.REFINE_MIN_CONFIDENCE
    if keep.sum() >= 2:
        b, a = np.polyfit(ts[keep], vs[keep], 1, w=ws[keep])
        resid = vs[keep] - (a + b * ts[keep])
        return {"a": float(a), "b": float(b), "residual_ms": float(np.std(resid) * 1000),
                "windows_used": int(keep.sum()), "windows": int(len(ts))}
    return {"a": float(start), "b": float(ratio), "residual_ms": float("nan"),
            "windows_used": int(keep.sum()), "windows": int(len(ts))}
