"""Export: owns the order of export steps.

1. Bring the repair tier (or the matrix) up to date.
2. Measure the chain's loudness, if the loudness stage is on.
3. Render the live chain over the whole recording.
4. Write the full-show file and/or split files, with tags.
5. Read every file back against the render, hash it, write the .sha256 list.
6. Write the report .txt: per track SHA-256, recordings, loudness and true peak before and after.
7. Matrix projects: write each non-master source to Adjusted AUD / Adjusted SBD.
"""
import time
from pathlib import Path

import numpy as np

from aud_2_sbd import constants
from aud_2_sbd.core import (export_adjusted, export_render, export_report, export_split, export_verify, info_txt,
                            project_store, stage_registry, tag_writer, working_file)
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
    entries = []          # (path, title, seconds, disc, start, end) for every audio file written
    total = rendered.shape[0]
    if options.get("full_show", True):
        ctx.status("Writing the full show")
        path = folder / f"{name}{ext}"
        export_render.write_file(rendered, sr, path, fmt, depth, out_sr)
        tag_writer.write(path, dict(tags, title=tags.get("album") or name))
        written.append(path)
        entries.append((path, tags.get("album") or name, total / sr, None, 0, total))
    if options.get("splits") and project.get("markers"):
        ctx.status("Writing split files")
        parts = export_split.write(rendered, sr, folder / name, project["markers"], fmt, depth, tags, out_sr,
                                   disc_of=disc_of, progress=ctx.sub(0.8, 0.05))
        written += [p[0] for p in parts]
        entries += parts
    ctx.status("Reading every file back and checking it")
    checks = []
    for k, (path, *_rest, start, end) in enumerate(entries):
        check = export_verify.read_back(path, rendered, start, end, depth, fmt, resampled=out_sr != sr)
        check["sha256"] = export_verify.sha256(path)
        checks.append(check)
        ctx.progress(0.85 + 0.05 * (k + 1) / max(len(entries), 1))
    sums = folder / f"{name}.sha256"
    if entries:
        export_verify.write_checksums(sums, [(e[0], c["sha256"]) for e, c in zip(entries, checks)])
        written.append(sums)
    if options.get("write_info", True):
        ctx.status("Measuring each track for the report")
        written.append(write_info(folder / f"{name}.txt", project, tags, entries, checks, src, rendered,
                                  blend_sources, disc_of, fmt, depth, out_sr, sums.name, ctx))
    bad = [(e[0], c["problem"]) for e, c in zip(entries, checks) if not c["ok"]]
    if bad:
        raise IOError("These files did not read back correctly: " +
                      "; ".join(f"{Path(p).name} ({why})" for p, why in bad))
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


def write_info(path, project, tags, entries, checks, before, after, blend_sources, disc_of, fmt, depth, out_sr,
               sums_name, ctx=None):
    """The report .txt (core/info_txt.py). before: the audio the cleanup chain started from
    (blend or repaired recording), after: the render; both on the output timeline."""
    sr = project["sample_rate"]
    venue = {"venue": tags.get("venue", ""), "city": tags.get("location", ""), "region": "", "date": tags.get("date", "")}
    tracks, whole = {}, None
    for k, ((p, title, secs, disc, start, end), check) in enumerate(zip(entries, checks)):
        t = {"title": title, "seconds": secs, "sha256": check["sha256"]}
        t.update(export_report.levels(before, after, sr, start, end))
        if blend_sources:
            t["sources"] = export_report.coverage(blend_sources, start, end)
        if disc is None:
            whole = t
        else:
            tracks.setdefault(disc, []).append(t)
        if ctx:
            ctx.progress(0.9 + 0.05 * (k + 1) / max(len(entries), 1))
    if tracks:
        disc_list = [dict(venue, tracks=tracks[d]) for d in sorted(tracks)]
    elif whole:
        disc_list, whole = [dict(venue, tracks=[whole])], None
    else:
        disc_list = [dict(venue, tracks=[])]
    lineage = info_txt.lineage_line(project, fmt, depth, out_sr, tags.get("lineage", "")) \
        if project.get("info", {}).get("auto_lineage", True) else tags.get("lineage", "")
    notes = notes_lines(project, fmt, depth, out_sr, entries, checks, sums_name, bool(tracks))
    text = info_txt.render(tags, disc_list, info_txt.format_label(fmt, depth, out_sr), lineage, notes, whole)
    Path(path).write_text(text)
    return path


