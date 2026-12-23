"""Pitch per file of one recording against Recording 1 (core/pitch_offset.py).

A file is compared with the stretch of Recording 1 it was placed on, or with the song of the same name;
a file with neither is judged by its tuning. The recording is measured without its own per-file
correction, so measuring twice gives the same answer.
"""
import copy

import numpy as np

from aud_2_sbd.core import pitch_offset, project_store, set_builder, stage_registry, track_edit, working_file
from aud_2_sbd.jobs import matrix_job


def _partner(project, src, k, starts, lengths, lead_songs, own_songs):
    """(from s, to s) in Recording 1 that holds the same music as file k, or None."""
    for r in src.get("runs_tracked") or src.get("runs") or []:
        kt, kv = r["knots_t"], r["knots_v"]
        a, b = max(starts[k], kt[0]), min(starts[k] + lengths[k], kt[-1])
        if b - a > 20:
            return tuple(np.interp([a, b], kt, kv))
    if own_songs and k < len(own_songs):
        same = [s for s in lead_songs if set_builder.loose_key(s["title"]) == set_builder.loose_key(own_songs[k]["title"])]
        if same:
            return same[0]["from"], same[0]["to"]
    return None


def run(ctx, project_folder, project, sid, app_settings):
    """(file names, rows) for the pitch dialog."""
    sr = project["sample_rate"]
    lead = project["sources"][0]
    bare = copy.deepcopy(project)
    src = project_store.source(bare, sid)
    src.get("repair", {}).get("speed", {}).pop("file_cents", None)
    lead_path = matrix_job.source_audio(ctx, project_folder, bare, lead["id"], app_settings)[1]
    path = matrix_job.source_audio(ctx, project_folder, bare, sid, app_settings)[1]
    a, x = working_file.open_read(lead_path), working_file.open_read(path)
    lengths = matrix_job.file_lengths_s(bare, src)
    starts = np.concatenate([[0.0], np.cumsum(lengths)[:-1]])
    lead_songs = set_builder.songs_of(lead, matrix_job.file_lengths_s(bare, lead)) if lead.get("import_mode") == "tracks" else []
    own_songs = set_builder.songs_of(src, lengths) if src.get("import_mode") == "tracks" else []
    files, partners, names = [], [], []
    for k, f in enumerate(track_edit.pieces(src)):
        names.append(f.get("original", f"File {k + 1}"))
        files.append((x[int(starts[k] * sr):int((starts[k] + lengths[k]) * sr)], sr))
        span = _partner(project, src, k, starts, lengths, lead_songs, own_songs)
        partners.append((a[int(max(span[0], 0) * sr):int(span[1] * sr)], sr) if span else None)
    ctx.status("Measuring pitch file by file")
    grid = pitch_offset.grid_offset(pitch_offset.partials(pitch_offset.to_rate(a, sr)))[0] if None in partners else None
    rows = pitch_offset.measure_files(files, partners, grid)
    ctx.progress(1.0)
    return names, rows


def apply(project, sid, cents):
    """Take the corrections; the recording has to be lined up again after this."""
    src = project_store.source(project, sid)
    speed = src.setdefault("repair", {}).setdefault("speed", {})
    speed["file_cents"] = [round(float(c), 2) for c in cents]
    speed["enabled"] = any(speed["file_cents"]) or bool(stage_registry.values(src["repair"], stage_registry.by_id("speed")).get("cents"))
    forget_lineup(project, sid)


def forget_lineup(project, sid):
    """The recording's length or files changed: its place on the timeline has to be found again."""
    ms = project.setdefault("matrix_settings", {})
    for s in project["sources"][1:]:
        if s["id"] == sid or sid == project["sources"][0]["id"]:
            s.update(runs=None, runs_tracked=None, placements=[], drift={}, confirmed=False)
    ms["stale"] = True
