"""Declick and dropouts: ffmpeg's adeclick for clicks, plus filling short digital mutes (DAT errors)."""
import numpy as np

from aud_2_sbd import constants
from aud_2_sbd.core import ffmpeg_runner
from aud_2_sbd.core.stage_spec import Param, StageSpec

SPEC = StageSpec(
    id="declick", name="Declick and dropouts", tier="repair",
    help="Short digital mutes get filled from the audio just before them. Long ones are only "
         "flagged on the timeline by Analyze, since filling them would invent music.",
    params=(
        Param("declick", "Remove clicks", True, kind="bool"),
        Param("threshold", "Click threshold", 2.0, minimum=1.0, maximum=100.0, step=0.5,
              help="Lower catches more clicks, and more drum hits by mistake."),
        Param("window_ms", "Window", 55.0, minimum=10.0, maximum=100.0, step=1.0, unit="ms"),
        Param("burst", "Burst fusion", 2.0, minimum=0.0, maximum=10.0, step=0.5),
        Param("fill_dropouts", "Fill short dropouts", True, kind="bool"),
        Param("fill_max_ms", "Longest dropout to fill", constants.DROPOUT_FILL_MAX_MS, minimum=1.0,
              maximum=50.0, step=1.0, unit="ms"),
    ),
)


def find_zero_runs(x, min_len, max_len):
    """Runs where every channel is exactly zero, between min_len and max_len frames, with audio on
    both sides. Returns list of (start, end)."""
    silent = np.all(x == 0.0, axis=1)
    d = np.diff(np.concatenate(([0], silent.astype(np.int8), [0])))
    starts, ends = np.where(d == 1)[0], np.where(d == -1)[0]
    runs = []
    for s, e in zip(starts, ends):
        if min_len <= e - s <= max_len and s > 0 and e < len(x):
            runs.append((int(s), int(e)))
    return runs


def fill_runs(x, runs, sr):
    """Fill each mute by mirroring the audio on both sides into it and crossfading between them.

    The left mirror starts where the audio stopped and the right mirror ends where it starts
    again, so both edges of the patch are continuous.
    """
    for s, e in runs:
        n = e - s
        if s - n < 0 or e + n > len(x):
            continue
        left = x[s - n:s][::-1]
        right = x[e:e + n][::-1]
        ramp = np.linspace(0.0, 1.0, n, dtype=np.float32)[:, None]
        x[s:e] = left * (1 - ramp) + right * ramp
    return x


def process(block, sr, params, ctx):
    x = np.array(block, dtype=np.float32, copy=True)
    if params.get("fill_dropouts", True):
        lo = max(1, int(constants.DROPOUT_MIN_MS / 1000 * sr))
        hi = int(float(params.get("fill_max_ms", constants.DROPOUT_FILL_MAX_MS)) / 1000 * sr)
        x = fill_runs(x, find_zero_runs(x, lo, hi), sr)
    if params.get("declick", True):
        f = ("adeclick=window={w}:overlap=75:arorder=2:threshold={t}:burst={b}"
             .format(w=params["window_ms"], t=params["threshold"], b=params["burst"]))
        out = np.empty_like(x)
        x = ffmpeg_runner.filter_stream(x, sr, f, out)
    return x
