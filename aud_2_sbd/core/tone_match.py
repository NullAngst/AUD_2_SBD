"""Ease a track only one recording has toward the sound of the blended ones around it.

In a blend, a song one recording missed stands out as duller or narrower than its neighbours. Its
long-term spectrum is compared with the average of the blended tracks, and a gentle curve moves it
part of the way there, more for a later recording's song than for one of Source 1's own. The curve is
centred on 200 Hz to 4 kHz, so it changes tone and leaves level alone. Top end that was never recorded
is not rebuilt: a dull recording gets the capped lift, and the report says it was dull.
"""
import numpy as np

from aud_2_sbd import constants
from aud_2_sbd.core import long_term_spectrum as lts


def curve(track_db, blend_db, from_lead):
    """The correction on long_term_spectrum.GRID_HZ, from two spectra on that grid."""
    amount, cap = constants.TONE_LEAD if from_lead else constants.TONE_OTHER
    lo, hi = constants.TONE_RANGE_HZ
    return lts.limited(lts.centred(blend_db - track_db), amount, cap, lo, hi)


def width(from_lead):
    """Side gain above TONE_WIDTH_HZ."""
    return constants.TONE_WIDTH_LEAD if from_lead else constants.TONE_WIDTH_OTHER


def is_dull(track_db):
    """Next to nothing above TONE_DULL_HZ, compared with 1 to 4 kHz."""
    g = lts.GRID_HZ
    top = np.mean(track_db[(g >= constants.TONE_DULL_HZ * 1.1) & (g <= 14000)])
    mid = np.mean(track_db[(g >= 1000) & (g <= 4000)])
    return bool(top < mid - 45)


def single_recording(coverage):
    """The source id a track plays from alone, or None. coverage: {source id: share 0..1}."""
    playing = [sid for sid, c in coverage.items() if c >= constants.SINGLE_COVERAGE]
    return playing[0] if len(playing) == 1 else None
