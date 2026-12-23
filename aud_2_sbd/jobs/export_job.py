"""Export: owns the order of export steps.

1. Bring the repair tier (or the blend) and the per-track shaping up to date.
2. Render the cleanup chain over the whole show, in float.
3. Convert to the output rate, set one gain for the whole release with the limiter as the brake, limit.
4. Write the full-show file and/or the tracks, as plain files or as CDs, with tags and artwork.
5. ReplayGain over all of them.
6. Read every file back against the master, hash it, write the .sha256 list.
7. Write the report .txt, and the chapter list if asked.
8. Matrix projects: write each non-master source to Adjusted AUD / Adjusted SBD.
"""
import time
from pathlib import Path

from aud_2_sbd import constants
from aud_2_sbd.core import (artwork, chapter_list, disc_layout, export_adjusted, export_master, export_render,
                            export_report, export_split, export_verify, info_txt, project_store, replay_gain,
                            room_layer, safe_filename, source_report, stage_registry, stage_release_eq, tag_writer,
                            track_coverage, track_edit, working_file)
from aud_2_sbd.jobs import matrix_job, repair_job, set_job, shape_job


def disc_lookup(project):
    """Disc number for a time on the output timeline: one disc per source file of the master
    (a tape side or a set). An individual-tracks import shares one disc unless names carry disc numbers."""
    sr = project["sample_rate"]
    files = track_edit.pieces(project["sources"][0])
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


def finished_audio(ctx, project_folder, project, app_settings, need_sources=False):
    """(path of the show before the cleanup chain, the blend's sources if they were rendered). The same
    audio Clean up plays."""
    sub = ctx_sub(ctx, 0.0, 0.8)
    sources = None
    if set_job.is_set(project):
        path = set_job.build(sub, project_folder, project, app_settings)["output"]
    elif project.get("matrix"):
        built = matrix_job.build(sub, project_folder, project, app_settings, need_sources=need_sources)
        path, sources = built["output"], built["sources"]
    else:
        path = repair_job.run(sub, project_folder, project, 1, app_settings)["output"]
    return shape_job.run(ctx_sub(ctx, 0.8, 0.2), project_folder, project, path), sources


def all_finished(project):
    """Every recording is a release somebody already mastered."""
    return all(s.get("finished") for s in project["sources"])


def ready_release_eq(project, src, sr):
    """Measure for the release EQ if it is on and never was, or switch it off when it does not belong."""
    live = project.setdefault("live", {})
    values = stage_registry.values(live, stage_release_eq)
    if not values.get("enabled"):
        return ""
    if all_finished(project):
        live["release_eq"]["enabled"] = False
        return "Release EQ: off, every recording is already a finished release"
    if not values.get("spectrum"):
        live["release_eq"]["spectrum"] = stage_release_eq.measure(src, sr)
    return ""


def disc_settings(project):
    return dict({"enabled": False, "limit": next(iter(constants.CD_LIMITS_S)), "breaks": None, "fades": True,
                 "images": False}, **(project.get("discs") or {}))


def disc_tracks(project, total_s):
    """The tracks as core/disc_layout.py wants them: with their breaks and where the recording changes."""
    out = []
    lead = None
    for t in shape_job.tracks(project, total_s):
        now = track_coverage.in_track(project, t["start"], t["end"])["lead"]
        out.append(dict(t, **{"break": bool(t["marker"].get("break")), "switch": lead is not None and now != lead}))
        lead = now
    return out


def disc_breaks(project, tracks):
    """The disc changes: the user's, if they still fit the tracks, else the suggested ones."""
    d = disc_settings(project)
    own = d["breaks"]
    if own is not None and all(0 < b < len(tracks) for b in own):
        return sorted(own)
    return disc_layout.plan(tracks, constants.CD_LIMITS_S.get(d["limit"], 4797.0))


