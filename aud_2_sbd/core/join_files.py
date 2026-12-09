"""Join decoded files end to end into one working file, exactly as recorded: no crossfade, no trim."""
from aud_2_sbd.core import working_file


def join(parts, out_path, channels):
    """parts: list of decoded working-file arrays. Returns (joined array, start frame of each part)."""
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
    return working_file.finish(arr, tmp, out_path), starts
