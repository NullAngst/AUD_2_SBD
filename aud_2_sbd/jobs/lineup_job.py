"""Line up mode: sync pins, song-end marks and trims on a source, turned into the runs the
matrix build reads.

Where things are stored, per source in project.json:
- "lineup": sync pin pairs (core/sync_pins.py); t1 is timeline time, t2 is this source's time
- "track_ends": song-end marks in this source's own time; Source 1's are in timeline time
- "trim": {"start", "end"} in this source's own time, either None
Pins win over automatic placement: once a source has a completed pair, its runs come from the
pins. Without pins, automatic placement (matrix_job.place) still works as a first guess.
"""
import numpy as np

from aud_2_sbd.core import matrix_place, project_store, sync_pins, track_ends
from aud_2_sbd.jobs import matrix_job


def state(src):
    return src.setdefault("lineup", sync_pins.new_state())


def source_length(project, src):
    return sum(matrix_job.file_lengths_s(project, src))


def default_speed(src):
    """Speed for a lineup with one pin pair only: from matching the first pin's music, else from
    automatic placement, else 1.0."""
    hint = (src.get("lineup") or {}).get("speed_hint")
    if hint:
        return float(hint)
    speeds = [p.get("speed") for p in src.get("placements") or [] if p and p.get("speed")]
    return float(np.median(speeds)) if speeds else 1.0


def solve(project, source_id):
    """Recompute the source's runs from its pins and trim. Returns sync_pins.solve's result."""
    src = project_store.source(project, source_id)
    lengths = matrix_job.file_lengths_s(project, src)
    trim = src.get("trim") or {}
    res = sync_pins.solve(state(src), sum(lengths), lengths, default_speed(src),
                          trim=(trim.get("start"), trim.get("end")) if trim else None)
    if res["pairs"]:
        if res["runs"] != src.get("runs"):
            # the lineup changed: drift followed for the old one no longer applies, and a locked
            # source needs another listen before it goes into the matrix
            src["runs"] = res["runs"]
            src["runs_tracked"] = None
            if source_id != 1 and src.get("confirmed"):
                src["confirmed"] = False
                src["needs_recheck"] = True
    elif src.get("runs") and trim and any(r.get("manual") for r in src["runs"]):
        src["runs"] = sync_pins.clip_runs(src["runs"], trim.get("start"), trim.get("end"))
    return res


def runs_for(project, source_id):
    """The runs a lane is drawn through: Source 1 through the master layout, others through
    tracked drift if there is any, else their pins or placement. None when not placed at all."""
    if source_id == 1:
        return matrix_job.master_runs(project) if project.get("matrix") else None
    src = project_store.source(project, source_id)
    return src.get("runs_tracked") or src.get("runs") or None


def to_timeline(project, source_id, t):
    runs = runs_for(project, source_id)
    if source_id == 1 or not runs:
        return t if source_id == 1 else None
    return matrix_place.map_time(runs, t)


def pins_for_drift(src):
    """Completed pairs in the form matrix_job.track holds fixed while following drift."""
    return [{"timeline_s": a, "source_t": b} for a, b, _ in sync_pins.complete_pairs(state(src))]


def auto_drift(ctx, project_folder, project, source_id, app_settings):
    src = project_store.source(project, source_id)
    src["pins"] = pins_for_drift(src)
    return matrix_job.track(ctx, project_folder, project, source_id, app_settings)


def lock(project_folder, project, source_id):
    matrix_job.confirm(project_folder, project, source_id)


def set_trim(project, source_id, start=None, end=None):
    src = project_store.source(project, source_id)
    trim = src.setdefault("trim", {"start": None, "end": None})
    if start is not None:
        trim["start"] = None if start == "clear" else float(start)
    if end is not None:
        trim["end"] = None if end == "clear" else float(end)
    return solve(project, source_id)


def song_ends(project):
    """Every source's song-end marks merged into song ends on the timeline."""
    ends, maps = {}, {}
    for src in project["sources"]:
        if src.get("track_ends"):
            ends[src["id"]] = src["track_ends"]
            runs = runs_for(project, src["id"])
            if src["id"] != 1:
                maps[src["id"]] = (lambda t, r=runs: matrix_place.map_time(r, t)) if runs else None
    return track_ends.song_ends(ends, maps)


def guidelines(project):
    ends, maps = {}, {}
    for src in project["sources"]:
        if src.get("track_ends"):
            ends[src["id"]] = src["track_ends"]
            runs = runs_for(project, src["id"])
            if src["id"] != 1:
                maps[src["id"]] = (lambda t, r=runs: matrix_place.map_time(r, t)) if runs else None
    return [g for g in track_ends.guidelines(ends, maps) if g["t"] is not None]


def add_song_end(project, source_id, t):
    src = project_store.source(project, source_id)
    track_ends.add(src.setdefault("track_ends", []), t)
    refresh_markers(project)


def remove_song_end(project, source_id, index):
    src = project_store.source(project, source_id)
    track_ends.remove(src.setdefault("track_ends", []), index)
    refresh_markers(project)


def refresh_markers(project):
    """Split markers follow the song ends; hand-placed ones stay."""
    track_ends.sync_markers(project.setdefault("markers", []), song_ends(project))
