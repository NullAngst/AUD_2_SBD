"""Declip: rebuild clipped peaks with ffmpeg's adeclip filter, one chunk per core."""
import numpy as np

from aud_2_sbd.core import ffmpeg_runner
from aud_2_sbd.core.stage_spec import Param, StageSpec

SPEC = StageSpec(
    id="declip", name="Declip", tier="repair",
    help="Rebuilds flat-topped peaks. Slow, so it renders once and caches.",
    params=(
        Param("threshold", "Detection threshold", 10.0, minimum=1.0, maximum=100.0, step=1.0,
              help="Lower catches more clipping, and more false hits."),
        Param("window_ms", "Window", 55.0, minimum=10.0, maximum=100.0, step=1.0, unit="ms"),
        Param("overlap_pct", "Window overlap", 75.0, minimum=50.0, maximum=95.0, step=1.0, unit="%"),
        Param("arorder_pct", "Model order", 8.0, minimum=0.0, maximum=25.0, step=0.5, unit="%"),
        Param("hsize", "Histogram size", 1000, kind="int", minimum=100, maximum=9999, step=50),
    ),
)


def filter_string(params):
    return ("adeclip=window={w}:overlap={o}:arorder={a}:threshold={t}:hsize={h}"
            .format(w=params["window_ms"], o=params["overlap_pct"], a=params["arorder_pct"],
                    t=params["threshold"], h=int(params["hsize"])))


def process(block, sr, params, ctx):
    out = np.empty_like(block, dtype=np.float32)
    return ffmpeg_runner.filter_stream(np.asarray(block, dtype=np.float32), sr, filter_string(params), out)
