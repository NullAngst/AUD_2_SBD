"""The default soundboard target curve the analysis compares against. Editable by the user.

This is a starting point, not a measured standard: a gently falling tilt with controlled
lows, roughly where a dry, close, vocal-forward desk mix sits once level-matched at
500 Hz to 2 kHz. A real SBD loaded for Reference match replaces it.
"""
import numpy as np

DEFAULT_POINTS = (
    (30.0, -2.0), (60.0, 2.0), (100.0, 2.0), (200.0, 1.0), (500.0, 0.0), (1000.0, 0.0),
    (2000.0, -1.0), (4000.0, -4.0), (8000.0, -9.0), (12000.0, -14.0), (16000.0, -20.0),
)


def curve_at(freqs, points=DEFAULT_POINTS):
    pts = sorted(points)
    xs = np.log10([p[0] for p in pts])
    ys = np.array([p[1] for p in pts])
    lf = np.log10(np.maximum(np.asarray(freqs, dtype=float), 1.0))
    return np.interp(lf, xs, ys)


def from_reference(bands, levels):
    """Turn a measured reference spectrum into curve points (already level-matched)."""
    return tuple((float(b), float(v)) for b, v in zip(bands, levels))
