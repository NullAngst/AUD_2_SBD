"""Import: copy originals into the project, decode, join into the source's working file.

Owns the order: copy, decode each file, join (always end to end, exactly as recorded), record
file boundaries, and add split markers at file boundaries for an individual-tracks import.

append() adds more files to a source that already has some (CD 2 of a two-CD set): they go on
after the existing audio, so every time already on the timeline (markers, pins, song ends) stays
put, and they get their own disc number for the tags and the info file.
"""
from pathlib import Path

from aud_2_sbd import constants
from aud_2_sbd.core import import_files, input_decode, join_files, project_store, split_markers, working_file


def working_path(cache, source_id):
    return Path(cache) / f"working_source{source_id}.npy"


def run(ctx, project_folder, project, source_id, paths, mode="join"):
    """mode: join (one recording) or tracks (each file is a track). A DVD title's VOB parts are
    read as one stream (import_files.VobSet)."""
    paths = import_files.group_vob_sets(paths)
    src = project_store.source(project, source_id)
    folder = project_store.source_folder(project_folder, project, source_id)
    cache = project_store.cache_dir(project_folder)
    cache.mkdir(parents=True, exist_ok=True)

    ctx.status("Copying originals")
    known = {f.get("sha256"): f for f in src["files"]}      # rebuilding: the copies in the project come back in
    records = import_files.copy_all(paths, folder, progress=ctx.sub(0.0, 0.15))
    for rec in records:
        if (known.get(rec["sha256"]) or {}).get("folder"):
            rec["folder"] = known[rec["sha256"]]["folder"]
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
    _, starts, src["healed"] = join_files.join(parts, working_path(cache, source_id), 2, rate,
                                               [r.get("codec") in constants.LOSSY_CODECS for r in records])
    for i, rec in enumerate(records):
        rec["start_frame"] = int(starts[i])
        rec["frames"] = int(parts[i].shape[0])
        disc, track = import_files.disc_track_from_name(rec["original"])
        # joined files are one disc each (tape sides, sets) unless the names say otherwise
        rec["disc"], rec["track"] = disc if disc else (None if mode == "tracks" else i + 1), track
    for i in range(len(parts)):
        (cache / f"decoded_s{source_id}_{i}.npy").unlink(missing_ok=True)

    src["files"] = records
    src["import_mode"] = mode
    src.pop("card", None)
    if mode == "tracks" and source_id == 1:
        project["markers"] = []
        for rec in records:
            split_markers.add(project["markers"], rec["start_frame"] / rate, import_files.title_from_record(rec))
        project["splits_enabled"] = True
    project_store.save(project_folder, project)
    ctx.progress(1.0)
    return working_file.open_read(working_path(cache, source_id))


def append(ctx, project_folder, project, source_id, paths, mode="join", disc=None):
    """Add files after the source's existing audio. disc: the disc number for all of them (default:
    the next one). Their originals go to "Disc N/" in the source folder, since rips of different
    discs often reuse names like track01.flac."""
    paths = import_files.group_vob_sets(paths)
    src = project_store.source(project, source_id)
    if not src["files"]:
        return run(ctx, project_folder, project, source_id, paths, mode)
    rate = project["sample_rate"]
    disc = int(disc or next_disc(src))
    sub = f"Disc {disc}"
    folder = project_store.source_folder(project_folder, project, source_id) / sub
    cache = project_store.cache_dir(project_folder)
    current = working_path(cache, source_id)
    if not current.exists():
        raise FileNotFoundError("This source's working file is missing. Reopen the project to rebuild it first.")

    ctx.status(f"Copying disc {disc} originals")
    records = import_files.copy_all(paths, folder, progress=ctx.sub(0.0, 0.15))
    parts = [working_file.open_read(current)]
    for i, (p, rec) in enumerate(zip(paths, records)):
        ctx.status(f"Decoding {p.name}")
        parts.append(input_decode.decode_to_working(
            p, cache / f"decoded_s{source_id}_add{i}.npy", rate, 2, from_video=rec["kind"] == "video",
            expected_seconds=rec["duration"], progress=ctx.sub(0.15 + 0.7 * i / len(paths), 0.7 / len(paths))))
    ctx.status("Joining")
    lossy = [r.get("codec") in constants.LOSSY_CODECS for r in [src["files"][-1]] + records]
    _, starts, healed = join_files.join(parts, current, 2, rate, lossy)
    src["healed"] = (src.get("healed") or 0) + healed
    src.pop("card", None)               # measured again, with the new files in it
    for i, rec in enumerate(records, start=1):
        _, track = import_files.disc_track_from_name(rec["original"])
        rec["original"] = f"{sub}/{rec['original']}"
        rec["start_frame"] = int(starts[i])
        rec["frames"] = int(parts[i].shape[0])
        rec["disc"], rec["track"] = disc, track
    for i in range(len(records)):
        (cache / f"decoded_s{source_id}_add{i}.npy").unlink(missing_ok=True)
    src["files"].extend(records)
    if source_id == 1:
        # a new disc starts a new track; an individual-tracks import starts one per file
        markers = project.setdefault("markers", [])
        for k, rec in enumerate(records):
            if mode == "tracks" or k == 0:
                split_markers.add(markers, rec["start_frame"] / rate,
                                  import_files.title_from_record(rec) if mode == "tracks" else "")
        if mode == "tracks":
            project["splits_enabled"] = True
    elif project.get("matrix"):
        src["needs_recheck"] = True
    project_store.save(project_folder, project)
    ctx.progress(1.0)
    return working_file.open_read(current)


def next_disc(src):
    """One past the highest disc number among the source's files."""
    discs = [f.get("disc") or (i + 1 if src.get("import_mode") != "tracks" else 1) for i, f in enumerate(src["files"])]
    return max(discs or [0]) + 1
