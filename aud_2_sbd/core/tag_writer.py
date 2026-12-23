"""Write tags and the cover with mutagen: Vorbis comments for FLAC, an ID3 chunk for WAV."""
from pathlib import Path

from aud_2_sbd import constants

FIELDS = {
    "artist": "ARTIST", "albumartist": "ALBUMARTIST", "album": "ALBUM", "title": "TITLE", "date": "DATE",
    "tracknumber": "TRACKNUMBER", "tracktotal": "TRACKTOTAL", "discnumber": "DISCNUMBER", "disctotal": "DISCTOTAL",
    "discsubtitle": "DISCSUBTITLE", "genre": "GENRE", "label": "LABEL", "catalognumber": "CATALOGNUMBER",
    "releasedate": "RELEASEDATE", "originaldate": "ORIGINALDATE", "recordingdate": "RECORDINGDATE",
    "recordingdates": "RECORDINGDATES", "venue": "VENUE", "location": "LOCATION", "tour": "TOUR", "support": "SUPPORT",
    "occasion": "OCCASION", "source": "SOURCE", "media": "MEDIA", "releasetype": "RELEASETYPE",
    "releasestatus": "RELEASESTATUS", "lineage": "LINEAGE", "taper": "TAPER", "transfer": "TRANSFER",
    "originalartist": "ORIGINALARTIST", "workingtitle": "WORKINGTITLE",
}
ID3_SIMPLE = {"ARTIST": "TPE1", "ALBUMARTIST": "TPE2", "ALBUM": "TALB", "DATE": "TDRC", "TITLE": "TIT2", "GENRE": "TCON",
              "LABEL": "TPUB", "DISCSUBTITLE": "TSST", "ORIGINALARTIST": "TOPE"}
ID3_OWN = {"TRACKNUMBER", "TRACKTOTAL", "DISCNUMBER", "DISCTOTAL", "COMMENT"}


def tag_key(name):
    """A key Vorbis comments accept: printable ASCII without '=', upper case."""
    return "".join(c for c in str(name).upper().strip() if " " <= c <= "}" and c != "=")


def fill(text, info):
    """{lead}, {layers}, {coverage} and {date} in a tag's text, from what plays in the track."""
    for k in ("lead", "layers", "coverage", "date"):
        text = str(text).replace("{" + k + "}", str(info.get(k) or ""))
    return text.strip()


def comment(tags):
    parts = [str(tags["comment"]).strip().rstrip(".")] if tags.get("comment") else []
    parts.append(f"Processed with {constants.APP_NAME} v{constants.APP_VERSION}")
    return ". ".join(parts)


def values(tags):
    """{VORBIS KEY: text} for a tags dict; tags["extra"] holds free key and value pairs."""
    out = {FIELDS[k]: str(v) for k, v in tags.items() if k in FIELDS and v not in (None, "")}
    for k, v in (tags.get("extra") or {}).items():
        if tag_key(k) and str(v).strip():
            out[tag_key(k)] = str(v).strip()
    out["COMMENT"] = comment(tags)
    return out


def write(path, tags, cover=None):
    """cover: a JPEG file to embed as the front cover."""
    path = Path(path)
    vals = values(tags)
    if path.suffix.lower() == ".flac":
        from mutagen.flac import FLAC, Picture
        f = FLAC(path)
        for k, v in vals.items():
            f[k] = v
        if cover:
            pic = Picture()
            pic.type, pic.mime, pic.desc, pic.data = 3, "image/jpeg", "", Path(cover).read_bytes()
            pic.width, pic.height, pic.depth = _jpeg_size(pic.data)
            f.clear_pictures()
            f.add_picture(pic)
        f.save()
    elif path.suffix.lower() == ".wav":
        from mutagen import id3
        from mutagen.wave import WAVE
        f = WAVE(path)
        if f.tags is None:
            f.add_tags()
        t = f.tags
        for k, v in vals.items():
            if k in ID3_SIMPLE:
                t.add(getattr(id3, ID3_SIMPLE[k])(encoding=3, text=v))
            elif k not in ID3_OWN:
                t.add(id3.TXXX(encoding=3, desc=k, text=v))
        for frame, number, total in ((id3.TRCK, "TRACKNUMBER", "TRACKTOTAL"), (id3.TPOS, "DISCNUMBER", "DISCTOTAL")):
            if number in vals:
                t.add(frame(encoding=3, text=vals[number] + (f"/{vals[total]}" if total in vals else "")))
        t.add(id3.COMM(encoding=3, lang="eng", desc="", text=vals["COMMENT"]))
        if cover:
            t.add(id3.APIC(encoding=3, mime="image/jpeg", type=3, desc="", data=Path(cover).read_bytes()))
        f.save()


def _jpeg_size(data):
    """(width, height, bits per pixel) from a JPEG's frame header."""
    i = 2
    while i + 9 < len(data) and data[i] == 0xFF:
        marker, size = data[i + 1], int.from_bytes(data[i + 2:i + 4], "big")
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            return int.from_bytes(data[i + 7:i + 9], "big"), int.from_bytes(data[i + 5:i + 7], "big"), 8 * data[i + 9]
        i += 2 + size
    return 0, 0, 24
