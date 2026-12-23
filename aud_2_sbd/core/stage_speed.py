"""Speed and pitch: fix a tape that ran fast or slow by resampling, so pitch and tempo move together.

One amount for the whole recording, plus one per file on top of it, for a recording whose sides ran
at different speeds (measured by core/pitch_offset.py).
"""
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
        Param("file_cents", "Per file, on top of that", (), kind="data"),
        Param("reference_file", "Reference recording (for Detect)", "", kind="file"),
    ),
    actions=(("detect_reference", "Detect from reference"), ("detect_tuning", "Detect from tuning (rough)")),
)


def ratio(params):
    """How much longer the output is than the input, for the whole-recording amount."""
    return 2 ** (float(params.get("cents", 0.0)) / 1200)


def file_ratios(params, n_files):
    """The same per file, with each file's own cents added."""
    own = list(params.get("file_cents") or [])
    return [2 ** ((float(params.get("cents", 0.0)) + float(own[i] if i < len(own) and own[i] else 0.0)) / 1200)
            for i in range(n_files)]


def _stretch(src, a, b, r, sr, out, pos, progress):
    """Frames a..b of src, r times as long, into out at pos. Exactly round((b - a) * r) frames."""
    want = int(round((b - a) * r))
    if abs(r - 1) < 1e-9:
        for i in range(a, b, 1 << 20):
            j = min(i + (1 << 20), b)
            out[pos + i - a:pos + j - a] = src[i:j]
        return pos + want
    stream = soxr.ResampleStream(sr, sr * r, src.shape[1], dtype="float32", quality="VHQ")
    done, block = 0, 1 << 18
    for i in range(a, b, block):
        j = min(i + block, b)
        y = stream.resample_chunk(np.ascontiguousarray(src[i:j], dtype=np.float32), last=j >= b)
        n = min(len(y), want - done)
        if n > 0:
            out[pos + done:pos + done + n] = y[:n]
        done += max(n, 0)
        if progress:
            progress(j)
    if done < want:
        out[pos + done:pos + want] = 0.0
    return pos + want


def render(in_path, out_path, sr, params, ctx=None, progress=None, first=None):
    src = working_file.open_read(in_path)
    frames, ch = src.shape
    lengths = (ctx or {}).get("file_frames") or [frames]
    if sum(lengths) != frames or not any(params.get("file_cents") or []):
        lengths = [frames]
    ratios = file_ratios(params, len(lengths)) if len(lengths) > 1 else [ratio(params)]
    arr, tmp = working_file.create(out_path, sum(int(round(n * r)) for n, r in zip(lengths, ratios)), ch)
    pos, a = 0, 0
    for n, r in zip(lengths, ratios):
        pos = _stretch(src, a, a + n, r, sr, arr, pos, (lambda i: progress(min(i / frames, 1.0))) if progress else None)
        a += n
    return working_file.finish(arr, tmp, out_path)


def preview(block, sr, params):
    r = ratio(params)
    return soxr.resample(np.asarray(block, dtype=np.float32), sr, sr * r, quality="HQ")
