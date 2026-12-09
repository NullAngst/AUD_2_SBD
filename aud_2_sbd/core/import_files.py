"""Single and multi-file import: natural sort order, copying originals, choosing the working format."""
import re
from pathlib import Path

from aud_2_sbd import constants
from aud_2_sbd.core import ffmpeg_runner, original_copy


def natural_key(path):
    """d1t2 sorts before d1t10."""
    parts = re.split(r"(\d+)", Path(path).name.lower())
    return [int(p) if p.isdigit() else p for p in parts]


def natural_sort(paths):
    return sorted(paths, key=natural_key)


def working_format(paths):
    """Highest sample rate in the set, stereo if any file is stereo."""
    rates, chans = [], []
    for p in paths:
        info = ffmpeg_runner.audio_stream_info(p)
        rates.append(info["sample_rate"])
        chans.append(info["channels"])
    rate = min(max(rates), constants.MAX_SAMPLE_RATE)
    channels = 2 if max(chans) >= 2 else 1
    return rate, channels


def copy_all(paths, dest_dir, progress=None):
    records = []
    for i, p in enumerate(paths):
        records.append(original_copy.copy_original(p, dest_dir))
        if progress:
            progress((i + 1) / len(paths))
    return records


def disc_track_from_name(name):
    """Read disc and track numbers from names like show_d2t05.flac. Returns (disc, track) or (None, None)."""
    m = re.search(r"d(\d+)[ _.-]?t(\d+)", Path(name).stem.lower())
    if m:
        return int(m.group(1)), int(m.group(2))
    return None, None


def title_from_record(record):
    tags = record.get("tags") or {}
    if tags.get("title"):
        return tags["title"]
    stem = Path(record["original"]).stem
    stem = re.sub(r"^\d+[ ._-]+", "", stem)
    return stem.replace("_", " ").strip() or stem
