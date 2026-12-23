"""Even out level and tone from song to song.

For recordings where someone rode the gain, and for sets put together from several nights, where one
gain for the whole show fixes nothing. Each song goes to the median loudness of the songs; quiet pieces
(an intro, an outro, a piano piece) sit a few LU under. The tone of each song moves halfway to the
set's average. The gain slides to a midpoint around every track edge, so nothing steps at a gapless
join.

Suggested when one recording's songs spread more than SET_SUGGEST_SPREAD_LU, never switched on by
itself: on a healthy board recording the level changes belong to the show.
"""
import numpy as np

from aud_2_sbd import constants
from aud_2_sbd.core import long_term_spectrum as lts


def spread(lufs, quiet):
    """LU between the loudest and the quietest full-band song."""
    songs = [v for v, q in zip(lufs, quiet) if not q and np.isfinite(v)]
    return max(songs) - min(songs) if len(songs) > 1 else 0.0


def suggested(lufs, quiet):
    return spread(lufs, quiet) > constants.SET_SUGGEST_SPREAD_LU


def gains(lufs, quiet, typed=None):
    """dB per track. typed: gains the user typed over, None where they did not."""
    songs = [v for v, q in zip(lufs, quiet) if not q and np.isfinite(v)]
    if not songs:
        songs = [v for v in lufs if np.isfinite(v)] or [0.0]
    target = float(np.median(songs))
    out = []
    for i, (v, q) in enumerate(zip(lufs, quiet)):
        if typed and typed[i] is not None:
            out.append(float(typed[i]))
        elif not np.isfinite(v):
            out.append(0.0)
        else:
            out.append(target + (constants.SET_QUIET_DB if q else 0.0) - v)
    return out


def tone_curves(spectra, seconds, quiet):
    """A curve per track toward the average of the full-band songs, None for quiet pieces."""
    songs = [i for i, q in enumerate(quiet) if not q]
    if len(songs) < 2:
        return [None] * len(spectra)
    ref = lts.average([lts_shape(spectra[i]) for i in songs], [seconds[i] for i in songs])
    amount, cap = constants.SET_TONE
    lo, hi = constants.SET_TONE_RANGE_HZ
    return [None if quiet[i] else lts.limited(lts.centred(ref - spectra[i]), amount, cap, lo, hi)
            for i in range(len(spectra))]


def lts_shape(db):
    """A spectrum moved to the same mid level as the others, so a loud song does not outvote a quiet one."""
    return lts.centred(db)


def gain_curve(spans, gains_db, times):
    """dB at each time (seconds): flat inside a track, sliding to the midpoint with its neighbour over
    the last SET_EDGE_S and on from there over the first SET_EDGE_S of the next. spans: [(start, end)]."""
    t, g = [], []
    for i, ((a, b), v) in enumerate(zip(spans, gains_db)):
        edge = min(constants.SET_EDGE_S, (b - a) / 3)
        first = v if i == 0 else (gains_db[i - 1] + v) / 2
        last = v if i == len(spans) - 1 else (v + gains_db[i + 1]) / 2
        t += [a, a + edge, b - edge, b - 1e-7]
        g += [first, v, v, last]
    return np.interp(times, t, g)
