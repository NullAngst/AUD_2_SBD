"""Import: copy originals into the project, decode, join into the source's working file.

Owns the order: copy, decode each file, join (always end to end, exactly as recorded), record
file boundaries, and add split markers at file boundaries for an individual-tracks import.
"""
from pathlib import Path

from aud_2_sbd.core import import_files, input_decode, join_files, project_store, split_markers, working_file


def working_path(cache, source_id):
    return Path(cache) / f"working_source{source_id}.npy"


def run(ctx, project_folder, project, source_id, paths, mode="join"):
    """mode: join (one recording) or tracks (each file is a track)."""
    paths = [Path(p) for p in paths]
    src = project_store.source(project, source_id)
    folder = project_store.source_folder(project_folder, project, source_id)
    cache = project_store.cache_dir(project_folder)
    cache.mkdir(parents=True, exist_ok=True)

    ctx.status("Copying originals")
    records = import_files.copy_all(paths, folder, progress=ctx.sub(0.0, 0.15))
    rate, channels = import_files.working_format(paths)
    if project.get("sample_rate"):
        rate = project["sample_rate"]
    else:
        project["sample_rate"] = rate
    project["channels"] = 2

    parts = []
    for i, (p, rec) in enumerate(zip(paths, records)):
        ctx.status(f"Decoding {p.name}")
        part_path = cache / f"decoded_s{source_id}_{i}.npy"
        parts.append(input_decode.decode_to_working(
            p, part_path, rate, 2, from_video=rec["kind"] == "video", expected_seconds=rec["duration"],
            progress=ctx.sub(0.15 + 0.75 * i / len(paths), 0.75 / len(paths))))
    ctx.status("Joining")
    joined, starts = join_files.join(parts, working_path(cache, source_id), 2)
    for i, rec in enumerate(records):
        rec["start_frame"] = int(starts[i])
        rec["frames"] = int(parts[i].shape[0])
        disc, track = import_files.disc_track_from_name(rec["original"])
        rec["disc"], rec["track"] = disc, track
    for i in range(len(parts)):
        (cache / f"decoded_s{source_id}_{i}.npy").unlink(missing_ok=True)

    src["files"] = records
    src["import_mode"] = mode
    if mode == "tracks" and source_id == 1:
        project["markers"] = []
        for rec in records:
            split_markers.add(project["markers"], rec["start_frame"] / rate, import_files.title_from_record(rec))
        project["splits_enabled"] = True
    project_store.save(project_folder, project)
    ctx.progress(1.0)
    return working_file.open_read(working_path(cache, source_id))
