"""Reference match: shape a recording's long-term spectrum toward a real soundboard recording.

The curve is the smoothed difference between the reference's spectrum and this recording's,
level-matched at 500 Hz to 2 kHz, scaled by the amount and capped per region. It runs live as
a linear-phase FIR. The matrix uses the same curve to match a gap-fill source to the master.
"""
import numpy as np
from scipy import signal

from aud_2_sbd import constants
from aud_2_sbd.core import analyze_spectrum
from aud_2_sbd.core.stage_spec import Param, StageSpec

SPEC = StageSpec(
    id="reference_match", name="Reference match", tier="live",
    help="Load a soundboard recording (another show from the same tour works) and Measure. "
         "Boosts are capped: past 6 kHz an audience tape is mostly hiss, so big boosts there only add hiss.",
    params=(
        Param("reference_file", "Reference recording", "", kind="file"),
        Param("amount_pct", "Amount", 80.0, minimum=0.0, maximum=100.0, step=1.0, unit="%"),
        Param("smoothing", "Smoothing", "1/3 octave", kind="choice",
              choices=("1/3 octave", "1/6 octave", "1/12 octave", "1/24 octave")),
        Param("low_hz", "Lowest frequency", 30.0, minimum=20.0, maximum=500.0, step=5.0, unit="Hz"),
        Param("high_hz", "Highest frequency", 16000.0, minimum=2000.0, maximum=20000.0, step=100.0, unit="Hz"),
        Param("max_boost_low_db", "Max boost below 250 Hz", constants.MATCH_MAX_BOOST_LOW_DB, minimum=0.0,
              maximum=18.0, step=0.5, unit="dB"),
        Param("max_boost_high_db", "Max boost above 6 kHz", constants.MATCH_MAX_BOOST_HIGH_DB, minimum=0.0,
              maximum=18.0, step=0.5, unit="dB"),
        Param("max_boost_mid_db", "Max boost 250 Hz to 6 kHz", 6.0, minimum=0.0, maximum=18.0, step=0.5, unit="dB"),
        Param("max_cut_db", "Max cut", constants.MATCH_MAX_CUT_DB, minimum=0.0, maximum=24.0, step=0.5, unit="dB"),
    ),
    actions=(("measure", "Measure curve"),),
)

FIR_TAPS = 8191


def fraction(params):
    return {"1/3 octave": 3, "1/6 octave": 6, "1/12 octave": 12, "1/24 octave": 24}.get(
        params.get("smoothing", "1/3 octave"), 3)


def curve_from_spectra(f, p_src, p_ref, params):
    diff = analyze_spectrum.to_db(p_ref) - analyze_spectrum.to_db(p_src)
    diff = analyze_spectrum.smooth_fraction_octave(f, diff, fraction(params))
    mid = (f >= 500) & (f <= 2000)
    diff -= diff[mid].mean()
    diff *= float(params.get("amount_pct", 80.0)) / 100
    cap = np.where(f < 250, float(params.get("max_boost_low_db", 10.0)),
                   np.where(f > 6000, float(params.get("max_boost_high_db", 6.0)),
                            float(params.get("max_boost_mid_db", 6.0))))
    diff = np.clip(diff, -float(params.get("max_cut_db", 8.0)), cap)
    lo, hi = float(params.get("low_hz", 30.0)), float(params.get("high_hz", 16000.0))
    # taper to 0 dB outside the range over half an octave
    taper = np.clip(np.log2(np.maximum(f, 1) / (lo / 2 ** 0.5)) / 0.5, 0, 1) * \
        np.clip(np.log2((hi * 2 ** 0.5) / np.maximum(f, 1)) / 0.5, 0, 1)
    return diff * taper


def curve(src, ref, sr_src, sr_ref, params):
    f, ps = analyze_spectrum.ltas(src, sr_src)
    fr, pr = analyze_spectrum.ltas(ref, sr_ref)
    if sr_ref != sr_src or len(fr) != len(f):
        pr = np.interp(f, fr, pr)
    return f, curve_from_spectra(f, ps, pr, params)


def fir(f, db, sr, taps=FIR_TAPS):
    g = 10 ** (np.asarray(db) / 20)
    freqs = np.concatenate(([0.0], f[1:-1], [sr / 2]))
    gains = np.concatenate(([g[1]], g[1:-1], [g[-2]]))
    return signal.firwin2(taps, freqs, gains, fs=sr).astype(np.float32)


class Processor:
    """Streaming linear-phase FIR (overlap-add). Latency is (taps - 1) / 2 samples."""

    def __init__(self, taps, channels=2):
        self.h = np.asarray(taps, dtype=np.float32)
        self.tail = np.zeros((len(self.h) - 1, channels), dtype=np.float32)

    def process(self, block):
        # full convolution is n + L - 1 long; the previous block's tail (L - 1) overlaps its start
        y = np.stack([signal.oaconvolve(block[:, c], self.h) for c in range(block.shape[1])], axis=1)
        y[:len(self.tail)] += self.tail
        n = len(block)
        self.tail = y[n:].astype(np.float32)
        return y[:n].astype(np.float32)

    def reset(self):
        self.tail[:] = 0.0

    @property
    def latency(self):
        return (len(self.h) - 1) // 2


def build(values, sr, ctx):
    taps = (ctx or {}).get("reference_fir")
    if taps is None:
        return None
    return Processor(taps)