def track_tags(project, tags, t, number, total, disc, discs):
    """Every tag of one track: the release's, the track's own, and what plays in it."""
    m = t["marker"]
    info = track_coverage.in_track(project, t["start"], t["end"])
    lead = next((s for s in project["sources"] if track_coverage.labels(project)[s["id"]] == info["lead"]), {})
    dates = sorted({s["show_date"] for s in project["sources"] if s.get("show_date")})
    info["date"] = lead.get("show_date") or tags.get("date") or ""
    subtitles = tags.get("disc_subtitles") or []
    extra = {k: tag_writer.fill(v, info) for k, v in {**(project.get("extra_tags") or {}), **(m.get("tags") or {})}.items()}
    note = tag_writer.fill(m.get("comment") or "", info)
    if (project.get("info") or {}).get("coverage_comment") and info["coverage"]:
        note = (note.rstrip(".") + ". " if note else "") + info["coverage"]
    return dict(tags, title=t["title"], tracknumber=number, tracktotal=total, discnumber=disc, disctotal=discs,
                discsubtitle=subtitles[disc - 1] if disc <= len(subtitles) else "", comment=note,
                originalartist=m.get("original_artist"), workingtitle=m.get("working_title"),
                recordingdate=lead.get("show_date") if len(dates) > 1 else None,
                recordingdates="; ".join(dates) if len(dates) > 1 else None, extra=extra)


