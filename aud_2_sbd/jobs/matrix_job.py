"""Matrix: place, track, confirm, then retime, warp and blend. One source at a time.

Owns the order. Sources line up to Source 1 (and to already confirmed sources where Source 1
has a gap), each confirmed before the next. The finished matrix runs on the steadiest source's
clock, so a drifting SBD tape master has its drift taken out.
"""
import hashlib
import json
from pathlib import Path

import numpy as np

from aud_2_sbd import constants
from aud_2_sbd.core import (dense_align, matrix_blend, matrix_drift_track, matrix_place, matrix_speed_sweep,
                            matrix_warp, master_gaps, project_store, source_slots, spectral_match, stage_registry,
                            stage_speed, steady_clock, stretch_class, track_edit, working_file)
from aud_2_sbd.jobs import repair_job

HOP = matrix_speed_sweep.HOP


def _speed_ratios(src):
    """How much longer each file of a source is after its Speed stage."""
    values = stage_registry.values(src.get("repair"), stage_speed)
    files = track_edit.pieces(src)
    return stage_speed.file_ratios(values, len(files)) if values.get("enabled") else [1.0] * len(files)


def source_audio(ctx, project_folder, project, source_id, app_settings, sub=None):
    # nested repair runs report status but not progress, so the matrix progress bar stays honest
    result = repair_job.run(_Sub(ctx, sub or (lambda f: None)), project_folder, project, source_id, app_settings)
    return working_file.open_read(result["output"]), result["output"]


class _Sub:
    """Narrow a job context's progress to a sub-range."""
    def __init__(self, ctx, fn):
        self._ctx, self._fn = ctx, fn

    def progress(self, f, base=0.0, span=1.0):
        self._fn(base + span * f)

    def sub(self, base, span):
        return lambda f: self._fn(base + span * f)

    def status(self, text):
        self._ctx.status(text)


def file_lengths_s(project, src):
    sr = project["sample_rate"]
    return [f["frames"] / sr * r for f, r in zip(track_edit.pieces(src), _speed_ratios(src))]


def file_envelopes(audio, lengths, sr):
    envs, pos = [], 0
    for length in lengths:
        n = int(round(length * sr))
        envs.append(matrix_speed_sweep.envelope(audio[pos:pos + n], sr))
        pos += n
    return envs


def master_runs(project):
    master = project["sources"][0]
    gaps = [g or 0.0 for g in project["matrix_settings"].get("master_gaps", [])]
    return matrix_place.master_runs(file_lengths_s(project, master), gaps)


def reference_envelope(ctx, project_folder, project, app_settings):
    """Master timeline envelope, with confirmed sources' envelopes filling where the master is silent."""
    sr = project["sample_rate"]
    master = project["sources"][0]
    audio, _ = source_audio(ctx, project_folder, project, master["id"], app_settings)
    runs = master_runs(project)
    env = matrix_place.timeline_envelope(runs, file_envelopes(audio, file_lengths_s(project, master), sr))
    for src in project["sources"][1:]:
        if not src.get("confirmed") or not src.get("runs"):
            continue
        faudio, _ = source_audio(ctx, project_folder, project, src["id"], app_settings)
        fenv = matrix_speed_sweep.envelope(faudio, sr)
        for r in src.get("runs_tracked") or src["runs"]:
            kt, kv = np.asarray(r["knots_t"]), np.asarray(r["knots_v"])
            v_idx = np.arange(int(kv[0] / HOP), int(kv[-1] / HOP))
            t_idx = (np.interp(v_idx * HOP, kv, kt) / HOP).astype(int)
            ok = (v_idx >= 0) & (t_idx < len(fenv))
            v_idx, t_idx = v_idx[ok], t_idx[ok]
            if len(v_idx) and v_idx.max() >= len(env):
                env = np.pad(env, (0, v_idx.max() - len(env) + 1))
            empty = env[v_idx] == 0
            env[v_idx[empty]] = fenv[t_idx[empty]]
    return env


def place(ctx, project_folder, project, source_id, app_settings):
    if not source_slots.can_align(project, source_id):
        raise ValueError("Line up and confirm the earlier sources first.")
    sr = project["sample_rate"]
    src = project_store.source(project, source_id)
    ctx.status("Building the master timeline")
    ref = reference_envelope(ctx, project_folder, project, app_settings)
    ctx.status(f"Placing Source {source_id}")
    audio, _ = source_audio(ctx, project_folder, project, source_id, app_settings)
    lengths = file_lengths_s(project, src)
    envs = file_envelopes(audio, lengths, sr)
    overrides = {int(k): v for k, v in (src.get("overrides") or {}).items()}
    placements = matrix_place.place_files(ref, envs, lengths, overrides)
    runs = matrix_place.join_runs(placements, lengths)
    src["placements"] = placements
    src["runs"] = runs
    src["runs_tracked"] = None
    src["drift"] = {}
    project_store.save(project_folder, project)
    ctx.progress(1.0)
    return placements


