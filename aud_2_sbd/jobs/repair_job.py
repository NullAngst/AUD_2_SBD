"""Repair tier: run a source's enabled repair stages in order, reusing cached renders.

Owns the order of repair stages (stage_registry.REPAIR). Each render is keyed by its input's
key and its own settings, so changing one stage re-renders it and the stages after it, and
nothing before it. The chunk around the playhead renders first.
"""
from pathlib import Path

import numpy as np

from aud_2_sbd.core import project_store, render_chunks, repair_cache, stage_noise, stage_registry, working_file
from aud_2_sbd.jobs import import_job


def stage_context(module, values, src_audio, sr, app_settings):
    ctx = {"demucs": (app_settings or {}).get("demucs", {})}
    if module is stage_noise:
        s, e = float(values.get("profile_start_s", -1)), float(values.get("profile_end_s", -1))
        if 0 <= s < e:
            ctx["noise_clip"] = np.asarray(src_audio[int(s * sr):int(e * sr)], dtype=np.float32)
        else:
            ctx["noise_clip"] = stage_noise.quietest_clip(src_audio, sr)
    return ctx


def plan(project_folder, project, source_id, ai_build=None):
    """[(module, values, key, path)] for the enabled stages, plus the working file's key and path."""
    src = project_store.source(project, source_id)
    cache = project_store.cache_dir(project_folder)
    wpath = import_job.working_path(cache, source_id)
    in_key = "working:" + ",".join(f.get("sha256", "") for f in src["files"])
    steps = []
    for module in stage_registry.repair_stages(ai_build):
        values = stage_registry.values(src.get("repair"), module)
        if not values.get("enabled"):
            continue
        k = repair_cache.key(in_key, module.SPEC.id, values)
        steps.append((module, values, k, repair_cache.path(cache, module.SPEC.id, k)))
        in_key = k
    return wpath, steps


def run(ctx, project_folder, project, source_id, app_settings=None, first_frame=None, ai_build=None):
    sr = project["sample_rate"]
    wpath, steps = plan(project_folder, project, source_id, ai_build)
    if not Path(wpath).exists():
        raise FileNotFoundError("This source has no working file yet. Import it first.")
    current = Path(wpath)
    stage_paths = {"input": str(current)}
    n = max(len(steps), 1)
    for i, (module, values, k, out) in enumerate(steps):
        sub = ctx.sub(i / n, 1 / n)
        if not out.exists():
            ctx.status(f"Rendering {module.SPEC.name}")
            src = working_file.open_read(current)
            sctx = stage_context(module, values, src, sr, app_settings)
            if hasattr(module, "render"):
                module.render(current, out, sr, values, sctx, sub, first_frame)
            else:
                render_chunks.render(module.__name__, "process", current, out, sr, values, sctx, sub, first_frame)
        stage_paths[module.SPEC.id] = str(out)
        current = out
        if first_frame is not None and getattr(module.SPEC, "changes_length", False):
            from aud_2_sbd.core import stage_speed
            first_frame = int(first_frame * stage_speed.ratio(values))
    repair_cache.prune(project_store.cache_dir(project_folder),
                       [p for p in stage_paths.values()] + [str(import_job.working_path(
                           project_store.cache_dir(project_folder), s["id"])) for s in project["sources"]]
                       + _other_sources_paths(project_folder, project, source_id, ai_build))
    ctx.progress(1.0)
    return {"output": str(current), "stages": stage_paths}


def _other_sources_paths(project_folder, project, source_id, ai_build):
    keep = []
    for s in project["sources"]:
        if s["id"] == source_id:
            continue
        _, steps = plan(project_folder, project, s["id"], ai_build)
        keep += [str(p) for *_, p in steps]
    cache = project_store.cache_dir(project_folder)
    keep += [str(p) for p in Path(cache).glob("matrix_*.npy")] + [str(p) for p in Path(cache).glob("warp_*.npy")]
    return keep


def preview(project_folder, project, source_id, start_s, seconds, app_settings=None, ai_build=None):
    """Loop-region-first: run the region (plus a little context) through every enabled repair
    stage in memory, so a change is audible in seconds while the full render runs.

    start_s is on the output timeline (what the playhead shows). The speed stage stretches time,
    so the matching place in the source is earlier or later; reading the source at start_s
    directly put the preview a second off on a tape running 1.75% fast. Returns None when the
    region is outside the recording."""
    sr = project["sample_rate"]
    wpath, steps = plan(project_folder, project, source_id, ai_build)
    stretch = 1.0
    for module, values, _, _ in steps:
        if module.SPEC.id == "speed":
            from aud_2_sbd.core import stage_speed
            stretch *= stage_speed.ratio(values)
    src = working_file.open_read(wpath)
    pad = int(2.0 * sr)
    src_start = int(start_s / stretch * sr)
    a = max(0, src_start - pad)
    b = min(src.shape[0], int((start_s + seconds) / stretch * sr) + pad)
    if b - a < sr:
        return None
    x = np.asarray(src[a:b], dtype=np.float32)
    lead = src_start - a
    for module, values, _, _ in steps:
        sctx = stage_context(module, values, src, sr, app_settings)
        if module.SPEC.id == "speed":
            from aud_2_sbd.core import stage_speed
            x = stage_speed.preview(x, sr, values)
            lead = int(round(lead * stage_speed.ratio(values)))
        elif hasattr(module, "process"):
            x = render_chunks.render_in_memory(module.process, x, sr, values, sctx)
    return x[lead:]
