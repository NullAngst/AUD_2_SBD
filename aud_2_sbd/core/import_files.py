"""Single and multi-file import: natural sort order, copying originals, choosing the working format."""
import re
from pathlib import Path

from aud_2_sbd import constants
from aud_2_sbd.core import ffmpeg_runner, original_copy


VOB_PART = re.compile(r"^(vts_\d\d)_([1-9])\.vob$", re.IGNORECASE)


class VobSet:
    """The parts of one DVD title (VTS_01_1.VOB, VTS_01_2.VOB, ...) read as one stream.

    A DVD splits a title into 1 GB files at arbitrary bytes, mid audio frame. Reading each part
    on its own drops the split frame at every join, about 32 ms of AC3 each, and the audio then
    drifts against the picture by that much per part. ffmpeg's concat protocol reads the parts
    as the one stream they are."""

    def __init__(self, parts):
        self.parts = [Path(p) for p in parts]
        stem = VOB_PART.match(self.parts[0].name).group(1).upper()
        self.name = f"{stem} ({len(self.parts)} parts)"
        self.stem = stem

    def __str__(self):
        return "concat:" + "|".join(str(p.resolve()) for p in self.parts)

    def __fspath__(self):
        return str(self)


def group_vob_sets(paths):
    """Paths with each DVD title's VOB parts (two or more, menus excluded) folded into a VobSet."""
    out, groups = [], {}
    for p in paths:
        m = VOB_PART.match(Path(p).name)
        if m:
            key = (str(Path(p).parent), m.group(1).lower())
            if key not in groups:
                groups[key] = []
                out.append(key)
            groups[key].append(Path(p))
        else:
            out.append(Path(p))
    result = []
    for item in out:
        if isinstance(item, tuple):
            parts = sorted(groups[item], key=lambda q: int(VOB_PART.match(q.name).group(2)))
            result.extend([VobSet(parts)] if len(parts) > 1 else parts)
        else:
            result.append(item)
    return result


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
        info = ffmpeg_runner.audio_stream_info(p.parts[0] if isinstance(p, VobSet) else p)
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
    stem = re.sub(r"^(d\d+[ _.-]?t\d+|\d+)[ ._-]+", "", stem, flags=re.IGNORECASE)
    return stem.replace("_", " ").strip() or stem
