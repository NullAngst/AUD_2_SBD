"""Min/max peaks for the waveform overview, computed once per render from the memmapped audio."""
import numpy as np


def compute(audio, buckets=4000, chunk=1 << 20):
    frames = audio.shape[0]
    if frames == 0:
        return np.zeros(buckets), np.zeros(buckets)
    per = max(frames // buckets, 1)
    n = frames // per
    mins = np.zeros(n, dtype=np.float32)
    maxs = np.zeros(n, dtype=np.float32)
    rows = max(chunk // per, 1) * per
    for i in range(0, n * per, rows):
        block = np.asarray(audio[i:min(i + rows, n * per)], dtype=np.float32).mean(axis=1)
        k = len(block) // per
        if k == 0:
            continue
        shaped = block[:k * per].reshape(k, per)
        mins[i // per:i // per + k] = shaped.min(axis=1)
        maxs[i // per:i // per + k] = shaped.max(axis=1)
    return mins, maxs
