"""Declip, one chunk per core. Two ways: redraw flat tops with a spline (core/clip_repair.py), quick and
only where the wave is really flat, or ffmpeg's adeclip, slower, which also finds soft clipping."""
import numpy as np

from aud_2_sbd.core import clip_repair, ffmpeg_runner, render_chunks, working_file
from aud_2_sbd.core.stage_spec import Param, StageSpec

SPEC = StageSpec(
    id="declip", name="Declip", tier="repair",
    help="Redraws flat-topped peaks. They are estimates of what was there. Model finds softer clipping too, "
         "and is slow.",
    params=(
        Param("method", "Method", "Flat tops", kind="choice", choices=("Flat tops", "Model")),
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
    if params.get("method") == "Flat tops":
        return clip_repair.process(block, (ctx or {}).get("ceiling") or clip_repair.peak(block))
    out = np.empty_like(block, dtype=np.float32)
    return ffmpeg_runner.filter_stream(np.asarray(block, dtype=np.float32), sr, filter_string(params), out)


def render(in_path, out_path, sr, params, ctx=None, progress=None, first=None):
    ctx = dict(ctx or {})
    if params.get("method") == "Flat tops":
        ctx["ceiling"] = clip_repair.peak(working_file.open_read(in_path))
    return render_chunks.render(__name__, "process", in_path, out_path, sr, params, ctx, progress, first)
