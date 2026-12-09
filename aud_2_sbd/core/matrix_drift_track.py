"""Follow drift between a placed source and the reference already on the timeline.

Envelope placement is good to about 10 to 15 ms, which is fine for finding where a file goes
and not for layering: tested, the AUD wandered up to 40 ms from the SBD before this step and
3.6 ms after. Most 1 s windows in crowd noise have no confident lock, so interpolation between
confident windows is the normal case.
"""
import numpy as np
from scipy import signal
from scipy.ndimage import median_filter

from aud_2_sbd import constants


def track(reference, moving, coverage, sr, window_s=constants.TRACK_WINDOW_S, hop_s=constants.TRACK_HOP_S,
          search_ms=constants.TRACK_SEARCH_MS, progress=None):
    """Offsets (seconds) by which `moving` must shift later to line up with `reference`, both on
    the timeline. coverage: boolean-ish array where both have audio. Returns times, offsets, scores."""
    sos = signal.butter(4, constants.TRACK_BAND_HZ, btype="band", fs=sr, output="sos")
    w, h, r = int(window_s * sr), int(hop_s * sr), int(search_ms / 1000 * sr)
    idx = np.flatnonzero(np.asarray(coverage).reshape(-1) > 0.5)
    if len(idx) < w + 2 * r:
        return np.zeros(0), np.zeros(0), np.zeros(0)
    first, last = int(idx[0]), int(idx[-1])
    times, offs, scores = [], [], []
    starts = list(range(first + r, last - w - r, h))
    span = 120 * sr
    for c0 in range(0, len(starts), max(1, span // h)):
        group = starts[c0:c0 + max(1, span // h)]
        if not group:
            continue
        a0, a1 = group[0] - r - sr, group[-1] + w + r + sr
        a0 = max(a0, 0)
        ref = signal.sosfiltfilt(sos, np.asarray(reference[a0:a1], dtype=np.float64).mean(axis=1))
        mov = signal.sosfiltfilt(sos, np.asarray(moving[a0:a1], dtype=np.float64).mean(axis=1))
        cov = np.asarray(coverage[a0:a1]).reshape(-1)
        for st in group:
            s = st - a0
            if s - r < 0 or s + w + r > len(ref) or cov[s:s + w].mean() < 0.99:
                continue
            seg = mov[s:s + w]
            e = float(seg @ seg)
            if e < 1e-12:
                continue
            cc = signal.correlate(ref[s - r:s + w + r], seg, mode="valid")
            j = int(np.argmax(cc))
            d = 0.0
            if 0 < j < len(cc) - 1:
                den = cc[j - 1] - 2 * cc[j] + cc[j + 1]
                d = 0.5 * (cc[j - 1] - cc[j + 1]) / den if den else 0.0
            nrm = cc[j] / np.sqrt(e * float(ref[s - r + j:s - r + j + w] @ ref[s - r + j:s - r + j + w]) + 1e-20)
            times.append((st + w / 2) / sr)
            offs.append((j + d - r) / sr)
            scores.append(float(nrm))
        if progress:
            progress(min((c0 + len(group)) / len(starts), 1.0))
    return np.array(times), np.array(offs), np.array(scores)


def smooth(times, offsets, scores, min_score=constants.TRACK_MIN_CONFIDENCE):
    """Confident windows only, median then Savitzky-Golay. Returns (times, offsets, confident share)."""
    ok = (scores > min_score) & np.isfinite(offsets)
    t, o = times[ok], offsets[ok]
    if len(o) >= 7:
        o = median_filter(o, size=7, mode="nearest")
    if len(o) >= 11:
        o = signal.savgol_filter(o, 11, 2)
    return t, o, float(ok.mean()) if len(ok) else 0.0


def find_jumps(times, offsets, jump_ms=constants.TRACK_JUMP_MS):
    """Times where the smoothed offset steps by more than jump_ms between neighbours (a cut or splice)."""
    if len(offsets) < 2:
        return []
    d = np.abs(np.diff(offsets)) * 1000
    return [float((times[i] + times[i + 1]) / 2) for i in np.flatnonzero(d > jump_ms)]


def apply_to_runs(runs, times, offsets, segment_s=constants.WARP_SEGMENT_S, pins=()):
    """New runs with a knot every segment_s of source time, each moved by the tracked offset at
    its timeline position, then pulled onto any sync pins. Pins: [{"timeline_s", "source_t"}]."""
    new = []
    for r in runs:
        kt0, kv0 = np.asarray(r["knots_t"]), np.asarray(r["knots_v"])
        kt = np.unique(np.concatenate([np.arange(kt0[0], kt0[-1], segment_s), kt0]))
        kv = np.interp(kt, kt0, kv0)
        if len(times):
            kv = kv + np.interp(kv, times, offsets)
        pin_t = [p["source_t"] for p in pins if kt[0] <= p["source_t"] <= kt[-1]]
        if pin_t:
            pin_err = [p["timeline_s"] - float(np.interp(p["source_t"], kt, kv))
                       for p in pins if kt[0] <= p["source_t"] <= kt[-1]]
            order = np.argsort(pin_t)
            pin_t = np.asarray(pin_t)[order]
            pin_err = np.asarray(pin_err)[order]
            kt = np.unique(np.concatenate([kt, pin_t]))
            kv = np.interp(kt, np.asarray(r["knots_t"]), np.asarray(r["knots_v"]))
            if len(times):
                kv = kv + np.interp(kv, times, offsets)
            kv = kv + np.interp(kt, pin_t, pin_err)
        new.append({**r, "knots_t": kt.tolist(), "knots_v": kv.tolist()})
    return new
