"""Rumble filter: a steep high-pass for stage thumps, handling noise and subsonic mud."""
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


def build(values, sr, ctx):
    return sos_stream.SosStream(sos_stream.butter(ORDERS[values["slope"]], values["freq_hz"], "high", sr))
