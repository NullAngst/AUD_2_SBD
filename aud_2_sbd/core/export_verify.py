"""After writing: hash each file and read it back in full against what was meant to be written.

A file passes when it decodes from start to end, has the expected number of frames, and every
sample is within dither of the finished master it was cut from (two steps of the output's bit depth;
16-bit output carries TPDF dither of up to one step either way).
"""
import hashlib
import os
from pathlib import Path

import numpy as np
import soundfile as sf


def sha256(path, block=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(block), b""):
            h.update(chunk)
    return h.hexdigest()


def tolerance(depth, fmt):
    if fmt == "WAV" and int(depth) == 32:
        return 1e-6
    return 2.0 / (2 ** (int(depth) - 1)) + 1e-6


def read_back(path, rendered, start, end, depth, fmt, block=1 << 18):
    """{'ok', 'frames', 'max_diff', 'problem'} for the file at path against rendered[start:end]."""
    expected = end - start
    try:
        with sf.SoundFile(path) as f:
            frames = f.frames
            if frames != expected:
                return {"ok": False, "frames": frames, "max_diff": None,
                        "problem": f"{frames} frames, expected {expected}"}
            worst = 0.0
            pos = 0
            while True:
                x = f.read(block, dtype="float32", always_2d=True)
                if not len(x):
                    break
                ref = np.clip(np.asarray(rendered[start + pos:start + pos + len(x)], dtype=np.float32), -1, 1)
                worst = max(worst, float(np.max(np.abs(x - ref))))
                pos += len(x)
            if pos != frames:
                return {"ok": False, "frames": frames, "max_diff": None,
                        "problem": f"decoded {pos} of {frames} frames"}
    except (RuntimeError, sf.LibsndfileError) as e:
        return {"ok": False, "frames": 0, "max_diff": None, "problem": str(e)}
    if worst > tolerance(depth, fmt):
        return {"ok": False, "frames": frames, "max_diff": worst,
                "problem": f"samples differ from the render by up to {worst:.2e}"}
    return {"ok": True, "frames": frames, "max_diff": worst, "problem": ""}


def write_checksums(path, files, base=None):
    """sha256sum format, paths relative to the checksum file's folder. files: [(path, sha256)]."""
    base = Path(base or Path(path).parent)
    lines = [f"{h}  {Path(os.path.relpath(p, base)).as_posix()}" for p, h in files]
    Path(path).write_text("\n".join(lines) + "\n")
    return path
