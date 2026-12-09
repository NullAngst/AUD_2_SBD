"""Memory-mapped float32 audio files on disk, so a 3 hour show never has to sit in RAM."""
from pathlib import Path

import numpy as np


def create(path, frames, channels):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".partial.npy")
    arr = np.lib.format.open_memmap(tmp, mode="w+", dtype=np.float32, shape=(int(frames), int(channels)))
    return arr, tmp


def finish(arr, tmp_path, final_path):
    """Flush and rename into place, so a half-written render is never mistaken for a finished one."""
    arr.flush()
    del arr
    Path(tmp_path).replace(final_path)
    return open_read(final_path)


def open_read(path):
    return np.load(path, mmap_mode="r")


def frames(path):
    return open_read(path).shape[0]


def iter_blocks(arr, block):
    for i in range(0, arr.shape[0], block):
        yield i, np.asarray(arr[i:i + block], dtype=np.float32)
