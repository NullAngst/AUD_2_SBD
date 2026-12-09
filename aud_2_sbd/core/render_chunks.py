"""Split a render into overlapped chunks and run one chunk per CPU core.

Each chunk is processed with a margin of audio on both sides so filters and spectral tools
settle, then only the middle part is written. Stage functions stay pure: they get a chunk and
return a chunk of the same length.
"""
import importlib
import os
from concurrent.futures import ProcessPoolExecutor, as_completed

import numpy as np

from aud_2_sbd import constants
from aud_2_sbd.core import working_file


def chunk_plan(frames, sr, chunk_s=constants.CHUNK_SECONDS, margin_s=constants.CHUNK_MARGIN_SECONDS,
               first=None):
    """List of (start, end) frame ranges. If first is a frame position, the chunk holding it
    goes first and the rest follow outward from it, so the playhead area is ready soonest."""
    size = max(int(chunk_s * sr), 1)
    plan = [(i, min(i + size, frames)) for i in range(0, frames, size)]
    if first is not None and plan:
        idx = min(range(len(plan)), key=lambda k: abs((plan[k][0] + plan[k][1]) / 2 - first))
        order = sorted(range(len(plan)), key=lambda k: (abs(k - idx), k))
        plan = [plan[k] for k in order]
    return plan


def _work(args):
    module, func, in_path, out_path, start, end, margin, sr, params, ctx = args
    fn = getattr(importlib.import_module(module), func)
    src = working_file.open_read(in_path)
    a, b = max(0, start - margin), min(src.shape[0], end + margin)
    block = np.asarray(src[a:b], dtype=np.float32)
    out = fn(block, sr, params, ctx)
    out = np.asarray(out, dtype=np.float32)[start - a:start - a + (end - start)]
    dst = np.load(out_path, mmap_mode="r+")
    dst[start:end] = out
    dst.flush()
    return end - start


def render(module, func, in_path, out_path, sr, params, ctx=None, progress=None, first=None,
           chunk_s=constants.CHUNK_SECONDS, margin_s=constants.CHUNK_MARGIN_SECONDS, workers=None):
    """Render in_path through module.func into out_path. Returns the finished read-only array."""
    src = working_file.open_read(in_path)
    frames, channels = src.shape
    arr, tmp = working_file.create(out_path, frames, channels)
    arr.flush()
    del arr
    margin = int(margin_s * sr)
    jobs = [(module, func, str(in_path), str(tmp), s, e, margin, sr, params, ctx or {})
            for s, e in chunk_plan(frames, sr, chunk_s, margin_s, first)]
    workers = workers or max(1, os.cpu_count() or 1)
    done = 0
    if workers == 1 or len(jobs) == 1:
        for j in jobs:
            done += _work(j)
            if progress:
                progress(done / frames)
    else:
        with ProcessPoolExecutor(max_workers=min(workers, len(jobs))) as pool:
            for fut in as_completed([pool.submit(_work, j) for j in jobs]):
                done += fut.result()
                if progress:
                    progress(done / frames)
    final = np.load(tmp, mmap_mode="r+")
    return working_file.finish(final, tmp, out_path)


def render_in_memory(fn, block, sr, params, ctx=None):
    """Same contract, for short previews: run fn on a block already in memory."""
    return np.asarray(fn(np.asarray(block, dtype=np.float32), sr, params, ctx or {}), dtype=np.float32)