def run(ctx, project_folder, project, app_settings, options):
    folder = Path(project_folder)
    sr = project["sample_rate"]
    name = safe_filename.clean(options.get("name") or "Edit")
    discs_on = bool(options.get("discs", disc_settings(project)["enabled"]))
    fmt, depth = options.get("format", "FLAC"), int(options.get("depth", 24))
    out_sr = options.get("sample_rate") or sr
    if discs_on:
        fmt, depth, out_sr = "FLAC", 16, constants.CD_RATE
    ext = ".flac" if fmt == "FLAC" else ".wav"
    split = bool(options.get("splits") or discs_on) and bool(project.get("markers"))
    if discs_on and not split:
        raise ValueError("A CD needs tracks: add splits on the Tracks page first.")
    release = folder / name
    papers = release if discs_on else folder            # where the report, sums and chapters go
    targets = [folder / f"{name}{ext}"] if options.get("full_show", True) else []
    targets += [release] if split else []
    targets += [papers / f"{name}.txt"] if options.get("write_info", True) else []
    if not options.get("overwrite"):
        clash = [str(t) for t in targets if t.exists()]
        if clash:
            raise FileExistsError("Already exists: " + ", ".join(clash))
    lost = artwork.missing(project.get("artwork"))
    if lost:
        raise FileNotFoundError("Artwork that is no longer there: " + ", ".join(lost))

    ctx.status("Bringing renders up to date")
    want_adjusted = bool(project.get("matrix") and options.get("adjusted", True) and not set_job.is_set(project))
    src_path, blend_sources = finished_audio(ctx_sub(ctx, 0.0, 0.3), project_folder, project, app_settings, want_adjusted)
    src = working_file.open_read(src_path)
    cache = project_store.cache_dir(project_folder)
    eq_note = ready_release_eq(project, src, sr)
    ctx.status("Rendering")
    show = export_render.render(src, sr, project.setdefault("live", {}), cache / "export_chain.npy",
                                progress=ctx.sub(0.3, 0.22))
    if out_sr != sr:
        ctx.status(f"Converting to {out_sr / 1000:g} kHz")
        show = export_master.convert(show, sr, out_sr, cache / "export_rate.npy", progress=ctx.sub(0.52, 0.05))
    total_s = src.shape[0] / sr
    tracks = disc_tracks(project, total_s)
    titles = [t["title"] for t in tracks]

    ctx.status("Measuring the whole release")
    loud = stage_registry.values(project["live"], stage_registry.by_id("loudness"))
    target = float(loud["target_lufs"]) if loud.get("enabled") else None
    raised = shape_job.raises(project, len(tracks))
    plan = export_master.plan(show, out_sr, target, float(loud["ceiling_db"]),
                              [(t["start"], t["end"], r) for t, r in zip(tracks, raised)], progress=ctx.sub(0.57, 0.05))
    if target is not None:
        project["live"].setdefault("loudness", {})["measured_lufs"] = round(target - plan["gain_db"], 2)
    ctx.status("Setting the level of the whole release")
    master, limiter_name = export_master.render(show, out_sr, plan, cache / "export_master.npy", progress=ctx.sub(0.62, 0.08))

    tags = {k: v for k, v in (project.get("tags") or {}).items()}
    written, records, layout = [], [], None
    disc_of, disc_total = disc_lookup(project)
    cover = None
    if split or options.get("full_show", True):
        cover = _embed_cover(project, cache)
    if options.get("full_show", True):
        ctx.status("Writing the full show")
        path = folder / f"{name}{ext}"
        export_render.write_file(master, out_sr, path, fmt, depth)
        tag_writer.write(path, dict(tags, title=tags.get("album") or name, extra=project.get("extra_tags")), cover)
        records.append({"path": path, "audio": master, "start": 0, "end": master.shape[0], "seconds": total_s,
                        "title": tags.get("album") or name, "disc": None, "track": None})
    if discs_on:
        ctx.status("Writing the discs")
        d = disc_settings(project)
        breaks = disc_breaks(project, tracks)
        over = [n for n, s in enumerate(disc_layout.lengths(tracks, breaks), start=1) if s > constants.CD_LIMITS_S.get(d["limit"], 4797.0)]
        if over:
            raise ValueError(f"CD{over[0]} is longer than {d['limit']}. Move a disc change on the Export page.")
        parts, sheets, layout = export_split.write_discs(
            master, out_sr, release, tracks, breaks, tags, lambda t, n, k, disc: track_tags(project, tags, t, n, k, disc, len(breaks) + 1),
            depth, d["fades"], d["images"], cover, progress=ctx.sub(0.7, 0.13))
        records += parts
        written += sheets
    elif split:
        ctx.status("Writing split files")
        parts = export_split.write_plain(
            master, out_sr, release, [dict(t, disc=disc_of(t["start"])) for t in tracks], fmt, depth,
            lambda t, n, k, disc: track_tags(project, tags, t, n, k, disc, disc_total), cover, progress=ctx.sub(0.7, 0.13))
        records += parts
    if split:
        _, art = artwork.place(project.get("artwork"), release, sorted({r["path"].parent for r in records if r["path"].parent.name.startswith("CD")}))
        written += art
    gain_note = ""
    if project.get("replay_gain", True) and fmt == "FLAC":
        ctx.status("Adding ReplayGain")
        gain_note = replay_gain.add([r["path"] for r in records if r["track"] is not None] or [r["path"] for r in records])

    ctx.status("Reading every file back and checking it")
    for k, r in enumerate(records):
        r["check"] = export_verify.read_back(r["path"], r["audio"], r["start"], r["end"], depth, fmt)
        r["check"]["sha256"] = export_verify.sha256(r["path"])
        ctx.progress(0.84 + 0.05 * (k + 1) / max(len(records), 1))
    sums = papers / f"{name}.sha256"
    if records:
        export_verify.write_checksums(sums, [(r["path"], r["check"]["sha256"]) for r in records], base=papers)
        written.append(sums)
    if project.get("chapters") and split:
        written.append(write_chapters(papers, tags.get("album") or name, records))
    if options.get("write_info", True):
        ctx.status("Measuring each track for the report")
        level = [export_master.describe(plan, target, export_loudness(master, out_sr), titles, limiter_name)]
        level += disc_loads(plan, layout, out_sr, total_s, master)
        notes = notes_lines(project, fmt, depth, out_sr, records, sums.name, titles, level,
                            [n for n in (eq_note, gain_note) if n], layout)
        written.append(write_info(papers / f"{name}.txt", project, tags, records, src, master, out_sr, fmt, depth, notes, layout, ctx))
    bad = [(r["path"], r["check"]["problem"]) for r in records if not r["check"]["ok"]]
    if bad:
        raise IOError("These files did not read back correctly: " +
                      "; ".join(f"{Path(p).name} ({why})" for p, why in bad))
    if want_adjusted and blend_sources:
        ctx.status("Writing adjusted sources")
        steady = project["matrix_settings"].get("steady_source")
        for s in blend_sources:
            if s["id"] == 1 and steady == 1:
                continue
            src_rec = project_store.source(project, s["id"])
            written += export_adjusted.write_source(
                folder, src_rec, s["audio"], s["weight"], s["runs"], sr, src_rec["files"], options.get("format", "FLAC"),
                int(options.get("depth", 24)), tags, match_fir=s.get("match_fir"), gain=s.get("lead_gain", 1.0))
    written = [r["path"] for r in records] + written
    project["exports"].append({"name": name, "format": options.get("format", "FLAC"), "depth": int(options.get("depth", 24)),
                               "files": [str(p) for p in written]})
    project_store.save(project_folder, project)
    for temp in ("export_chain.npy", "export_rate.npy", "export_master.npy"):
        (cache / temp).unlink(missing_ok=True)
    ctx.progress(1.0)
    return written


