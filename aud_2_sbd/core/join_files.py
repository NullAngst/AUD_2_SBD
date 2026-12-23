"""Join decoded files end to end into one working file: no crossfade, no trim, nothing moved.

Files cut from one lossy recording (MP3, AAC) often meet with a tiny step that can click, since each
was decoded on its own. When such a step stands clearly over the normal sample steps around it, a
millisecond on each side is bent to meet in the middle. Lossless files are never touched.
"""
import numpy as np

from aud_2_sbd import constants
from aud_2_sbd.core import working_file


def heal(arr, at, sr):
    """Bend the audio either side of frame `at` so it meets. Returns True when there was a step to smooth."""
    n = max(int(constants.JOIN_HEAL_MS * sr / 1000), 8)
    look = 600
    if at < look or at + look > arr.shape[0]:
        return False
    x = np.array(arr[at - look:at + look], dtype=np.float32)
    steps = np.abs(np.diff(x, axis=0))
    jump = x[look] - x[look - 1]
    # where the wave was heading: the step the last samples before the join would have made
    expected = (x[look - 1] - x[look - 2] + x[look + 1] - x[look]) / 2
    off = jump - expected
    normal = np.maximum(np.percentile(np.delete(steps, look - 1, axis=0), 99.5, axis=0), 1e-5)
    if not (np.abs(off) > constants.JOIN_HEAL_RATIO * normal).any():
        return False
    ramp = np.linspace(0, 1, n, dtype=np.float32)[:, None]
    x[look - n:look] += ramp * off / 2
    x[look:look + n] -= ramp[::-1] * off / 2
    arr[at - n:at + n] = x[look - n:look + n]
    return True


def join(parts, out_path, channels, sr=0, lossy=None):
    """parts: list of decoded working-file arrays. lossy: one bool per part; a join between two lossy parts
    is smoothed if it steps. Returns (joined array, start frame of each part, joins smoothed)."""
    total = sum(p.shape[0] for p in parts)
    arr, tmp = working_file.create(out_path, total, channels)
    starts = []
    pos = 0
    for p in parts:
        starts.append(pos)
        for i in range(0, p.shape[0], 1 << 20):
            block = p[i:i + (1 << 20)]
            arr[pos + i:pos + i + block.shape[0]] = block
        pos += p.shape[0]
    healed = 0
    if lossy and sr:
        healed = sum(heal(arr, starts[k], sr) for k in range(1, len(parts)) if lossy[k - 1] and lossy[k])
    return working_file.finish(arr, tmp, out_path), starts, healed
