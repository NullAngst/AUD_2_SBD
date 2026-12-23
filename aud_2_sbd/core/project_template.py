"""Templates: everything done to a project, without the audio, so it can be redone on other copies.

A template carries each recording's type and file list (names and lengths), the lineup (the maps
from each recording onto the timeline, Source 1's file gaps, the steady clock), the matrix layer
settings, the repair and cleanup settings, repairs to the files, track marks and titles, tags, artwork
paths, discs, level and tone per track, and export settings. For a set of different shows it carries the
song lists, leads, running order and layers, and every measured song pair, so none of that is worked out
again; the pairs are only checked against the new files (core/song_pair.py recheck).
Load the same recordings in the same order (for example the lossless files a set of MP3s came
from), apply the template, and the project ends up where the template's project was.

Times are stored against files, never against the joined recording: a map point is "file 3,
41.2 s in", and a timeline point is "41.2 s after Source 1's file 3 starts on the timeline". So
files that differ in length by a few samples at their ends (an MP3's padding) still line up. A
file that also differs at its start can shift by a few ms; apply() reports which recordings
should have their lineup checked, and the window runs that check.

The file is JSON, named "<project title>-<unix time>.json".
"""
import json
import time
from pathlib import Path

import numpy as np

from aud_2_sbd import constants
from aud_2_sbd.core import stage_registry, stage_speed, track_edit

KIND = "AUD_2_SBD template"
VERSION = 2
LENGTH_TOL_S = 0.002        # files closer than this in length need no lineup check
LENGTH_MAX_S = 2.0          # further apart than this they are probably different files
MS_KEYS = ("master_gaps", "master_gaps_measured", "master_gaps_by", "steady_source", "steady_override",
           "blend_modes", "crossover", "gap_ranges", "start_shift_s")
SOURCE_KEYS = ("type", "repair", "layer", "trim", "pins", "overrides", "confirmed", "import_mode", "label", "note", "preset",
               "show_date", "other_show", "finished", "edits", "songs", "song_titles", "layer_weight")
PROJECT_KEYS = ("extra_tags", "artwork", "discs", "replay_gain", "chapters", "shape", "set")


def file_name(project, title):
    safe = "".join(c if c.isalnum() or c in " ._-" else "_" for c in title).strip() or "Project"
    return f"{safe}-{int(time.time())}.json"


def _lengths(project, src):
    """Seconds per file as the lineup sees them: repaired, and after the Speed stage."""
    sr = project["sample_rate"]
    files = track_edit.pieces(src, sr)
    v = stage_registry.values(src.get("repair"), stage_speed)
    ratios = stage_speed.file_ratios(v, len(files)) if v.get("enabled") else [1.0] * len(files)
    return [f["frames"] / sr * r for f, r in zip(files, ratios)]


def _raw_lengths(project, src):
    return [f["frames"] / project["sample_rate"] for f in src["files"]]


def is_set(project):
    return any(s.get("other_show") for s in project["sources"][1:])


def _starts(lengths):
    return np.concatenate([[0.0], np.cumsum(lengths)])


def timeline_starts(master_lengths, gaps):
    """Where each Source 1 file starts on the timeline."""
    out, pos = [], 0.0
    for k, n in enumerate(master_lengths):
        out.append(pos)
        pos += n + (gaps[k] if k < len(gaps) and gaps[k] else 0.0)
    return np.array(out)


def _to_file(x, starts):
    """Joined time -> [file index, seconds into that file]. Times past the last start stay on it."""
    k = int(np.clip(np.searchsorted(starts, x, side="right") - 1, 0, len(starts) - 1))
    return [k, float(x - starts[k])]


def _from_file(pair, starts):
    k, local = pair
    return float(starts[min(int(k), len(starts) - 1)] + local)


def _runs_out(runs, src_starts, tl_starts):
    if not runs:
        return runs
    return [{"files": r.get("files", []),
             "knots_t": [_to_file(t, src_starts) for t in r["knots_t"]],
             "knots_v": [_to_file(v, tl_starts) for v in r["knots_v"]]} for r in runs]


