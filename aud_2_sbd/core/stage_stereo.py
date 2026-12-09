"""Stereo: width, mid/side gain, and mono below a set frequency (SBDs are often near mono)."""
import numpy as np

from aud_2_sbd.core import sos_stream
from aud_2_sbd.core.stage_spec import Param, StageSpec

SPEC = StageSpec(
    id="stereo", name="Stereo", tier="live",
    params=(
        Param("width_pct", "Width", 100.0, minimum=0.0, maximum=200.0, step=1.0, unit="%"),
        Param("mid_db", "Mid level", 0.0, minimum=-12.0, maximum=6.0, step=0.1, unit="dB"),
        Param("side_db", "Side level", 0.0, minimum=-24.0, maximum=6.0, step=0.1, unit="dB"),
        Param("mono_below_hz", "Mono below", 0.0, minimum=0.0, maximum=300.0, step=5.0, unit="Hz",
              help="0 is off. Bass in mono stays solid on any system."),
    ),
)


class Processor:
    def __init__(self, v, sr):
        self.width = v["width_pct"] / 100
        self.mid = 10 ** (v["mid_db"] / 20)
        self.side = 10 ** (v["side_db"] / 20)
        self.hp = None
        if v["mono_below_hz"] > 0:
            self.hp = sos_stream.SosStream(sos_stream.butter(4, v["mono_below_hz"], "high", sr), channels=1)

    def process(self, block):
        x = np.asarray(block, dtype=np.float32)
        if x.shape[1] < 2:
            return x
        mid = (x[:, 0] + x[:, 1]) * 0.5 * self.mid
        side = (x[:, 0] - x[:, 1]) * 0.5 * self.side * self.width
        if self.hp is not None:
            side = self.hp.process(side[:, None])[:, 0]
        return np.stack([mid + side, mid - side], axis=1).astype(np.float32)

    def reset(self):
        if self.hp:
            self.hp.reset()


def build(values, sr, ctx):
    if values["width_pct"] == 100 and values["mid_db"] == 0 and values["side_db"] == 0 and values["mono_below_hz"] == 0:
        return None
    return Processor(values, sr)
