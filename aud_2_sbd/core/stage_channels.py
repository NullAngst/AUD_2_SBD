"""Channel tools: swap, one side only, mono sum, balance, polarity, DC removal."""
import numpy as np
from scipy import signal

from aud_2_sbd.core.stage_spec import Param, StageSpec

SPEC = StageSpec(
    id="channels", name="Channel tools", tier="repair", enabled_by_default=True,
    help="Fix the channel layout first: a dead or weak side, swapped sides, a polarity flip, DC offset.",
    params=(
        Param("mode", "Channels", "Stereo", kind="choice",
              choices=("Stereo", "Swap L/R", "Left only", "Right only", "Mono sum")),
        Param("balance_db", "Balance (+ louder right)", 0.0, minimum=-12.0, maximum=12.0, step=0.1, unit="dB"),
        Param("invert_left", "Invert left polarity", False, kind="bool"),
        Param("invert_right", "Invert right polarity", False, kind="bool"),
        Param("dc_remove", "Remove DC offset", True, kind="bool"),
    ),
)


def process(block, sr, params, ctx):
    x = np.array(block, dtype=np.float32, copy=True)
    if x.shape[1] == 1:
        x = np.repeat(x, 2, axis=1)
    mode = params.get("mode", "Stereo")
    if mode == "Swap L/R":
        x = x[:, ::-1].copy()
    elif mode == "Left only":
        x[:, 1] = x[:, 0]
    elif mode == "Right only":
        x[:, 0] = x[:, 1]
    elif mode == "Mono sum":
        m = x.mean(axis=1)
        x[:, 0] = m
        x[:, 1] = m
    b = float(params.get("balance_db", 0.0))
    if b:
        x[:, 0] *= 10 ** (-b / 40)
        x[:, 1] *= 10 ** (b / 40)
    if params.get("invert_left"):
        x[:, 0] *= -1
    if params.get("invert_right"):
        x[:, 1] *= -1
    if params.get("dc_remove", True):
        sos = signal.butter(2, 5.0, btype="high", fs=sr, output="sos")
        x = signal.sosfiltfilt(sos, x, axis=0).astype(np.float32)
    return x
