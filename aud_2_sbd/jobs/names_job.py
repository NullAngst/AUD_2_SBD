"""Name a recording's songs by matching them with another recording that has titles (core/track_names.py).

Owns the order: read both recordings, compute their features once (kept in the cache), then either name
the files one by one or, for one long file, find the songs in it and place the track points too.
"""
import hashlib
import re
from pathlib import Path

import numpy as np

from aud_2_sbd.core import project_store, set_builder, song_locator, track_edit, track_names, working_file
from aud_2_sbd.jobs import matrix_job

UNNAMED = re.compile(r"^(track|title|audio ?track|untitled|zoom|dr|tascam|rec)?[\s_-]*\d*$", re.IGNORECASE)


def has_titles(songs):
    """Most of a recording's songs have a real name, not Track01."""
    return len(songs) > 1 and sum(not UNNAMED.match(s["title"].strip()) for s in songs) > len(songs) / 2


def songs_of(project, sid):
    src = project_store.source(project, sid)
    if sid == 1 and not src.get("songs") and src.get("import_mode") != "tracks" and project.get("markers") and not project.get("matrix"):
        marks = sorted(project["markers"], key=lambda m: m["t"])
        total = sum(matrix_job.file_lengths_s(project, src))
        return [{"title": m["title"], "from": m["t"], "to": n["t"] if n else total} for m, n in zip(marks, marks[1:] + [None]) if m["title"]]
    return set_builder.songs_of(src, matrix_job.file_lengths_s(project, src))


def reference_for(project, sid):
    """The recording to take names from: the first other one whose songs have titles, or None."""
    for s in project["sources"]:
        if s["id"] != sid and s.get("files") and has_titles(songs_of(project, s["id"])):
            return s["id"]
    return None


def _features(ctx, project_folder, path, sr, start, end):
    key = hashlib.sha256(f"{Path(path).name}|{start:.3f}|{end:.3f}".encode()).hexdigest()[:20]
    cached = project_store.cache_dir(project_folder) / "chroma" / f"{key}.npy"
    if cached.exists():
        return np.load(cached)
    x = working_file.open_read(path)
    f = song_locator.features_of(x[int(start * sr):int(end * sr)], sr).astype(np.float32)
    cached.parent.mkdir(parents=True, exist_ok=True)
    np.save(cached, f)
    return f


def run(ctx, project_folder, project, sid, app_settings):
    """{'songs': [{'title', 'from', 'to', 'suggested'}], 'note'} for recording sid."""
    ref = reference_for(project, sid)
    if ref is None:
        raise ValueError("No other recording in this project has song titles to match with.")
    sr = project["sample_rate"]
    paths = {k: matrix_job.source_audio(ctx, project_folder, project, k, app_settings)[1] for k in (ref, sid)}
    known = []
    titled = songs_of(project, ref)
    for k, s in enumerate(titled):
        ctx.status(f"Reading {s['title']}")
        known.append((s["title"], _features(ctx, project_folder, paths[ref], sr, s["from"], s["to"])))
        ctx.progress(0.35 * (k + 1) / len(titled))
    src = project_store.source(project, sid)
    total = working_file.frames(paths[sid]) / sr
    if len(track_edit.pieces(src)) <= max(2, len(titled) // 4):
        ctx.status("Finding the songs in the whole recording")
        show = _features(ctx, project_folder, paths[sid], sr, 0.0, total)
        found = track_names.split_long(show, known, total, ctx.sub(0.5, 0.5))
        songs = [{"title": f["title"], "from": f["start"], "to": f["end"], "suggested": True} for f in found]
        lost = [t for t, _ in known if t not in {s["title"] for s in songs}]
        note = f"Found {len(songs)} of {len(known)} songs." + (f" Not found: {', '.join(lost)}." if lost else "")
        return {"songs": songs, "note": note}
    pieces = set_builder.songs_of(dict(src, songs=None), matrix_job.file_lengths_s(project, src))
    feats = []
    for k, p in enumerate(pieces):
        ctx.status(f"Reading file {k + 1} of {len(pieces)}")
        feats.append(_features(ctx, project_folder, paths[sid], sr, p["from"], p["to"]))
        ctx.progress(0.35 + 0.35 * (k + 1) / len(pieces))
    ctx.status("Matching")
    names = track_names.name_pieces(feats, known, ctx.sub(0.7, 0.3))
    songs = [dict(p, title=n["title"] or p["title"], suggested=n["sure"]) for p, n in zip(pieces, names)]
    n = sum(x["sure"] for x in names)
    return {"songs": songs, "note": f"Named {n} of {len(pieces)} files. The rest kept their names: nothing matched them well enough."
            if n < len(pieces) else f"Named all {n} files."}
