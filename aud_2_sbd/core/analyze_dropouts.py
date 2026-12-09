"""Find digital dropouts (runs of exact zeros inside the recording), split into fillable and too long."""
import numpy as np

from aud_2_sbd import constants


def analyze(x, sr, chunk=1 << 21):
    lo = max(1, int(constants.DROPOUT_MIN_MS / 1000 * sr))
    fill_max = int(constants.DROPOUT_FILL_MAX_MS / 1000 * sr)
    short, long_ = [], []
    run_start = None
    seen_audio = False
    for i in range(0, x.shape[0], chunk):
        silent = np.all(np.asarray(x[i:i + chunk]) == 0, axis=1)
        prev = 1 if run_start is not None else 0
        d = np.diff(np.concatenate(([prev], silent.astype(np.int8))))
        for j in np.flatnonzero(d):
            pos = i + j
            if d[j] == 1:
                run_start = pos if seen_audio else None   # leading silence is not a dropout
            else:
                if run_start is not None:
                    n = pos - run_start
                    if n >= lo:
                        (short if n <= fill_max else long_).append((run_start / sr, pos / sr))
                run_start = None
                seen_audio = True
        if not seen_audio and not np.all(silent):
            seen_audio = True
    # a run still open at the end is trailing silence, not a dropout
    return {"short": short[:5000], "long": long_[:5000]}
