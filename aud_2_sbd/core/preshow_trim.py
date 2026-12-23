"""Suggest where the show starts on a recording that was left running early.

Loudness in PRESHOW_WINDOW_S windows: the first point after which the level stays PRESHOW_RISE_DB above
the opening minutes. Only a suggestion; a recording that starts loud gets none.
"""
import numpy as np

from aud_2_sbd import constants


def levels(x, sr):
    """dB per window over the first PRESHOW_LOOK_S."""
    n = int(constants.PRESHOW_WINDOW_S * sr)
    end = min(x.shape[0], int(constants.PRESHOW_LOOK_S * sr))
    return np.array([20 * np.log10(np.sqrt(np.mean(np.asarray(x[i:i + n], dtype=np.float32) ** 2)) + 1e-9)
                     for i in range(0, end - n + 1, n)])


def suggest(x, sr):
    """Seconds into the recording, or None."""
    lv = levels(x, sr)
    if len(lv) < 8:
        return None
    for k in range(2, len(lv) - 4):
        before = np.median(lv[:min(k, 8)])
        if lv[k] >= before + constants.PRESHOW_RISE_DB and np.min(lv[k:k + 4]) >= before + constants.PRESHOW_RISE_DB:
            return k * constants.PRESHOW_WINDOW_S
    return None
