"""Write tags with mutagen: Vorbis comments for FLAC, an ID3 chunk for WAV."""
from pathlib import Path

from aud_2_sbd import constants

FIELDS = {
    "artist": "ARTIST", "album": "ALBUM", "date": "DATE", "title": "TITLE", "tracknumber": "TRACKNUMBER",
    "tracktotal": "TRACKTOTAL", "discnumber": "DISCNUMBER", "disctotal": "DISCTOTAL", "venue": "VENUE",
    "location": "LOCATION", "source": "SOURCE", "lineage": "LINEAGE", "taper": "TAPER", "transfer": "TRANSFER",
}


def comment(tags):
    text = f"Processed with {constants.APP_NAME} v{constants.APP_VERSION}"
    if tags.get("comment_extra"):
        text += f". {tags['comment_extra']}"
    return text


def write(path, tags):
    path = Path(path)
    values = {FIELDS[k]: str(v) for k, v in tags.items() if k in FIELDS and v not in (None, "")}
    values["COMMENT"] = comment(tags)
    if path.suffix.lower() == ".flac":
        from mutagen.flac import FLAC
        f = FLAC(path)
        for k, v in values.items():
            f[k] = v
        f.save()
    elif path.suffix.lower() == ".wav":
        from mutagen.id3 import COMM, TALB, TDRC, TIT2, TPE1, TPOS, TRCK, TXXX
        from mutagen.wave import WAVE
        f = WAVE(path)
        if f.tags is None:
            f.add_tags()
        t = f.tags
        simple = {"ARTIST": TPE1, "ALBUM": TALB, "DATE": TDRC, "TITLE": TIT2}
        for k, cls in simple.items():
            if k in values:
                t.add(cls(encoding=3, text=values[k]))
        if "TRACKNUMBER" in values:
            t.add(TRCK(encoding=3, text=values["TRACKNUMBER"] + (f"/{values['TRACKTOTAL']}" if "TRACKTOTAL" in values else "")))
        if "DISCNUMBER" in values:
            t.add(TPOS(encoding=3, text=values["DISCNUMBER"] + (f"/{values['DISCTOTAL']}" if "DISCTOTAL" in values else "")))
        for k in ("VENUE", "LOCATION", "SOURCE", "LINEAGE", "TAPER", "TRANSFER"):
            if k in values:
                t.add(TXXX(encoding=3, desc=k, text=values[k]))
        t.add(COMM(encoding=3, lang="eng", desc="", text=values["COMMENT"]))
        f.save()
