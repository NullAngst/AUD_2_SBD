"""Walk a show-length array in chunks, so no job holds a whole show in memory.

Every long render goes through here: read a chunk with some overlap on each side, let a function
work on it, write the middle. The function gets float32 and may use float64 inside, since only one
chunk of it exists at a time.
"""
import numpy as np

from aud_2_sbd import constants
from aud_2_sbd.core import working_file


def spans(frames, chunk):
    """(start, end) of each chunk."""
    chunk = max(int(chunk), 1)
    return [(i, min(i + chunk, frames)) for i in range(0, frames, chunk)]


def read(src, a, b):
    """Frames a..b as float32 stereo, zeros where that runs past either end."""
    n, ch = src.shape
    out = np.zeros((b - a, 2), dtype=np.float32)
    lo, hi = max(a, 0), min(b, n)
    if hi > lo:
        x = np.asarray(src[lo:hi], dtype=np.float32)
        out[lo - a:hi - a] = x if ch == 2 else np.repeat(x[:, :1], 2, axis=1)
    return out


def process(src, out_path, sr, fn, margin_s=0.0, chunk_s=constants.STREAM_CHUNK_S, progress=None):
    """Write fn's output for every chunk to out_path. fn(block, start) gets the chunk with margin_s of
    audio either side (zeros past the ends) and the frame its first sample sits at; it returns a block
    of the same length."""
    frames = src.shape[0]
    m = int(margin_s * sr)
    out, tmp = working_file.create(out_path, frames, 2)
    for a, b in spans(frames, chunk_s * sr):
        y = fn(read(src, a - m, b + m), a - m)
        out[a:b] = np.asarray(y, dtype=np.float32)[m:m + (b - a)]
        if progress:
            progress(b / max(frames, 1))
    return working_file.finish(out, tmp, out_path)
