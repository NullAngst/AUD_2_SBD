"""Track points from files people already have: a Kdenlive (MLT) project, a cue sheet, Audacity labels.

Only times and titles are read. Paths and user names inside a project file go no further than the last
part of a clip's file name, which becomes the suggested title.
"""
import re
import xml.etree.ElementTree as ET
from pathlib import Path


def load(path):
    """[{'t' (seconds), 'title'}] in order. Raises ValueError for a file with no track points."""
    path = Path(path)
    kind = path.suffix.lower()
    if kind in (".kdenlive", ".mlt", ".xml"):
        points = _mlt(path)
    elif kind == ".cue":
        points = _cue(path)
    else:
        points = _labels(path)
    if not points:
        raise ValueError(f"{path.name} has no track points this app can read.")
    return sorted(points, key=lambda p: p["t"])


def _title(name):
    return re.sub(r"^\d+[ ._-]+", "", Path(name).stem).replace("_", " ").strip() or Path(name).stem


def _clock(text, fps):
    """MLT times: frames ("149"), "00:00:09.967" or "00:00:09:29"."""
    text = str(text).strip()
    if re.fullmatch(r"\d+", text):
        return int(text) / fps
    parts = re.split(r"[:;]", text)
    if len(parts) == 4:
        return int(parts[0]) * 3600 + int(parts[1]) * 60 + int(parts[2]) + int(parts[3]) / fps
    out = 0.0
    for p in parts:
        out = out * 60 + float(p.replace(",", "."))
    return out


def _mlt(path):
    root = ET.parse(path).getroot()
    profile = root.find("profile")
    fps = 25.0
    if profile is not None:
        fps = float(profile.get("frame_rate_num", 25)) / float(profile.get("frame_rate_den", 1) or 1)
    names = {}
    for tag in ("producer", "chain"):
        for p in root.iter(tag):
            props = {e.get("name"): (e.text or "") for e in p.findall("property")}
            names[p.get("id")] = _title(props.get("kdenlive:clipname") or props.get("resource") or "")
    best = []
    for playlist in root.iter("playlist"):
        if playlist.get("id") == "main_bin":
            continue
        at, points = 0.0, []
        for e in playlist:
            if e.tag == "blank":
                at += _clock(e.get("length", "0"), fps)
            elif e.tag == "entry":
                start, end = _clock(e.get("in", "0"), fps), _clock(e.get("out", "0"), fps)
                points.append({"t": round(at, 6), "title": names.get(e.get("producer"), "")})
                at += end - start + 1 / fps                 # "out" is the last frame that plays
        if len(points) > len(best):
            best = points
    return best


def _cue(path):
    out, title = [], ""
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if re.match(r"TRACK\s+\d+", line, re.IGNORECASE):
            title = ""
        elif line.upper().startswith("TITLE"):
            title = line[5:].strip().strip('"')
        else:
            m = re.match(r"INDEX\s+01\s+(\d+):(\d+):(\d+)", line, re.IGNORECASE)
            if m:
                out.append({"t": int(m[1]) * 60 + int(m[2]) + int(m[3]) / 75, "title": title})
    # one file per track: every index is 0, so there are no points to take
    return out if len(out) < 2 or any(p["t"] > 0 for p in out) else []


def _labels(path):
    out = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        parts = line.split("\t")
        if len(parts) < 2 or parts[0].strip() == "\\":        # a line with the frequency range of the label above
            continue
        try:
            t = float(parts[0].replace(",", "."))
            float(parts[1].replace(",", "."))
        except ValueError:
            continue
        out.append({"t": t, "title": parts[2].strip() if len(parts) > 2 else ""})
    return out
