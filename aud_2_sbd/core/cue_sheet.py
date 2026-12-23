"""Cue sheets: one per disc naming a file per track, or one for a single-file image of the disc."""
from aud_2_sbd import constants


def msf(frames, sr=constants.CD_RATE):
    """MM:SS:FF for a sample position, 75 frames to the second."""
    f = int(round(frames * 75 / sr))
    return f"{f // 4500:02d}:{f // 75 % 60:02d}:{f % 75:02d}"


def _q(text):
    return '"' + str(text).replace('"', "'") + '"'


def _head(tags):
    out = []
    if tags.get("genre"):
        out.append(f"REM GENRE {_q(tags['genre'])}")
    if tags.get("date"):
        out.append(f"REM DATE {tags['date']}")
    if tags.get("discnumber"):
        out += [f"REM DISCNUMBER {tags['discnumber']}", f"REM TOTALDISCS {tags.get('disctotal', 1)}"]
    return out + [f"PERFORMER {_q(tags.get('artist') or 'Unknown Artist')}", f"TITLE {_q(tags.get('album') or 'Untitled')}"]


def _track(n, title, performer):
    return [f"  TRACK {n:02d} AUDIO", f"    TITLE {_q(title)}", f"    PERFORMER {_q(performer)}"]


def per_track(tags, tracks):
    """tracks: [(file name, title)]."""
    out = _head(tags)
    for n, (name, title) in enumerate(tracks, start=1):
        out += [f"FILE {_q(name)} WAVE"] + _track(n, title, tags.get("artist") or "Unknown Artist") + ["    INDEX 01 00:00:00"]
    return "\n".join(out) + "\n"


def image(tags, file_name, tracks, sr=constants.CD_RATE):
    """tracks: [(title, start in frames)] of one file holding the whole disc."""
    out = _head(tags) + [f"FILE {_q(file_name)} WAVE"]
    for n, (title, start) in enumerate(tracks, start=1):
        out += _track(n, title, tags.get("artist") or "Unknown Artist") + [f"    INDEX 01 {msf(start, sr)}"]
    return "\n".join(out) + "\n"
