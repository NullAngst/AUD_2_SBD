"""Keep the user's originals: plain byte-for-byte copies, or a lossless audio-only copy for video."""
import hashlib
import shutil
from pathlib import Path

from aud_2_sbd.core import ffmpeg_runner


def sha256(path, block=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(block)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def copy_original(src, dest_dir):
    """Copy one source file into the project. Returns the record stored in project.json.

    Audio files are copied as they are, under their own name. Video files are not copied: the
    audio stream is stream-copied (no re-encode) into a .mka and the video's path is recorded.
    """
    from aud_2_sbd.core.import_files import VobSet
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    if isinstance(src, VobSet):
        # one .mka for the whole title, stream-copied across the joins
        dest = dest_dir / (src.stem + ".mka")
        ffmpeg_runner.run(["-i", str(src), "-map", "0:a:0", "-vn", "-c:a", "copy", str(dest)])
        info = ffmpeg_runner.audio_stream_info(dest)
        record = {"original": dest.name, "video_path": [str(p.resolve()) for p in src.parts], "kind": "video"}
        record.update({"sha256": sha256(dest), "sample_rate": info["sample_rate"], "channels": info["channels"],
                       "duration": info["duration"], "tags": info["tags"], "codec": info["codec"],
                       "bit_rate": info["bit_rate"], "folder": Path(src.parts[0]).resolve().parent.name})
        return record
    src = Path(src)
    info = ffmpeg_runner.audio_stream_info(src)
    if info["has_video"]:
        dest = dest_dir / (src.stem + ".mka")
        ffmpeg_runner.run(["-i", str(src), "-map", "0:a:0", "-vn", "-c:a", "copy", str(dest)])
        record = {"original": dest.name, "video_path": str(src.resolve()), "kind": "video"}
    else:
        dest = dest_dir / src.name
        if dest.resolve() != src.resolve():
            shutil.copy2(src, dest)
        record = {"original": dest.name, "kind": "audio"}
    record["sha256"] = sha256(dest)
    record["sample_rate"] = info["sample_rate"]
    record["channels"] = info["channels"]
    record["duration"] = info["duration"]
    record["codec"], record["bit_rate"] = info["codec"], info["bit_rate"]
    record["folder"] = src.resolve().parent.name
    record["tags"] = info["tags"]
    return record


def verify(record, folder):
    """True when the stored copy still matches the hash taken at import."""
    path = Path(folder) / record["original"]
    return path.exists() and sha256(path) == record.get("sha256")