def _timeline_total(project):
    runs = [master_runs(project)] + [s.get("runs_tracked") or s.get("runs") or [] for s in project["sources"][1:]]
    return matrix_warp.timeline_frames([r for r in runs if r], project["sample_rate"], extra_s=5.0)


def reference_audio(ctx, project_folder, project, app_settings, total):
    """Master on the timeline, with confirmed sources filling where it is silent. Cached."""
    sr = project["sample_rate"]
    cache = project_store.cache_dir(project_folder)
    master = project["sources"][0]
    maudio, _ = source_audio(ctx, project_folder, project, master["id"], app_settings)
    mpath = cache / "warp_ref_master.npy"
    ref, mw_path = matrix_warp.render(maudio, master_runs(project), sr, mpath, total)
    ref = np.load(mpath, mmap_mode="r+")
    cov = np.array(np.load(mw_path, mmap_mode="r")[:, 0] > 0.5)
    for src in project["sources"][1:]:
        if not src.get("confirmed") or not (src.get("runs_tracked") or src.get("runs")):
            continue
        faudio, _ = source_audio(ctx, project_folder, project, src["id"], app_settings)
        fpath = cache / f"warp_ref_s{src['id']}.npy"
        fa, fw_path = matrix_warp.render(faudio, src.get("runs_tracked") or src["runs"], sr, fpath, total)
        fcov = np.load(fw_path, mmap_mode="r")[:, 0] > 0.5
        fill = fcov & ~cov
        for i in range(0, total, 1 << 20):
            m = fill[i:i + (1 << 20)]
            if m.any():
                block = np.asarray(ref[i:i + (1 << 20)])
                block[m] = np.asarray(fa[i:i + (1 << 20)])[m]
                ref[i:i + (1 << 20)] = block
        cov |= fcov
    ref.flush()
    return ref, cov


def track(ctx, project_folder, project, source_id, app_settings):
    """Dense alignment of a placed source (core/dense_align.py): follows drift inside files, finds
    edits and audio lost at file joins, and splits the source's runs there."""
    sr = project["sample_rate"]
    src = project_store.source(project, source_id)
    if not src.get("runs"):
        raise ValueError("Place this source first.")
    total = _timeline_total(project)
    ctx.status("Rendering the reference")
    ref, _ = reference_audio(ctx, project_folder, project, app_settings, total)
    ctx.status(f"Reading Source {source_id}")
    audio, _ = source_audio(ctx, project_folder, project, source_id, app_settings)
    ref8 = spectral_match.to_rate_chunked(ref, sr)
    mov8 = spectral_match.to_rate_chunked(audio, sr)
    lengths = file_lengths_s(project, src)
    starts = np.concatenate([[0.0], np.cumsum(lengths)[:-1]])
    ctx.status("Telling music from crowd")
    stretch = stretch_class.classify(ref8)
    ctx.status("Lining up across the whole show")
    segs, spans, cuts, rows = dense_align.align(ref8, mov8, src["runs"], mov_joins=starts[1:].tolist(),
                                                progress=ctx.sub(0.2, 0.8), stretch=stretch)
    runs = dense_align.to_runs(segs, spans, starts, lengths)
    src["runs_tracked"] = matrix_drift_track.apply_to_runs(runs, [], [], pins=src.get("pins", []))
    src["drift"] = drift_report(src["runs"], segs, spans, cuts, rows, starts, stretch)
    project_store.save(project_folder, project)
    ctx.progress(1.0)
    return src["drift"]


