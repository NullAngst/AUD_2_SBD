"""Find the bundled ffmpeg and run it: probing files, and streaming audio through ffmpeg filters."""
import json
import os
import shutil
import subprocess
import threading
from pathlib import Path

import numpy as np

from aud_2_sbd import constants


def tool_path(name):
    """The bundled binary if the AppImage set one up, else whatever is on PATH."""
    bundle = os.environ.get(constants.BUNDLE_ENV_VAR)
    if bundle:
        candidate = Path(bundle) / "bin" / name
        if candidate.exists():
            return str(candidate)
    found = shutil.which(name)
    if not found:
        raise FileNotFoundError(f"{name} not found. The AppImage bundles it; from source, install ffmpeg.")
    return found


def probe(path):
    out = subprocess.run([tool_path(constants.FFPROBE_NAME), "-v", "error", "-show_streams", "-show_format",
                          "-of", "json", str(path)], check=True, capture_output=True, text=True).stdout
    return json.loads(out)


def audio_stream_info(path):
    info = probe(path)
    audio = [s for s in info.get("streams", []) if s.get("codec_type") == "audio"]
    if not audio:
        raise ValueError(f"{Path(path).name} has no audio stream")
    s = audio[0]
    video = any(st.get("codec_type") == "video" and not st.get("disposition", {}).get("attached_pic")
                for st in info.get("streams", []))
    duration = float(s.get("duration") or info.get("format", {}).get("duration") or 0.0)
    return {
        "sample_rate": int(s.get("sample_rate", 44100)),
        "channels": int(s.get("channels", 2)),
        "codec": s.get("codec_name", ""),
        "bits": int(s.get("bits_per_raw_sample") or s.get("bits_per_sample") or 0),
        "bit_rate": int(float(s.get("bit_rate") or info.get("format", {}).get("bit_rate") or 0) / 1000 + 0.5),
        "duration": duration,
        "has_video": video,
        "tags": {k.lower(): v for k, v in (info.get("format", {}).get("tags") or {}).items()},
    }


def run(args):
    return subprocess.run([tool_path(constants.FFMPEG_NAME), "-v", "error", "-nostdin", "-y", *args],
                          check=True, capture_output=True)


def filter_stream(src, sr, audio_filter, dst, progress=None, block=65536):
    """Push float32 frames from src through an ffmpeg audio filter into dst (same shape).

    src and dst are (frames, channels) float32 arrays, memmaps included. A writer thread feeds
    stdin while this thread reads stdout, so neither pipe fills up and stalls the other.
    """
    frames, ch = src.shape
    cmd = [tool_path(constants.FFMPEG_NAME), "-v", "error", "-nostdin",
           "-f", "f32le", "-ar", str(sr), "-ac", str(ch), "-i", "pipe:0",
           "-af", audio_filter, "-f", "f32le", "-ar", str(sr), "-ac", str(ch), "pipe:1"]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    error = []

    def feed():
        try:
            for i in range(0, frames, block):
                proc.stdin.write(np.ascontiguousarray(src[i:i + block], dtype=np.float32).tobytes())
        except BrokenPipeError:
            error.append("ffmpeg closed its input early")
        finally:
            proc.stdin.close()

    writer = threading.Thread(target=feed, daemon=True)
    writer.start()
    pos = 0
    bytes_per_frame = 4 * ch
    pending = b""
    while True:
        chunk = proc.stdout.read(block * bytes_per_frame)
        if not chunk:
            break
        pending += chunk
        usable = len(pending) // bytes_per_frame
        if usable:
            arr = np.frombuffer(pending[:usable * bytes_per_frame], dtype=np.float32).reshape(-1, ch)
            n = min(len(arr), frames - pos)
            if n > 0:
                dst[pos:pos + n] = arr[:n]
            pos += len(arr)
            pending = pending[usable * bytes_per_frame:]
            if progress:
                progress(min(pos / frames, 1.0))
    writer.join()
    stderr = proc.stderr.read().decode(errors="replace")
    if proc.wait() != 0 or error:
        raise RuntimeError(f"ffmpeg filter failed: {stderr.strip() or error}")
    if pos < frames:
        dst[pos:] = 0.0
    return dst
