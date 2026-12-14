"""How loud each Problem bands band usually runs in this recording.

Problem bands sets its thresholds relative to these numbers, so "Tame loud" acts on the
loudest moments of this recording's bass, mud, harsh or air band instead of on everything
above a fixed level. A fixed level cannot work across recordings: on a hot audience tape the
mud band sits well above any sensible fixed threshold for the whole show, and the band gets
cut by 10 dB or more all the time.

Levels are short-term RMS of the mid signal through 4th-order band filters at the stage's
edges, the way LSP's compressor hears a band (RMS sidechain on the middle channel). Silence
and fades are left out. Long recordings are sampled in chunks spread over the whole file.
"""
import numpy as np
from scipy import signal

from aud_2_sbd import constants


def band_ranges(edges):
    """(low, high) in Hz per band; high None means up to Nyquist."""
    return {"bass": (edges["edge_bass_lo"], edges["edge_bass_mud"]),
            "mud": (edges["edge_bass_mud"], edges["edge_mud_hi"]),
            "harsh": (edges["edge_harsh_lo"], edges["edge_harsh_air"]),
            "air": (edges["edge_harsh_air"], None)}


def _sample(x, sr):
    """Chunks spread evenly over the recording, joined."""
    n = x.shape[0]
    chunk = int(constants.BAND_LEVEL_CHUNK_S * sr)
    count = constants.BAND_LEVEL_CHUNKS
    if n <= chunk * count:
        return np.asarray(x, dtype=np.float32)
    starts = np.linspace(0, n - chunk, count).astype(int)
    return np.concatenate([np.asarray(x[s:s + chunk], dtype=np.float32) for s in starts])


def levels(x, sr, edges):
    """{band: {"typical_db": median, "loud_db": 90th percentile}} of short-term RMS in dBFS."""
    a = _sample(x, sr)
    mid = a.mean(axis=1) if a.ndim == 2 else a
    win = max(int(constants.BAND_LEVEL_WINDOW_S * sr), 1)
    out = {}
    for name, (lo, hi) in band_ranges(edges).items():
        if hi is None or hi >= sr / 2 * 0.95:
            sos = signal.butter(4, min(lo, sr / 2 * 0.9), "high", fs=sr, output="sos")
        else:
            sos = signal.butter(2, [lo, hi], "band", fs=sr, output="sos")   # 4th order overall
        y = signal.sosfilt(sos, mid)
        k = len(y) // win
        if k < 4:
            out[name] = {"typical_db": 0.0, "loud_db": 0.0}
            continue
        e = 10 * np.log10((y[:k * win].reshape(k, win) ** 2).mean(axis=1) + 1e-12)
        e = e[e > e.max() - constants.BAND_LEVEL_FLOOR_DB]
        out[name] = {"typical_db": round(float(np.percentile(e, 50)), 1),
                     "loud_db": round(float(np.percentile(e, 90)), 1)}
    return out


def as_stage_values(band_levels):
    """The Problem bands settings that hold these measurements."""
    out = {}
    for name, v in band_levels.items():
        out[f"{name}_typical_db"] = v["typical_db"]
        out[f"{name}_loud_db"] = v["loud_db"]
    return out
