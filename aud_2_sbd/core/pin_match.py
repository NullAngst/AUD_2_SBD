"""Fine-tune the track 2 side of a sync pin by matching the music around track 1's side.

Clicking "the same hit" by eye is good to a few milliseconds at best, and an audience tape and a
soundboard draw the same hit differently, so snapping each click to its own nearest attack makes
things worse (tested: 15 ms median error against 2 ms for the raw clicks). Matching the music does
not have that problem: one-second windows from both tracks, their delay found by GCC-PHAT
(core/gcc_phat.py) within PIN_MATCH_SEARCH_S of the click, over PIN_MATCH_SPANS_S around the pin.
The answer is the median over the windows that lock on. Drift over a few seconds is far below a
millisecond.

Returns the click unchanged when too few windows lock on, so a pin on a quiet or smeared spot
stays where it was put.
"""
import numpy as np

from aud_2_sbd import constants
from aud_2_sbd.core import gcc_phat


def refine(a1, t1, a2, t2, sr, speed=None):
    """(t2 refined, speed, windows that locked on).

    speed: track 1 seconds per track 2 second, from the lineup so far. None for the first pin,
    when it is not known yet: then every speed within PIN_MATCH_SPEED_RANGE is tried, which also
    gives a first speed estimate from a single pin. A pin in a quiet stretch (an intro, applause)
    may not lock on over PIN_MATCH_SPANS_S[0]; wider spans are tried before giving up."""
    best = (t2, speed, 0)
    for span in constants.PIN_MATCH_SPANS_S:
        result = _refine(a1, t1, a2, t2, sr, speed, span)
        if result[2] >= constants.PIN_MATCH_MIN_WINDOWS:
            return result
        if result[2] > best[2]:
            best = (t2, speed, result[2])
    return best


def _refine(a1, t1, a2, t2, sr, speed, span):
    half = span / 2
    search = constants.PIN_MATCH_SEARCH_S
    pad = search + 0.5
    lo, hi = constants.PIN_MATCH_SPEED_RANGE
    # read enough of track 2 for the slowest speed tried, plus a little for rounding at the edges
    slowest = min(speed or lo, lo)
    ref = _mono(a1, t1 - half - pad, 2 * (half + pad), sr)
    mov_start = t2 - (half + pad) / slowest - 0.05
    mov = _mono(a2, mov_start, 2 * (half + pad) / slowest + 0.1, sr)
    if ref is None or mov is None:
        return t2, speed, 0
    candidates = [speed] if speed else list(np.arange(lo, hi + 1e-9, constants.PIN_MATCH_SPEED_STEP))
    tried = [(sp, _offsets(ref, mov, mov_start, t2, sp, sr, half, pad, search)) for sp in candidates]
    most = max(len(o) for _, o in tried)
    if most < constants.PIN_MATCH_MIN_WINDOWS:
        return t2, speed, most
    # at a wrong speed the windows' offsets drift steadily across the span; at the right one they
    # agree. Of the speeds that lock on (nearly) best, take the one whose windows agree most.
    pool = [(sp, o) for sp, o in tried if len(o) >= max(constants.PIN_MATCH_MIN_WINDOWS, most - 1)]
    sp, offsets = min(pool, key=lambda so: float(np.std(so[1])))
    count = len(offsets)
    # a real match locks on in a fair share of the windows and they agree; chance matches in
    # unrelated audio are few and scattered
    windows = len(np.arange(-half + constants.TRACK_WINDOW_S / 2, half - constants.TRACK_WINDOW_S / 2 + 1e-9,
                            constants.TRACK_HOP_S))
    spread = float(np.median(np.abs(np.asarray(offsets) - np.median(offsets))))
    if count < constants.PIN_MATCH_MIN_FRACTION * windows or spread > constants.PIN_MATCH_MAX_SPREAD_S:
        return t2, speed, 0
    # track 2 must move later on track 1's clock by the offset: earlier in its own time
    return t2 - float(np.median(offsets)) / sp, sp, count


def _offsets(ref, mov, mov_start, t2, speed, sr, half, pad, search):
    """Offsets of the windows that lock on, with track 2 put on track 1's clock at this speed."""
    # sample i of the stretched track 2 is track 2 time t2 + (i - centre) / sr / speed
    n = len(ref)
    centre = n // 2
    pos = ((t2 - mov_start) + (np.arange(n) - centre) / sr / speed) * sr
    if pos[0] < 0 or pos[-1] > len(mov) - 1:
        return []
    m = np.interp(pos, np.arange(len(mov)), mov)
    w = int(constants.TRACK_WINDOW_S * sr)
    r = int(search * sr)
    out = []
    for c in np.arange(-half + constants.TRACK_WINDOW_S / 2, half - constants.TRACK_WINDOW_S / 2 + 1e-9,
                       constants.TRACK_HOP_S):
        s = centre + int(c * sr) - w // 2
        if s - r < 0 or s + w + r > n:
            continue
        lag, locked = gcc_phat.delay(ref[s - r:s + w + r], m[s:s + w], sr, r)
        if locked:
            out.append(lag / sr)
    return out


def _mono(audio, start_s, seconds, sr):
    a = int(round(start_s * sr))
    b = a + int(round(seconds * sr))
    if a < 0 or b > audio.shape[0] or b - a < 64:
        return None
    x = np.asarray(audio[a:b], dtype=np.float64)
    return x.mean(axis=1) if x.ndim == 2 else x
