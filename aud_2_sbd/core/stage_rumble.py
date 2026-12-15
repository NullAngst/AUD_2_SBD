"""Rumble filter: a steep high-pass for stage thumps, handling noise and subsonic mud.

It is the high half of a Linkwitz-Riley split. The low half is run too, only so delta listen
can play exactly what is removed: high plus low sums back to the input with nothing but a
phase turn, so "input minus output" would also hold music above the cutoff (a plain
high-pass shifts the phase of the bass well above where it cuts).
"""
import numpy as np

from aud_2_sbd.core import sos_stream
from aud_2_sbd.core.stage_spec import Param, StageSpec

SPEC = StageSpec(
    id="rumble", name="Rumble filter", tier="live", enabled_by_default=True,
    params=(
        Param("freq_hz", "Cutoff", 30.0, minimum=10.0, maximum=120.0, step=1.0, unit="Hz"),
        Param("slope", "Slope", "24 dB/oct", kind="choice", choices=("12 dB/oct", "24 dB/oct", "36 dB/oct", "48 dB/oct")),
    ),
)

ORDERS = {"12 dB/oct": 2, "24 dB/oct": 4, "36 dB/oct": 6, "48 dB/oct": 8}


class Processor:
    def __init__(self, values, sr):
        half = ORDERS[values["slope"]] // 2
        hp = sos_stream.butter(half, values["freq_hz"], "high", sr)
        lp = sos_stream.butter(half, values["freq_hz"], "low", sr)
        self.hp = sos_stream.SosStream(np.vstack([hp, hp]))
        self.lp = sos_stream.SosStream(np.vstack([lp, lp]))
        self.sign = -1.0 if half % 2 else 1.0      # odd halves sum to flat only with one side flipped
        self.dry_reference = None

    def process(self, block):
        y = self.hp.process(block) * np.float32(self.sign)
        self.dry_reference = y + self.lp.process(block)   # the input, phase-turned like the output
        return y

    def reset(self):
        self.hp.reset()
        self.lp.reset()


def build(values, sr, ctx):
    return Processor(values, sr)
