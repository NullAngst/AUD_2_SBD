"""Which recordings play in a stretch of the finished timeline, and how much of it each covers."""


def spans(project):
    """{source id: [(start, end)]} on the output timeline. A set of different shows stores its own; a
    blend's comes from the maps it was built with; one recording covers everything."""
    ms = project.get("matrix_settings") or {}
    if ms.get("coverage"):
        return {int(k): [tuple(x) for x in v] for k, v in ms["coverage"].items()}
    if project.get("matrix") and ms.get("final_runs"):
        ids = ms.get("final_sources") or [s["id"] for s in project["sources"]]
        return {sid: [(r["knots_v"][0], r["knots_v"][-1]) for r in runs] for sid, runs in zip(ids, ms["final_runs"])}
    return {}


def share(source_spans, start, end):
    """0..1 of start..end that the spans cover (they do not overlap)."""
    if end <= start:
        return 0.0
    return min(sum(max(0.0, min(b, end) - max(a, start)) for a, b in source_spans) / (end - start), 1.0)


def shares(project, start, end):
    """{source id: 0..1} for start..end; {} for a project with one recording."""
    return {sid: share(s, start, end) for sid, s in spans(project).items()}


def short_label(src):
    """What a recording is called in the report: its own label up to a bracket, else its type."""
    return (src.get("label") or src.get("type") or "Source").split(" (")[0].strip()


def labels(project):
    """{source id: name}, with the number added where two recordings share a name."""
    names = {s["id"]: short_label(s) for s in project["sources"]}
    twice = {n for n in names.values() if list(names.values()).count(n) > 1}
    return {sid: f"{n} {sid}" if n in twice else n for sid, n in names.items()}


def describe(project, start, end):
    """'SBD 100%, AUD 86%'; recordings under half a percent are left out. '' for one recording."""
    names = labels(project)
    return ", ".join(f"{names[sid]} {100 * c:.0f}%" for sid, c in shares(project, start, end).items()
                     if c >= 0.005 and sid in names)


def in_track(project, start, end):
    """{'lead', 'layers', 'coverage'} for tag placeholders: who leads a track and who plays under it."""
    names = labels(project)
    songs = (project.get("matrix_settings") or {}).get("set_songs") or []
    song = next((s for s in songs if s["start"] - 0.5 <= (start + end) / 2 <= s["end"] + 0.5), None)
    got = [(sid, c) for sid, c in shares(project, start, end).items() if c >= 0.005 and sid in names]
    if not got:
        return {"lead": names.get(project["sources"][0]["id"], ""), "layers": "", "coverage": ""}
    lead = song["lead"] if song else got[0][0]
    under = [f"{names[sid]} {100 * c:.0f}%" for sid, c in got if sid != lead]
    return {"lead": names.get(lead, ""), "layers": ", ".join(under),
            "coverage": ", ".join(f"{names[sid]} {100 * c:.0f}%" for sid, c in got)}
