"""Hum: notch out mains hum at 50 or 60 Hz and its harmonics."""
import numpy as np
from scipy import signal

from aud_2_sbd.core.stage_spec import Param, StageSpec

SPEC = StageSpec(
    id="hum", name="Hum", tier="repair",
    params=(
        Param("mains_hz", "Mains frequency", "60", kind="choice", choices=("50", "60")),
        Param("harmonics", "Harmonics to notch", 4, kind="int", minimum=1, maximum=8, step=1),
        Param("q", "Notch narrowness (Q)", 30.0, minimum=5.0, maximum=100.0, step=1.0,
              help="Higher is narrower and takes less music with it."),
    ),
)


def notch_sos(sr, mains, harmonics, q):
    sections = []
    for k in range(1, int(harmonics) + 1):
        f = mains * k
        if f >= sr / 2 - 10:
            break
        b, a = signal.iirnotch(f, q, fs=sr)
        sections.append(signal.tf2sos(b, a))
    return np.vstack(sections) if sections else None


def process(block, sr, params, ctx):
    sos = notch_sos(sr, float(params.get("mains_hz", "60")), params.get("harmonics", 4), float(params.get("q", 30)))
    if sos is None:
        return np.asarray(block, dtype=np.float32)
    return signal.sosfiltfilt(sos, np.asarray(block, dtype=np.float64), axis=0).astype(np.float32)
