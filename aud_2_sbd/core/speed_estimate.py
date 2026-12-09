"""Speed error detection: exact against a reference recording, rough against the A440 grid.

The tuning-grid estimate cannot tell a tape running fast from a band tuned off A440, and it
folds anything past 50 cents. In testing it read a tape that ran 30 cents fast as 10 cents,
because the band sat 20 cents flat. The UI labels it rough for that reason.
"""
import numpy as np

from aud_2_sbd.core import matrix_speed_sweep


def from_tuning(audio, sr, max_seconds=180.0):
    import librosa
    n = min(audio.shape[0], int(max_seconds * sr))
    start = max(0, (audio.shape[0] - n) // 2)
    mono = np.asarray(audio[start:start + n], dtype=np.float32).mean(axis=1)
    y = librosa.resample(mono, orig_sr=sr, target_sr=22050)
    frac = float(librosa.estimate_tuning(y=y, sr=22050))   # fraction of a semitone, -0.5..0.5
    return {"cents": frac * 100, "method": "tuning grid (rough)"}


def from_reference(audio, sr, reference, ref_sr):
    """Ratio of the source against a reference of the same performance, from envelope matching."""
    env_a = matrix_speed_sweep.envelope(reference, ref_sr)
    env_b = matrix_speed_sweep.envelope(audio, sr)
    place = matrix_speed_sweep.coarse_place(env_a, env_b)
    ratio = place["ratio"]          # how much the source must stretch to fit the reference
    cents = 1200 * np.log2(ratio)
    return {"cents": float(cents), "confidence": place["score"], "uniqueness": place["next_best"],
            "method": "reference recording"}