def _embed_cover(project, cache):
    front = (project.get("artwork") or {}).get("front")
    return artwork.cover_jpeg(front, cache / "cover.jpg") if front else None


def export_loudness(master, sr):
    from aud_2_sbd.core import analyze_loudness
    return float(analyze_loudness.integrated_lufs(master, sr))


def disc_loads(plan, layout, sr, total_s, master):
    """Per disc: its loudness and how hard the limiter worked."""
    if not layout:
        return [export_master.describe_load("Limiter", export_master.limiter_load(plan, 0.0, total_s))]
    out = []
    for d, disc in enumerate(layout, start=1):
        load = export_master.limiter_load(plan, disc["start"] / sr, disc["end"] / sr)
        out.append(export_master.describe_load(f"Disc {d}", load) +
                   f", {export_loudness(master[disc['start']:disc['end']], sr):.1f} LUFS")
    return out


def write_chapters(folder, album, records):
    discs = {}
    for r in records:
        if r["track"] is not None:
            discs.setdefault(r["disc"], []).append((r["title"], r["seconds"]))
    path = Path(folder) / f"{safe_filename.clean(album)} chapters.txt"
    path.write_text(chapter_list.text([discs[d] for d in sorted(discs)]))
    return path


def write_info(path, project, tags, records, before, after, after_sr, fmt, depth, notes, layout=None, ctx=None):
    """The report .txt (core/info_txt.py). before: the audio the cleanup chain started from (the blend or
    the repaired recording), after: the finished master; both on the output timeline."""
    sr = project["sample_rate"]
    venue = {"venue": tags.get("venue", ""), "city": tags.get("location", ""), "region": "", "date": tags.get("date", "")}
    subtitles = tags.get("disc_subtitles") or []
    discs, whole = {}, None
    for k, r in enumerate(records):
        if r["track"] is None and r["title"].endswith(" image") and layout:
            continue
        start = (r["start"] + (layout[r["disc"] - 1]["start"] if layout and r["disc"] else 0)) / after_sr
        t = {"title": r["title"], "seconds": r["seconds"], "sha256": r["check"]["sha256"]}
        t.update(export_report.levels(before, sr, after, after_sr, start, start + r["seconds"]))
        t["sources"] = track_coverage.describe(project, start, start + r["seconds"])
        if r["disc"] is None:
            whole = t
        else:
            discs.setdefault(r["disc"], []).append(t)
        if ctx:
            ctx.progress(0.9 + 0.05 * (k + 1) / max(len(records), 1))
    if discs:
        disc_list = [dict(venue, tracks=discs[d], subtitle=subtitles[d - 1] if d <= len(subtitles) else "") for d in sorted(discs)]
    elif whole:
        disc_list, whole = [dict(venue, tracks=[whole])], None
    else:
        disc_list = [dict(venue, tracks=[])]
    lineage = info_txt.lineage_line(project, fmt, depth, after_sr, tags.get("lineage", "")) \
        if project.get("info", {}).get("auto_lineage", True) else tags.get("lineage", "")
    text = info_txt.render(tags, disc_list, info_txt.format_label(fmt, depth, after_sr), lineage, notes, whole)
    Path(path).write_text(text)
    return path