def notes_lines(project, fmt, depth, sr, entries, checks, sums_name, split):
    """The 'Key: value' lines of the report's Notes section."""
    lines = []
    if project.get("matrix"):
        lines += matrix_lines(project)
    if project.get("info", {}).get("auto_stages", True):
        chain = []
        for src in project["sources"]:
            for m in stage_registry.repair_stages():
                v = stage_registry.values(src.get("repair"), m)
                if v.get("enabled"):
                    chain.append(f"Source {src['id']} {info_txt.describe_stage(m.SPEC, v)}")
        for m in stage_registry.LIVE:
            v = stage_registry.values(project.get("live"), m)
            if v.get("enabled") and m.SPEC.id != "loudness":
                chain.append(info_txt.describe_stage(m.SPEC, v))
        lines.append("Chain: " + ("; ".join(chain) if chain else "none, the audio is as recorded"))
        loud = stage_registry.values(project.get("live"), stage_registry.by_id("loudness"))
        if loud.get("enabled"):
            lines.append(f"Leveling: target {loud['target_lufs']:.1f} LUFS, ceiling {loud['ceiling_db']:.1f} dBTP, "
                         f"measured {loud.get('measured_lufs', 0):.1f} LUFS before gain")
        else:
            lines.append("Leveling: none, no gain change")
    dither = ", TPDF dither" if int(depth) == 16 else ""
    lines.append(f"Output: {fmt}, {depth}-bit, {sr / 1000:g} kHz{dither}")
    if split:
        lines.append("Track edges: cut at the track marks, gapless, no fades")
    bad = [Path(e[0]).name for e, c in zip(entries, checks) if not c["ok"]]
    diffs = [c["max_diff"] for c in checks if c.get("max_diff") is not None]
    if not entries:
        pass
    elif bad:
        lines.append("Verification: FAILED for " + ", ".join(bad) + f"; SHA-256 sums in {sums_name}")
    else:
        within = f" (largest difference {max(diffs):.1e}, within dither)" if diffs else ""
        lines.append(f"Verification: every file was read back in full and checked against the render{within}; "
                     f"SHA-256 sums in {sums_name}")
    lines.append(f"Exported: {time.strftime('%Y-%m-%d %H:%M', time.gmtime())} UTC with "
                 f"{constants.APP_NAME} {constants.APP_VERSION}")
    return lines


def _clock(s):
    s = int(round(s))
    return f"{s // 3600}:{(s % 3600) // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def matrix_lines(project):
    """Matrix, lineup and gap lines for a matrix report."""
    ms = project.get("matrix_settings", {})
    srcs = project["sources"]
    lead = srcs[0]
    parts = [f"Source {lead['id']} {lead['type']} up front"]
    for s in srcs[1:]:
        lay = s.get("layer") or {}
        if lay.get("enabled"):
            parts.append(f"Source {s['id']} {s['type']} layered {lay.get('level_db', constants.LAYER_LEVEL_DB):.1f} dB "
                         f"under it (high-pass {lay.get('highpass_hz', constants.LAYER_HIGHPASS_HZ):g} Hz, width "
                         f"{lay.get('width', constants.LAYER_WIDTH):g}, rising up to "
                         f"{lay.get('rise_db', constants.LAYER_RISE_DB):g} dB where Source 1 goes quiet) and alone "
                         f"where Source 1 has nothing")
        else:
            parts.append(f"Source {s['id']} {s['type']} only where Source 1 has nothing")
    lines = ["Matrix: " + "; ".join(parts)]
    steady = ms.get("steady_source")
    for s in srcs[1:]:
        d = s.get("drift") or {}
        if not d:
            continue
        txt = f"Lineup: Source {s['id']} on Source {steady or 1}'s clock"
        if d.get("confident_pct") is not None:
            txt += f", {d['confident_pct']:.1f}% of the show checked"
        edits = [e for e in d.get("edits", []) if e["kind"] == "edit"]
        joins = [e for e in d.get("edits", []) if e["kind"] == "join"]
        if edits:
            txt += "; edits: " + ", ".join(
                f"{e['missing_s']:.1f} s missing in {'Source ' + str(s['id']) if e['side'] == 'this source' else 'Source 1'}"
                f" at {_clock(e['timeline_s'])}" for e in edits)
        if joins:
            txt += f"; {len(joins)} file join{'s' if len(joins) > 1 else ''} put back (" + \
                   ", ".join(f"{round(e['missing_s'] * 1000)} ms" for e in joins) + ")"
        lines.append(txt)
    gaps = ms.get("master_gaps") or []
    if any(gaps):
        sr = project["sample_rate"]
        lengths = [f["frames"] / sr for f in lead["files"]]
        pos, found = 0.0, []
        for k, g in enumerate(gaps):
            pos += lengths[k]
            if g:
                found.append(f"{_clock(g)} at {_clock(pos)} between its files {k + 1} and {k + 2}")
            pos += g or 0.0
        by = ms.get("master_gaps_by")
        lines.append("Source 1 gaps: " + "; ".join(found) + (f", filled by Source {by}" if by else ""))
    return lines


def ctx_sub(ctx, base, span):
    from aud_2_sbd.jobs.matrix_job import _Sub
    return _Sub(ctx, ctx.sub(base, span))
