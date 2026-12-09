"""Decode any file ffmpeg reads into a float32 working file at a chosen rate and channel count."""
import subprocess

import numpy as np

from aud_2_sbd import constants
from aud_2_sbd.core import ffmpeg_runner, working_file


def decode_args(path, sample_rate, channels, from_video):
    args = ["-i", str(path), "-map", "0:a:0", "-vn"]
    # Video audio: fill timestamp gaps (variable frame rate phone video) so audio stays on the video clock
    resample = "aresample=async=1:first_pts=0," if from_video else ""
    args += ["-af", f"{resample}aresample={sample_rate}:resampler=soxr:precision=28",
             "-ac", str(channels), "-f", "f32le", "pipe:1"]
    return args


def decode_to_array(path, sample_rate, channels, from_video=False):
    """Whole file into RAM, for short files and tests."""
    out = subprocess.run([ffmpeg_runner.tool_path(constants.FFMPEG_NAME), "-v", "error", "-nostdin",
                          *decode_args(path, sample_rate, channels, from_video)],
                         check=True, capture_output=True).stdout
    return np.frombuffer(out, dtype=np.float32).reshape(-1, channels).copy()


def decode_to_working(path, out_path, sample_rate, channels, from_video=False, progress=None,
                      expected_seconds=0.0, block=1 << 16):
    """Stream-decode into a memmapped working file without holding the whole file in RAM."""
    cmd = [ffmpeg_runner.tool_path(constants.FFMPEG_NAME), "-v", "error", "-nostdin",
           *decode_args(path, sample_rate, channels, from_video)]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    # Size is unknown until the end, so write to a growing raw file first, then wrap it
    raw_path = out_path.with_suffix(".raw")
    total = 0
    bpf = 4 * channels
    expected = max(expected_seconds * sample_rate, 1)
    with open(raw_path, "wb") as raw:
        while True:
            chunk = proc.stdout.read(block * bpf)
            if not chunk:
                break
            raw.write(chunk)
            total += len(chunk)
            if progress:
                progress(min(total / bpf / expected, 0.99))
    err = proc.stderr.read().decode(errors="replace")
    if proc.wait() != 0:
        raw_path.unlink(missing_ok=True)
        raise RuntimeError(f"Decoding {path} failed: {err.strip()}")
    frames = total // bpf
    src = np.memmap(raw_path, dtype=np.float32, mode="r", shape=(frames, channels))
    arr, tmp = working_file.create(out_path, frames, channels)
    for i in range(0, frames, 1 << 20):
        arr[i:i + (1 << 20)] = src[i:i + (1 << 20)]
    del src
    raw_path.unlink(missing_ok=True)
    result = working_file.finish(arr, tmp, out_path)
    if progress:
        progress(1.0)
    return result
