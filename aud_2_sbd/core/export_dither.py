"""Bit depth for export: TPDF dither when going down to 16-bit, nothing for 24-bit or float."""
import numpy as np


def subtype(fmt, depth):
    if fmt == "WAV" and depth == 32:
        return "FLOAT"
    return {16: "PCM_16", 24: "PCM_24"}[int(depth)]


def apply(x, depth, rng, fmt="FLAC"):
    x = np.asarray(x, dtype=np.float32)
    if int(depth) != 16:
        return np.clip(x, -1.0, 1.0) if not (fmt == "WAV" and depth == 32) else x
    lsb = 1.0 / 32768
    noise = (rng.random(x.shape, dtype=np.float32) - rng.random(x.shape, dtype=np.float32)) * lsb
    return np.clip(x + noise, -1.0, 1.0 - lsb)
