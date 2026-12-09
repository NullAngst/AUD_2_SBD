"""Export: owns the order of export steps.

1. Bring the repair tier (or the matrix) up to date.
2. Measure the chain's loudness, if the loudness stage is on.
3. Render the live chain over the whole recording.
4. Write the full-show file and/or split files, with tags.
5. Write the info .txt.
6. Matrix projects: write each non-master source to Adjusted AUD / Adjusted SBD.
"""
from pathlib import Path

import numpy as np

from aud_2_sbd.core import (export_adjusted, export_render, export_split, info_txt, project_store, stage_registry,
                            tag_writer, working_file)
from aud_2_sbd.jobs import matrix_job, repair_job


def disc_lookup(project):
    """Disc number for a time on the output timeline: one disc per source file of the master
    (a tape side or a set). An individual-tracks import shares one disc unless names carry disc numbers."""
    sr = project["sample_rate"]
    files = project["sources"][0]["files"]
    final = project.get("matrix_settings", {}).get("final_runs") if project.get("matrix") else None
    if final:
        spans = export_adjusted.file_spans(final[0], sr)
        starts = [spans[i][0] / sr for i in sorted(spans)]
    else:
        starts = [f.get("start_frame", 0) / sr for f in files]
    tracks = project["sources"][0].get("import_mode") == "tracks"
    # a file's own disc number wins (named d2t05, or added later as disc 2); otherwise joined files
    # are one disc each and an individual-tracks import is all one disc
    discs = [f.get("disc") or (1 if tracks else i + 1) for i, f in enumerate(files)]

    def disc_of(t):
        idx = max([i for i, s in enumerate(starts) if s <= t + 1e-6] or [0])
        return discs[idx] if discs else 1
    return disc_of, max(discs or [1])


def stage_names(project):
    names = []
    for src in project["sources"]:
        for m in stage_registry.repair_stages():
            v = stage_registry.values(src.get("repair"), m)
            if v.get("enabled") and m.SPEC.name not in names:
                names.append(m.SPEC.name)
    if project.get("matrix"):
        names.append("matrix")
    for m in stage_registry.LIVE:
        if stage_registry.values(project.get("live"), m).get("enabled"):
            names.append(m.SPEC.name)
    return names


def run(ctx, project_folder, project, app_settings, options):
    folder = Path(project_folder)
    sr = project["sample_rate"]
    name = project_store.safe_name(options.get("name") or "Edit")
    fmt, depth = options.get("format", "FLAC"), int(options.get("depth", 24))
    out_sr = options.get("sample_rate") or sr
    ext = ".flac" if fmt == "FLAC" else ".wav"
    targets = []
    if options.get("full_show", True):
        targets.append(folder / f"{name}{ext}")
    if options.get("splits") and project.get("markers"):
        targets.append(folder / name)
    if options.get("write_info", True):
        targets.append(folder / f"{name}.txt")
    if not options.get("overwrite"):
        clash = [str(t) for t in targets if t.exists()]
        if clash:
            raise FileExistsError("Already exists: " + ", ".join(clash))

    ctx.status("Bringing renders up to date")
    if project.get("matrix"):
        built = matrix_job.build(ctx_sub(ctx, 0.0, 0.3), project_folder, project, app_settings)
        src_path, blend_sources = built["output"], built["sources"]
    else:
        src_path = repair_job.run(ctx_sub(ctx, 0.0, 0.3), project_folder, project, 1, app_settings)["output"]
        blend_sources = None
    src = working_file.open_read(src_path)
    live = project.setdefault("live", {})
    loud = stage_registry.values(live, stage_registry.by_id("loudness"))
    if loud.get("enabled"):
        ctx.status("Measuring loudness")
        measured = export_render.measure(src, sr, live, progress=ctx.sub(0.3, 0.08))
        if np.isfinite(measured):
            live.setdefault("loudness", {}).update(measured_lufs=round(float(measured), 2))
            # the limiter takes some level off; measure once more with it in and correct by the difference
            ctx.status("Checking loudness after the limiter")
            after = export_render.measure(src, sr, live, progress=ctx.sub(0.38, 0.07), include_loudness=True)
            if np.isfinite(after):
                live["loudness"]["measured_lufs"] = round(float(measured - (loud["target_lufs"] - after)), 2)
    ctx.status("Rendering")
    cache = project_store.cache_dir(project_folder)
    rendered = export_render.render(src, sr, live, cache / "export_render.npy", progress=ctx.sub(0.45, 0.3))

    tags = dict(project.get("tags", {}))
    disc_of, disc_total = disc_lookup(project)
    tags["disctotal"] = disc_total
    written = []
    tracks_for_info = []
    if options.get("full_show", True):
        ctx.status("Writing the full show")
        path = folder / f"{name}{ext}"
        export_render.write_file(rendered, sr, path, fmt, depth, out_sr)
        tag_writer.write(path, dict(tags, title=tags.get("album") or name))
        written.append(path)
    if options.get("splits") and project.get("markers"):
        ctx.status("Writing split files")
        parts = export_split.write(rendered, sr, folder / name, project["markers"], fmt, depth, tags, out_sr,
                                   disc_of=disc_of, progress=ctx.sub(0.8, 0.1))
        written += [p for p, *_ in parts]
        tracks_for_info = parts
    if options.get("write_info", True):
        ctx.status("Writing the info file")
        written.append(write_info(folder / f"{name}.txt", project, tags, tracks_for_info, rendered.shape[0] / sr,
                                  disc_of, fmt, depth, out_sr))
    if project.get("matrix") and options.get("adjusted", True) and blend_sources:
        ctx.status("Writing adjusted sources")
        steady = project["matrix_settings"].get("steady_source")
        for s in blend_sources:
            if s["id"] == 1 and steady == 1:
                continue
            src_rec = project_store.source(project, s["id"])
            written += export_adjusted.write_source(
                folder, src_rec, s["audio"], s["weight"], s["runs"], sr, src_rec["files"], fmt, depth, tags,
                match_fir=s.get("match_fir"), gain=s.get("lead_gain", 1.0))
    project["exports"].append({"name": name, "format": fmt, "depth": depth, "files": [str(p) for p in written]})
    project_store.save(project_folder, project)
    Path(cache / "export_render.npy").unlink(missing_ok=True)
    ctx.progress(1.0)
    return written


def write_info(path, project, tags, tracks, total_s, disc_of, fmt, depth, sr):
    discs = {}
    if tracks:
        for _, title, secs, disc in tracks:
            discs.setdefault(disc, []).append((title, secs))
    else:
        discs[1] = [(tags.get("album") or project["name"], total_s)]
    venue = {"venue": tags.get("venue", ""), "city": tags.get("location", ""), "region": "", "date": tags.get("date", "")}
    disc_list = [dict(venue, tracks=discs[d]) for d in sorted(discs)]
    notes = []
    if project.get("info", {}).get("auto_lineage", True):
        notes.append(info_txt.lineage_note(project))
        if tags.get("lineage"):
            notes.append(f"Lineage: {tags['lineage']}.")
    if project.get("info", {}).get("auto_stages", True):
        notes.append(info_txt.stages_note(stage_names(project)))
    text = info_txt.render(tags, disc_list, info_txt.format_label(fmt, depth, sr), " ".join(n for n in notes if n))
    Path(path).write_text(text)
    return path


def ctx_sub(ctx, base, span):
    from aud_2_sbd.jobs.matrix_job import _Sub
    return _Sub(ctx, ctx.sub(base, span))