def _runs_in(runs, src_starts, tl_starts, lengths):
    if not runs:
        return runs
    out = []
    for r in runs:
        files = r.get("files", [])
        out.append({"files": files, "file_lengths": [lengths[i] for i in files if i < len(lengths)],
                    "knots_t": [_from_file(p, src_starts) for p in r["knots_t"]],
                    "knots_v": [_from_file(p, tl_starts) for p in r["knots_v"]]})
    return out


def _markers_on_master(project):
    """Track marks sit on the output timeline. That is Source 1's own clock unless a matrix runs on
    another recording's clock; then they are kept in plain seconds."""
    ms = project.get("matrix_settings", {})
    if is_set(project):
        return False
    return not project.get("matrix") or ms.get("steady_source") in (None, project["sources"][0]["id"])


def build(project, pairs=None):
    """The template for a project, as a dict ready for json.dump. pairs: the measured song pairs of a set
    of different shows (jobs/beat_map_job.py keeps them)."""
    ms = project.get("matrix_settings", {})
    master = project["sources"][0]
    m_len = _lengths(project, master)
    tl = timeline_starts(m_len, ms.get("master_gaps") or [])
    shift = float(ms.get("start_shift_s") or 0.0) if project.get("matrix") else 0.0
    sources = []
    for src in project["sources"]:
        lengths = _lengths(project, src)
        st = _starts(lengths)
        entry = {k: src.get(k) for k in SOURCE_KEYS if k in src}
        entry["id"] = src["id"]
        entry["files"] = [dict({"name": Path(f.get("original") or f.get("path") or "").name,
                                "seconds": round(n, 6)}, **({"disc": f["disc"]} if f.get("disc") else {}))
                          for f, n in zip(src["files"], _raw_lengths(project, src))]
        if src is not master:
            entry["runs"] = _runs_out(src.get("runs"), st, tl)
            entry["runs_tracked"] = _runs_out(src.get("runs_tracked"), st, tl)
            d = src.get("drift") or {}
            entry["lineup"] = {"confident_pct": d.get("confident_pct"),
                               "edits": [dict(e, timeline_s=_to_file(e["timeline_s"], tl),
                                              source_s=_to_file(e["source_s"], st)) for e in d.get("edits", [])]}
        sources.append(entry)
    last_export = (project.get("exports") or [{}])[-1]
    return {
        "kind": KIND, "version": VERSION, "app_version": constants.APP_VERSION,
        "title": project.get("name", ""), "created": int(time.time()),
        "sample_rate": project["sample_rate"], "matrix": bool(project.get("matrix")),
        "sources": sources,
        "matrix_settings": {k: ms.get(k) for k in MS_KEYS if k in ms},
        "live": project.get("live", {}),
        "markers": [dict(m, t=_to_file(m["t"] + shift, tl)) if _markers_on_master(project) else dict(m)
                    for m in project.get("markers", [])],
        "tags": project.get("tags", {}), "info": project.get("info", {}),
        **{k: project[k] for k in PROJECT_KEYS if k in project},
        "pairs": pairs or {},
        "export": {k: last_export[k] for k in ("format", "depth") if k in last_export},
    }


def save(project, folder, title=None, pairs=None):
    path = Path(folder) / file_name(project, title or project.get("name", "Project"))
    path.write_text(json.dumps(build(project, pairs), indent=1))
    return path


def load(path):
    data = json.loads(Path(path).read_text())
    if data.get("kind") != KIND:
        raise ValueError("This is not an AUD_2_SBD template.")
    if int(data.get("version", 0)) > VERSION:
        raise ValueError("This template comes from a newer version of the app.")
    return data


