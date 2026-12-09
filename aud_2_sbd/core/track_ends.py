"""Song-end marks: where a song ends in one source, marked by ear on that source's lane.

They do two jobs. While lining up, every source's marks draw on the timeline as guide lines, so a
song end on lane 2 sitting just past the one on lane 1 shows the lineup is close. At export they
become the split points: a song's end is where the next track starts.

They are never sync points. A source may cut a song early (a tape flip, a recorder stopped during
the applause), so two sources' marks for the same song can sit seconds apart. Marks closer than
TRACK_END_MERGE_S on the timeline are one song end. Its position comes from Source 1 when Source 1
has a mark there, else from the latest mark, since a source that cut early ends too soon.

Marks are kept per source in that source's own time ("track_ends" on the source), so they stay
put when the lineup changes and are mapped onto the timeline when needed.
"""
from aud_2_sbd import constants
from aud_2_sbd.core import split_markers


def add(ends, t):
    ends.append(float(t))
    ends.sort()
    return ends


def move(ends, index, t):
    ends[index] = float(t)
    ends.sort()
    return ends


def remove(ends, index):
    ends.pop(index)
    return ends


def guidelines(source_ends, maps):
    """Every mark on the timeline, for drawing: [{"t", "source"}]. source_ends is
    {source id: [source time]}; maps is {source id: function source time -> timeline time}, or
    None for a source not lined up yet (its marks are left out until it is). Source 1 needs no map."""
    out = []
    for sid, ends in source_ends.items():
        fn = (lambda t: t) if sid == 1 else maps.get(sid)
        if fn is None:
            continue
        out.extend({"t": float(fn(t)), "source": sid} for t in ends)
    return sorted(out, key=lambda g: g["t"])


def song_ends(source_ends, maps, merge_s=constants.TRACK_END_MERGE_S):
    """Marks merged into song ends: [{"t", "sources", "spread_s", "early"}]. "early" lists the
    sources whose mark is more than a second before the chosen position: those cut the song short."""
    marks = guidelines(source_ends, maps)
    groups = []
    for m in marks:
        if groups and m["t"] - groups[-1][-1]["t"] <= merge_s:
            groups[-1].append(m)
        else:
            groups.append([m])
    out = []
    for g in groups:
        master = [m["t"] for m in g if m["source"] == 1]
        t = master[0] if master else max(m["t"] for m in g)
        out.append({"t": t, "sources": sorted({m["source"] for m in g}),
                    "spread_s": max(m["t"] for m in g) - min(m["t"] for m in g),
                    "early": sorted({m["source"] for m in g if m["t"] < t - 1.0})})
    return out


def sync_markers(markers, ends, merge_s=constants.TRACK_END_MERGE_S):
    """Rebuild the split markers that come from song ends, keeping the ones placed by hand.

    A song end at t starts the next track at t. Titles carry over from the old end-made marker
    nearest each new one (within merge_s), so moving a mark does not lose the title typed for it.
    A hand-placed marker within merge_s of a song end wins, and no second marker is added there."""
    manual = [m for m in markers if not m.get("from_end")]
    old = [m for m in markers if m.get("from_end")]
    fresh = []
    for e in ends:
        if any(abs(m["t"] - e["t"]) <= merge_s for m in manual):
            continue
        near = min(old, key=lambda m: abs(m["t"] - e["t"]), default=None)
        keep = near if near is not None and abs(near["t"] - e["t"]) <= merge_s else {}
        fresh.append({"t": e["t"], "title": keep.get("title", ""), "number": None, "from_end": True,
                      "verified": keep.get("verified", False),
                      **({"manual_number": True, "number": keep["number"]} if keep.get("manual_number") else {})})
    markers[:] = manual + fresh
    return split_markers.renumber(markers)