def drift_report(place_runs, segs, spans, cuts, rows, file_starts, stretch=None):
    """What the drift graph and the edit list show: each window's offset from the placement, the
    final map's offset, the edits and join losses found, and the crowd stretches left out."""
    def placed(t):
        for r in place_runs:
            if r["knots_t"][0] <= t <= r["knots_t"][-1]:
                return float(np.interp(t, r["knots_t"], r["knots_v"]))
        return np.nan

    good = dense_align.music_rows(rows, dense_align.REFINE_PASSES[-1][0], stretch)
    good = good[good[:, 2] >= dense_align.MIN_QUALITY] if len(good) else good
    step = max(1, len(good) // 4000)
    times = good[::step, 1]
    offs = np.array([u - placed(t) for t, u, _ in good[::step]])
    st, so = [], []
    for (t, u), (lo, hi) in zip(segs, spans):
        k = (t >= lo) & (t <= hi)
        st += list(u[k])
        so += [uu - placed(tt) for tt, uu in zip(t[k], u[k])]
    so_ms = np.array(so) * 1000
    edits = []
    for i, c in enumerate(cuts):
        t_seg, u_seg = segs[i]
        if c["kind"] == "source":
            at_t, at_u = c["at"], float(dense_align.extend(t_seg, u_seg, c["at"]))
        else:
            at_u, at_t = c["at"], float(dense_align.inverse(t_seg, u_seg, c["at"]))
        near_join = any(abs(at_t - j) < 0.5 for j in file_starts[1:])
        kind = "join" if near_join and c["skipped"] <= constants.JOIN_GAP_MAX_S else "edit"
        edits.append({"kind": kind, "side": "this source" if c["kind"] == "source" else "the timeline",
                      "source_s": round(at_t, 3), "timeline_s": round(at_u, 3),
                      "missing_s": round(c["skipped"], 3), "placed_by": c["how"]})
    fin = np.isfinite(offs)
    map_t, map_u = [], []
    for (t, u), (lo, hi) in zip(segs, spans):
        k = (t >= lo) & (t <= hi)
        step_k = max(1, int(k.sum()) // 600)
        map_t += list(np.round(t[k][::step_k], 3)) + [None]
        map_u += list(np.round(u[k][::step_k], 3)) + [None]
    return {
        "method": "spectral",
        "map_t": map_t[:-1], "map_u": map_u[:-1],
        "times": np.round(times[fin], 3).tolist(), "offsets_ms": np.round(offs[fin] * 1000, 2).tolist(),
        "scores": [1.0] * int(fin.sum()),
        "smooth_times": np.round(st, 3).tolist(), "smooth_ms": np.round(so_ms, 2).tolist(),
        "confident_pct": round(dense_align.confidence(rows, segs, spans, stretch=stretch) * 100, 1),
        "crowd": [[round(a, 1), round(b, 1)] for a, b in stretch.crowd_stretches()] if stretch else [],
        "crowd_min": round(stretch.crowd_minutes(), 1) if stretch else 0.0,
        "std_ms": None, "range_ms": [round(float(np.nanmin(so_ms)), 1), round(float(np.nanmax(so_ms)), 1)]
        if len(so_ms) else None,
        "jumps_s": [e["timeline_s"] for e in edits],
        "edits": edits,
    }


def confirm(project_folder, project, source_id):
    src = project_store.source(project, source_id)
    src["confirmed"] = True
    src.pop("needs_recheck", None)
    project_store.save(project_folder, project)


def measure_master_gaps(ctx, project_folder, project, source_id, app_settings):
    """Gaps between Source 1's files, measured by a placed later source that plays through them
    (core/master_gaps.py). Run with no gaps set and the source placed; stores the gaps and
    returns them (None where the source could not tell)."""
    master = project["sources"][0]
    src = project_store.source(project, source_id)
    if len(track_edit.pieces(master)) < 2 or not src.get("placements"):
        return []
    sr = project["sample_rate"]
    ctx.status("Checking Source 1's file joins for missing audio")
    maudio, _ = source_audio(ctx, project_folder, project, master["id"], app_settings)
    faudio, _ = source_audio(ctx, project_folder, project, source_id, app_settings)
    m8 = spectral_match.to_rate_chunked(maudio, sr)
    f8 = spectral_match.to_rate_chunked(faudio, sr)
    shas = [[f.get("sha256", "") for f in s["files"]] for s in (master, src)]
    key = master_gaps.cache_key(*shas, src["placements"], extra=[[s.get("repair"), s.get("edits")] for s in (master, src)])
    gaps = master_gaps.measure_dense(m8, file_lengths_s(project, master), f8, file_lengths_s(project, src),
                                     src["placements"], progress=ctx.progress,
                                     cache_file=project_store.cache_dir(project_folder) / f"gaps_{key}.json")
    ms = project["matrix_settings"]
    ms["master_gaps"] = [g or 0.0 for g in gaps]
    ms["master_gaps_measured"] = [g is not None for g in gaps]
    ms["master_gaps_by"] = source_id
    project_store.save(project_folder, project)
    return gaps


def place_with_gaps(ctx, project_folder, project, source_id, app_settings):
    """Place a source. The first source after Source 1 also measures Source 1's file gaps (a power
    cut, a tape flip) and places again on the corrected timeline, so audio only it has gets room.
    Gaps set by hand or by a template are kept."""
    ms = project["matrix_settings"]
    first = source_id == project["sources"][1]["id"]
    if not first or ms.get("master_gaps_locked") or len(track_edit.pieces(project["sources"][0])) < 2:
        return place(ctx, project_folder, project, source_id, app_settings)
    ms["master_gaps"] = []
    place(ctx, project_folder, project, source_id, app_settings)
    gaps = measure_master_gaps(ctx, project_folder, project, source_id, app_settings)
    if any(g for g in gaps):
        place(ctx, project_folder, project, source_id, app_settings)
    return project_store.source(project, source_id)["placements"]


def build(ctx, project_folder, project, app_settings, need_sources=False):
    """Retime everything on the steady clock, warp each source, blend. Returns paths and per-source info.
    A blend that is already there is reused; need_sources renders the warped recordings anyway (the
    Adjusted copies are made from them)."""
    sr = project["sample_rate"]
    ms = project["matrix_settings"]
    srcs = [project["sources"][0]] + [s for s in project["sources"][1:] if s.get("confirmed") and s.get("runs")]
    all_runs = [master_runs(project)] + [s.get("runs_tracked") or s["runs"] for s in srcs[1:]]
    types = [s["type"] for s in srcs]
    if ms.get("steady_override") and ms.get("steady_source") in [s["id"] for s in srcs]:
        steady = [s["id"] for s in srcs].index(ms["steady_source"])
        scores = steady_clock.steadiness(all_runs) if len(all_runs) > 1 else [None]
    elif len(all_runs) > 1:
        steady, scores = steady_clock.pick(all_runs, types)
    else:
        steady, scores = 0, [None]
    f = steady_clock.clock_function(all_runs[steady])
    final = [steady_clock.retime(runs, f) for runs in all_runs]
    final, start_shift = steady_clock.shift_to_zero(final)
    ms["steady_source"] = srcs[steady]["id"]
    ms["steadiness"] = scores
    ms["final_runs"] = final
    ms["final_sources"] = [s["id"] for s in srcs]
    ms.pop("coverage", None)
    total = matrix_warp.timeline_frames(final, sr, extra_s=1.0)

    cache = project_store.cache_dir(project_folder)
    key = hashlib.sha256(json.dumps([final, [s.get("layer") for s in srcs], ms.get("blend_modes"),
                                     ms.get("crossover"), ms.get("gap_ranges"),
                                     [repair_job.plan(project_folder, project, s["id"])[1][-1][2]
                                      if repair_job.plan(project_folder, project, s["id"])[1] else s["id"]
                                      for s in srcs]], default=str, sort_keys=True).encode()).hexdigest()[:20]
    out_path = cache / f"matrix_{key}.npy"
    blend_sources = []
    if out_path.exists() and not need_sources:
        ms["output"], ms["start_shift_s"] = str(out_path), start_shift
        project_store.save(project_folder, project)
        ctx.progress(1.0)
        return {"output": str(out_path), "sources": None, "steady_index": steady}
    for old in cache.glob("warp_ref_*"):                    # the lineup's copies; made again if it runs again
        old.unlink(missing_ok=True)
    n = len(srcs)
    for i, (s, runs) in enumerate(zip(srcs, final)):
        ctx.status(f"Warping Source {s['id']}")
        audio, _ = source_audio(ctx, project_folder, project, s["id"], app_settings)
        wpath = cache / f"warp_final_s{s['id']}.npy"
        warped, wweight = matrix_warp.render(audio, runs, sr, wpath, total,
                                             progress=ctx.sub(0.6 * i / n, 0.6 / n))
        matrix_warp.edge_fades(wpath, wweight, sr)
        blend_sources.append({"id": s["id"], "type": s["type"], "layer": s.get("layer", {}),
                              "audio": np.load(wpath, mmap_mode="r"), "weight": np.load(wweight, mmap_mode="r"),
                              "runs": runs, "warp_path": str(wpath), "weight_path": str(wweight)})
    if not out_path.exists():
        ctx.status("Matching sources to the master")
        matrix_blend.prepare(blend_sources, sr)
        ctx.status("Blending")
        matrix_blend.blend(blend_sources, sr, out_path, ms, progress=ctx.sub(0.7, 0.3))
    else:
        matrix_blend.prepare(blend_sources, sr)
    ms["output"] = str(out_path)
    ms["start_shift_s"] = start_shift
    project_store.save(project_folder, project)
    ctx.progress(1.0)
    return {"output": str(out_path), "sources": blend_sources, "steady_index": steady}


def output_path(project):
    p = project.get("matrix_settings", {}).get("output")
    return p if p and Path(p).exists() else None