def check(template, project):
    """(problems that stop it, notes). Recordings must match the template in number and order,
    with the same number of files of about the same lengths."""
    problems, notes = [], []
    ts, ps = template["sources"], project["sources"]
    if len(ts) != len(ps):
        problems.append(f"The template has {len(ts)} recordings, this project has {len(ps)}. "
                        f"Load them in the same order first.")
        return problems, notes
    for i, (t, p) in enumerate(zip(ts, ps), start=1):
        if len(t["files"]) != len(p["files"]):
            problems.append(f"Recording {i}: the template has {len(t['files'])} files, this project has "
                            f"{len(p['files'])}.")
            continue
        now = _raw_lengths(project, p) if int(template.get("version", 1)) >= 2 else _lengths(project, p)
        worst = max((abs(a["seconds"] - b) for a, b in zip(t["files"], now)), default=0.0)
        if worst > LENGTH_MAX_S:
            problems.append(f"Recording {i}: a file differs in length by {worst:.1f} s from the template's. "
                            f"Check the files and their order.")
        elif worst > LENGTH_TOL_S:
            notes.append(f"Recording {i}: files differ in length by up to {worst * 1000:.0f} ms; its lineup "
                         f"will be checked after applying.")
    if bool(template.get("matrix")) != bool(project.get("matrix")):
        problems.append("The template is for a matrix project and this one is not, or the other way round.")
    return problems, notes


def apply(template, project):
    """Apply to a project whose recordings are loaded. Returns the ids of the recordings whose
    lineup should be checked (file lengths differ). Raises ValueError if check() finds problems."""
    problems, _ = check(template, project)
    if problems:
        raise ValueError("\n".join(problems))
    ms = project.setdefault("matrix_settings", {})
    for k, v in template.get("matrix_settings", {}).items():
        ms[k] = v
    ms["master_gaps_locked"] = True          # the template's gaps stand; lining up does not re-measure them
    for k in PROJECT_KEYS:
        if k in template:
            project[k] = template[k]
    for t, src in zip(template["sources"], project["sources"]):
        for k in SOURCE_KEYS:
            if k in t:
                src[k] = t[k]
        src["edit_rate"] = project["sample_rate"]
    master = project["sources"][0]
    m_len = _lengths(project, master)
    tl = timeline_starts(m_len, ms.get("master_gaps") or [])
    recheck = []
    new_style = int(template.get("version", 1)) >= 2
    for t, src in zip(template["sources"], project["sources"]):
        for tf, f in zip(t["files"], src["files"]):
            if tf.get("disc"):
                f["disc"] = tf["disc"]
        lengths = _lengths(project, src)
        st = _starts(lengths)
        now = _raw_lengths(project, src) if new_style else lengths
        differs = max(abs(a["seconds"] - b) for a, b in zip(t["files"], now)) > LENGTH_TOL_S if now else False
        if src is master:
            if differs:
                recheck += [s["id"] for s in project["sources"][1:]]
            continue
        src["runs"] = _runs_in(t.get("runs"), st, tl, lengths)
        src["runs_tracked"] = _runs_in(t.get("runs_tracked"), st, tl, lengths)
        lin = t.get("lineup") or {}
        src["drift"] = {"method": "spectral", "confident_pct": lin.get("confident_pct"),
                        "edits": [dict(e, timeline_s=_from_file(e["timeline_s"], tl),
                                       source_s=_from_file(e["source_s"], st)) for e in lin.get("edits", [])],
                        "from_template": True}
        src["placements"] = src.get("placements") or []
        if differs and src["id"] not in recheck:
            recheck.append(src["id"])
    project["live"] = template.get("live", {})
    shift = float(ms.get("start_shift_s") or 0.0) if project.get("matrix") else 0.0
    project["markers"] = [dict(m, t=_from_file(m["t"], tl) - shift) if isinstance(m["t"], list) else dict(m)
                          for m in template.get("markers", [])]
    project["tags"] = template.get("tags", {})
    project["info"] = template.get("info", {})
    if template.get("export"):
        project["template_export"] = template["export"]
    ms["stale"] = True
    if is_set(project):
        return []                               # a set checks its song pairs instead
    return sorted(set(recheck))
