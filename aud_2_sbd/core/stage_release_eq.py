"""Release EQ: one gentle curve over the whole show, off by default.

The show's long-term spectrum is measured once (two seconds out of every twenty) and kept, and the
curve nudges it halfway toward a target tilt. It is held at 0 dB at 1 kHz and capped, and the EQ tab
draws it before it is switched on. When every recording is already a finished release it stays out of
the way: the same EQ would go on twice.
"""
import numpy as np

from aud_2_sbd import constants
from aud_2_sbd.core import long_term_spectrum as lts, stage_reference_match
from aud_2_sbd.core.stage_spec import Param, StageSpec

SPEC = StageSpec(
    id="release_eq", name="Release EQ", tier="live",
    help="Measures the whole show and moves it part of the way toward a target tilt. The EQ tab draws the curve.",
    params=(
        Param("target", "Target", "Live rock", kind="choice", choices=tuple(constants.RELEASE_EQ_TARGETS)),
        Param("strength_pct", "Strength", 50.0, minimum=0.0, maximum=100.0, step=5.0, unit="%"),
        Param("max_cut_db", "Deepest cut", 2.5, minimum=0.0, maximum=6.0, step=0.5, unit="dB"),
        Param("max_boost_db", "Highest boost", 3.0, minimum=0.0, maximum=6.0, step=0.5, unit="dB"),
        Param("spectrum", "Measured spectrum", (), kind="data"),
    ),
    actions=(("measure", "Measure"),),
)


def measure(x, sr, progress=None):
    """The show's spectrum, as a list for the project file."""
    db = lts.measure(x, sr, every_s=constants.RELEASE_EQ_EVERY_S, window_s=constants.RELEASE_EQ_WINDOW_S)
    if progress:
        progress(1.0)
    return [round(float(v), 2) for v in db]


def target_db(name):
    """The target on long_term_spectrum.GRID_HZ, 0 dB at 1 kHz: how music at that tilt reads per band
    of equal width in Hz."""
    below, above, corner = constants.RELEASE_EQ_TARGETS[name]
    octaves = np.log2(np.maximum(lts.GRID_HZ, corner) / constants.RELEASE_EQ_PIVOT_HZ)
    return np.where(octaves < 0, -octaves * below, -octaves * above)


def wanted(values):
    """The full move to the target before strength and caps, or None without a measurement."""
    spectrum = values.get("spectrum")
    if not spectrum or len(spectrum) != len(lts.GRID_HZ):
        return None
    diff = target_db(values["target"]) - np.asarray(spectrum, dtype=float)
    return diff - lts.at(diff, constants.RELEASE_EQ_PIVOT_HZ)


def curve(values):
    diff = wanted(values)
    if diff is None:
        return None
    return lts.limited(diff, float(values["strength_pct"]) / 100, float(values["max_boost_db"]), 25.0, 17000.0,
                       cut_db=float(values["max_cut_db"]))


def held_by_cap(values):
    """[(low Hz, high Hz, dB)] of the stretches where a cap held the curve back."""
    diff = wanted(values)
    if diff is None:
        return []
    ask = diff * float(values["strength_pct"]) / 100
    out = []
    for hit, cap in ((ask > float(values["max_boost_db"]) + 0.05, float(values["max_boost_db"])),
                     (ask < -float(values["max_cut_db"]) - 0.05, -float(values["max_cut_db"]))):
        hit = hit & (lts.GRID_HZ >= 40) & (lts.GRID_HZ <= 16000)
        d = np.diff(np.concatenate(([0], hit.astype(int), [0])))
        out += [(float(lts.GRID_HZ[a]), float(lts.GRID_HZ[b - 1]), cap)
                for a, b in zip(np.where(d == 1)[0], np.where(d == -1)[0]) if b - a > 2]
    return sorted(out)


def describe(values):
    """'63 Hz -1.6, 250 Hz -2.5, ...' for the report, with the caps that were hit."""
    db = curve(values)
    if db is None:
        return "not measured"
    text = ", ".join(f"{_hz(f)} {lts.at(db, f) + 0.0:+.1f}" for f in (63, 125, 250, 500, 2000, 4000, 8000, 12500))
    caps = "; ".join(f"held at {c:+.1f} dB from {_hz(a)} to {_hz(b)}" for a, b, c in held_by_cap(values))
    return text + (f" ({caps})" if caps else "")


def _hz(f):
    return f"{f / 1000:.3g} kHz" if f >= 1000 else f"{f:.3g} Hz"


def build(values, sr, ctx):
    db = curve(values)
    if db is None or np.abs(db).max() < 0.05:
        return None
    return stage_reference_match.Processor(lts.fir(db, sr))
