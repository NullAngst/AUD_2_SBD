"""Speed and pitch: fix a tape that ran fast or slow by resampling, so pitch and tempo move together."""
import numpy as np
import soxr

from aud_2_sbd import constants
from aud_2_sbd.core import working_file
from aud_2_sbd.core.stage_spec import Param, StageSpec

SPEC = StageSpec(
    id="speed", name="Speed and pitch", tier="repair", changes_length=True,
    help="Positive cents means the source runs fast (sounds sharp) and gets slowed down. "
         "Detect fills this in; it never applies on its own.",
    params=(
        Param("cents", "Source runs fast by", 0.0, minimum=constants.SPEED_CENTS_RANGE[0],
              maximum=constants.SPEED_CENTS_RANGE[1], step=0.1, unit="cents"),
        Param("reference_file", "Reference recording (for Detect)", "", kind="file"),
    ),
    actions=(("detect_reference", "Detect from reference"), ("detect_tuning", "Detect from tuning (rough)")),
)


def ratio(params):
    """How much longer the output is than the input."""
    return 2 ** (float(params.get("cents", 0.0)) / 1200)


def render(in_path, out_path, sr, params, ctx=None, progress=None, first=None):
    src = working_file.open_read(in_path)
    frames, ch = src.shape
    r = ratio(params)
    out_frames = int(round(frames * r))
    arr, tmp = working_file.create(out_path, out_frames, ch)
    stream = soxr.ResampleStream(sr, sr * r, ch, dtype="float32", quality="VHQ")
    pos = 0
    block = 1 << 18
    for i in range(0, frames, block):
        last = i + block >= frames
        y = stream.resample_chunk(np.ascontiguousarray(src[i:i + block], dtype=np.float32), last=last)
        n = min(len(y), out_frames - pos)
        if n > 0:
            arr[pos:pos + n] = y[:n]
        pos += max(n, 0)
        if progress:
            progress(min((i + block) / frames, 1.0))
    if pos < out_frames:
        arr[pos:] = 0.0
    return working_file.finish(arr, tmp, out_path)


def preview(block, sr, params):
    r = ratio(params)
    return soxr.resample(np.asarray(block, dtype=np.float32), sr, sr * r, quality="HQ")
