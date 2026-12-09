"""Enhance: bass harmonics for thin bass, a harmonic exciter for dull highs.

Both add harmonics instead of boosting: bass harmonics make low notes audible on small
speakers without adding mud, and the exciter rebuilds top end that the tape or the distance
lost without raising the hiss a plain shelf boost would.
"""
import numpy as np

from aud_2_sbd.core import sos_stream
from aud_2_sbd.core.stage_spec import Param, StageSpec

SPEC = StageSpec(
    id="enhance", name="Enhance", tier="live",
    params=(
        Param("bass_amount_pct", "Bass harmonics", 0.0, minimum=0.0, maximum=100.0, step=1.0, unit="%", group="Bass"),
        Param("bass_hz", "Bass up to", 120.0, minimum=60.0, maximum=250.0, step=5.0, unit="Hz", group="Bass"),
        Param("bass_drive", "Bass drive", 4.0, minimum=1.0, maximum=20.0, step=0.5, group="Bass"),
        Param("exciter_amount_pct", "Exciter", 0.0, minimum=0.0, maximum=100.0, step=1.0, unit="%", group="Highs"),
        Param("exciter_hz", "Exciter from", 4000.0, minimum=1500.0, maximum=10000.0, step=100.0, unit="Hz", group="Highs"),
        Param("exciter_drive", "Exciter drive", 3.0, minimum=1.0, maximum=20.0, step=0.5, group="Highs"),
    ),
)


class Processor:
    def __init__(self, v, sr):
        self.v = v
        self.bass_lp = sos_stream.SosStream(sos_stream.butter(4, v["bass_hz"], "low", sr))
        self.bass_bp = sos_stream.SosStream(sos_stream.butter(2, [v["bass_hz"], v["bass_hz"] * 4], "band", sr))
        self.ex_hp1 = sos_stream.SosStream(sos_stream.butter(2, v["exciter_hz"], "high", sr))
        self.ex_hp2 = sos_stream.SosStream(sos_stream.butter(2, v["exciter_hz"], "high", sr))

    def process(self, block):
        x = np.asarray(block, dtype=np.float32)
        out = x.copy()
        ba = self.v["bass_amount_pct"] / 100
        if ba > 0:
            low = self.bass_lp.process(x)
            d = self.v["bass_drive"]
            harm = np.tanh(d * np.abs(low)) / np.tanh(d)          # rectified: even and odd harmonics
            out += self.bass_bp.process(harm.astype(np.float32)) * ba * 0.5
        ea = self.v["exciter_amount_pct"] / 100
        if ea > 0:
            hi = self.ex_hp1.process(x)
            d = self.v["exciter_drive"]
            sat = (np.tanh(d * hi) / np.tanh(d)).astype(np.float32)
            out += self.ex_hp2.process(sat) * ea * 0.5
        return out

    def reset(self):
        for f in (self.bass_lp, self.bass_bp, self.ex_hp1, self.ex_hp2):
            f.reset()


def build(values, sr, ctx):
    if values["bass_amount_pct"] <= 0 and values["exciter_amount_pct"] <= 0:
        return None
    return Processor(values, sr)
