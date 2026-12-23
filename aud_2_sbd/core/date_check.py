"""Does the date typed in the project agree with the dates in folder names, file names and tags?

Only warns. Folder names are wrong often enough that nothing here changes a date by itself. A date
that can be read two ways (05-06-2001) is reported as both, and only counts as a mismatch when neither
reading agrees.
"""
import datetime
import re

SEP = r"[-._/ ]"
PATTERNS = (
    (re.compile(rf"(?<!\d)(\d{{4}}){SEP}(\d{{1,2}}){SEP}(\d{{1,2}})(?!\d)"), "ymd"),
    (re.compile(rf"(?<!\d)(\d{{1,2}}){SEP}(\d{{1,2}}){SEP}(\d{{4}})(?!\d)"), "two"),
    (re.compile(r"(?<!\d)((?:19|20)\d{2})([01]\d)([0-3]\d)(?!\d)"), "ymd"),
)


def _date(y, m, d):
    try:
        return datetime.date(int(y), int(m), int(d)).isoformat() if 1900 <= int(y) <= 2100 else None
    except ValueError:
        return None


def readings(text):
    """[set of ISO dates] for every date in a text; a set with two dates can be read two ways."""
    out, text = [], str(text)
    for pattern, order in PATTERNS:
        for m in pattern.finditer(text):
            a, b, c = m.groups()
            found = {_date(a, b, c)} if order == "ymd" else {_date(c, b, a), _date(c, a, b)}
            found.discard(None)
            if found and found not in out:
                out.append(found)
        text = pattern.sub(" ", text)
    return out


def ambiguous(text):
    return [sorted(r) for r in readings(text) if len(r) > 1]


def mismatches(own, places):
    """[(where, [dates])] for places whose date cannot be own. own: the date typed in the project.
    places: [(where it was found, text)]."""
    mine = readings(own)
    if not mine:
        return []
    out = []
    for where, text in places:
        for found in readings(text):
            if not any(found & m for m in mine):
                out.append((where, sorted(found)))
    return out


def places(src):
    """Where a recording's date may be written: its folder, its files, their tags."""
    out, seen = [], set()
    for f in src.get("files") or []:
        tags = f.get("tags") or {}
        for where, text in (("folder name", f.get("folder")), ("file name", f.get("original")),
                            ("file tags", tags.get("date") or tags.get("recordingdate")), ("album tag", tags.get("album"))):
            if text and (where, text) not in seen:
                seen.add((where, text))
                out.append((f"{where} \"{text}\"", text))
    return out


def warnings(project):
    """Plain lines for the Add audio page."""
    out = []
    dates = {}
    show = (project.get("tags") or {}).get("date") or ""
    for s in project["sources"]:
        own = s.get("show_date") or ("" if s.get("other_show") else show) or project.get("name", "")
        for where, found in mismatches(own, places(s))[:3]:
            out.append(f"Recording {s['id']}: the date here is {own}, but its {where} says {' or '.join(found)}.")
        for r in readings(own)[:1]:
            dates[s["id"]] = (s, r)
    same = [v for v in dates.values() if not v[0].get("other_show")]
    for s, r in same[1:]:
        if not r & same[0][1]:
            out.append(f"Recording {s['id']} is dated {' or '.join(sorted(r))} and Recording {same[0][0]['id']} "
                       f"{' or '.join(sorted(same[0][1]))}, but both are marked as the same show.")
    return out
