"""Which songs a set of different shows holds: the same song found in every recording, who leads it, who
goes under it, and in what order they run.

Each recording has a song list: its files when they are one song each, or the places
core/song_locator.py found in a long file. Songs are paired by title, with the project's own list of
renames for working titles, and by hand where that fails. Settings per song live in
project["set"]["songs"], keyed by the plain form of the title.
"""
import re
import unicodedata

from aud_2_sbd import constants
from aud_2_sbd.core import import_files, song_pair

ORDERS = (("source1", "As Recording 1 played them"), ("slot", "By place in the show, oldest first"), ("manual", "Dragged by hand"))


def key(title):
    """A title without case, accents, punctuation and spacing."""
    t = unicodedata.normalize("NFKD", str(title).casefold())
    return re.sub(r"[\W_]+", "", "".join(c for c in t if not unicodedata.combining(c)))


def loose_key(title):
    """The same without anything in brackets."""
    return key(re.sub(r"[(\[].*?[)\]]", " ", str(title))) or key(title)


def settings(project):
    s = project.setdefault("set", {})
    for k, v in (("renames", []), ("order", "source1"), ("order_list", []), ("songs", {}), ("same", {}), ("mode", "under"),
                 ("lower_vocal", True), ("levels_db", list(constants.SET_LAYER_LEVELS_DB))):
        s.setdefault(k, v)
    return s


def songs_of(src, lengths_s):
    """[{"title", "from", "to"}] of a recording, in seconds of its own (repaired) audio. lengths_s: its
    files' lengths."""
    if src.get("songs"):
        return [dict(s) for s in src["songs"]]
    from aud_2_sbd.core import track_edit
    out, at = [], 0.0
    titles = src.get("song_titles") or {}
    for i, (f, n) in enumerate(zip(track_edit.pieces(src), lengths_s)):
        title = titles.get(str(i)) or import_files.title_from_record(f)
        out.append({"title": title, "from": at, "to": at + n})
        at += n
    return out


def entries(project, lists):
    """[{"key", "title", "members": {source id: index in its song list}}] in Recording 1's order, songs only
    others have put after the song they followed there. lists: {source id: songs_of()}."""
    s = settings(project)
    renames = {key(a): b for a, b in s["renames"] if key(a) and key(b)}
    out, by_key, by_loose = [], {}, {}
    for sid, songs in lists.items():
        last = None
        for i, song in enumerate(songs):
            title = renames.get(key(song["title"]), song["title"])
            k = s["same"].get(f"{sid}:{i}") or key(title)
            e = by_key.get(k)
            if e is None and loose_key(title) in by_loose and sid not in by_loose[loose_key(title)]["members"]:
                e = by_loose[loose_key(title)]
            if e is not None and sid in e["members"]:
                k, e = f"{k}#{sid}.{i}", None          # played twice: the second one stands on its own
            if e is None:
                e = {"key": k, "title": title, "members": {}}
                first = sid == min(lists)
                out.insert(len(out) if first else (out.index(last) + 1 if last else 0), e)
                by_key[k] = e
                by_loose.setdefault(loose_key(title), e)
            e["members"][sid] = i
            last = e
    return out


def with_choices(project, found, lists, dates=None, everything=False):
    """The entries with the user's choices filled in: lead, playback, own_version, skip; in running order.
    everything: songs left out of the set too, for the page."""
    s = settings(project)
    out = []
    for e in found:
        own = s["songs"].get(e["key"]) or {}
        lead = own.get("lead") if own.get("lead") in e["members"] else min(e["members"])
        e = dict(e, title=own.get("title") or e["title"], lead=lead, playback=bool(own.get("playback")),
                 own_version=bool(own.get("own_version")), skip=bool(own.get("skip")), layers=own.get("layers"))
        i = e["members"][lead]
        songs = lists[lead]
        e.update(index=i, next_index=i + 1, slot=i / max(len(songs) - 1, 1), **{"from": songs[i]["from"], "to": songs[i]["to"]})
        out.append(e)
    out = [e for e in out if everything or not e["skip"]]
    if s["order"] == "slot":
        out.sort(key=lambda e: (round(e["slot"], 2), str((dates or {}).get(e["lead"]) or "9")))
    elif s["order"] == "manual" and s["order_list"]:
        rank = {k: i for i, k in enumerate(s["order_list"])}
        out.sort(key=lambda e: rank.get(e["key"], len(rank)))
    return out


def candidates(entry):
    """Source ids that could go under a song's lead: everybody who played it, unless it is playback over the
    PA (every room smears that differently, and copies only blur it) or a version of its own."""
    if entry["playback"] or entry["own_version"]:
        return []
    return [sid for sid in entry["members"] if sid != entry["lead"]]


def choose_layers(entry, pairs, weights, count):
    """[(source id, pair)] to use, best first: coverage times how good the recording is. pairs: {source id:
    song_pair.measure result}. The user's own pick, if there is one, is kept as it is."""
    usable = [(sid, p) for sid, p in pairs.items() if song_pair.verdict(p)[0] != "no"]
    if entry.get("layers") is not None:
        return [(sid, p) for sid, p in ((sid, pairs.get(sid)) for sid in entry["layers"]) if p and p["parts"]][:count]
    usable.sort(key=lambda x: -x[1]["coverage"] * weights.get(x[0], 1.0))
    return usable[:count]


def pair_id(entry, sid):
    return f"{entry['key']}|{entry['lead']}|{sid}"