def notes_lines(project, fmt, depth, sr, records, sums_name, titles, level, extra, layout):
    """The 'Key: value' lines of the report's Notes section."""
    lines = source_report.lines(project)
    if set_job.is_set(project):
        lines += list((project.get("matrix_settings") or {}).get("set_report") or [])
    elif project.get("matrix"):
        lines += matrix_lines(project)
    lines += shape_job.report_lines(project, titles)
    if project.get("info", {}).get("auto_stages", True):
        chain = []
        for src in project["sources"]:
            for m in stage_registry.repair_stages():
                v = stage_registry.values(src.get("repair"), m)
                if v.get("enabled"):
                    chain.append(f"Recording {src['id']} {info_txt.describe_stage(m.SPEC, v)}")
        for m in stage_registry.LIVE:
            v = stage_registry.values(project.get("live"), m)
            if v.get("enabled") and m.SPEC.id not in ("loudness", "release_eq"):
                chain.append(info_txt.describe_stage(m.SPEC, v))
        lines.append("Chain: " + ("; ".join(chain) if chain else "none, the audio is as recorded"))
        eq = stage_registry.values(project.get("live"), stage_release_eq)
        if eq.get("enabled"):
            lines.append(f"Release EQ: {eq['strength_pct']:g}% toward {eq['target']}: {stage_release_eq.describe(eq)}")
    lines += level + list(extra)
    native = project["sample_rate"]
    dither = ", TPDF dither" if int(depth) == 16 else ""
    rate = f"{native / 1000:g} kHz -> {sr / 1000:g} kHz (soxr VHQ), " if sr != native else f"{sr / 1000:g} kHz, "
    lines.append(f"Output: {fmt}, {rate}{depth}-bit{dither}")
    if layout:
        faded = any(d["fade_in"] or d["fade_out"] for d in layout)
        lines.append("Track edges: cut on CD frames (588 samples), gapless on each disc" +
                     (f"; {constants.DISC_FADE_OUT_S:g} s fade out and {constants.DISC_FADE_IN_S:g} s in at each disc change" if faded else ""))
    elif any(r["track"] is not None for r in records):
        lines.append("Track edges: cut at the track marks, gapless, no fades")
    if project.get("trimmed_s"):
        lines.append(f"Left off the start: {_clock(project['trimmed_s'])} of the time before the show")
    bad = [Path(r["path"]).name for r in records if not r["check"]["ok"]]
    diffs = [r["check"]["max_diff"] for r in records if r["check"].get("max_diff") is not None]
    if bad:
        lines.append("Verification: FAILED for " + ", ".join(bad) + f"; SHA-256 sums in {sums_name}")
    elif records:
        within = f" (largest difference {max(diffs):.1e}, within dither)" if diffs else ""
        lines.append(f"Verification: every file was read back in full and checked against the master{within}; "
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
            room = lay.get("mode") == "room"
            if room:
                parts.append(f"Source {s['id']} {s['type']} as the room around it ({room_layer.describe({'level_db': lay.get('room_db', constants.ROOM_LEVEL_DB)})}) and alone "
                             f"where Source 1 has nothing")
                continue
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
            txt += f", {d['confident_pct']:.1f}% of the music checked"
        if d.get("crowd_min"):
            txt += f", {d['crowd_min']:g} min of crowd noise between songs not matched (expected)"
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
        lengths = matrix_job.file_lengths_s(project, lead)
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
