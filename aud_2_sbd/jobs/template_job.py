"""Templates (core/project_template.py): write one, check one against the open project, apply it.

Applying owns the order: check, apply the settings and maps, save, line up again any recording
whose files differ in length from the template's (starting from the template's maps), then build
the blend, or the set, so the project is ready for Clean up.
"""
from aud_2_sbd.core import project_store, project_template
from aud_2_sbd.jobs import beat_map_job, lineup_job, matrix_job, set_job


def export(project_folder, project, folder):
    return project_template.save(project, folder, pairs=beat_map_job.load_maps(project_folder))


def preview(path, project):
    """(template, problems, notes) without changing anything."""
    template = project_template.load(path)
    problems, notes = project_template.check(template, project)
    return template, problems, notes


def apply(ctx, project_folder, project, template, app_settings):
    recheck = project_template.apply(template, project)
    project_store.save(project_folder, project)
    out = {"rechecked": recheck, "output": None}
    if not project.get("matrix"):
        ctx.progress(1.0)
        return out
    if set_job.is_set(project):
        beat_map_job.save_maps(project_folder, {k: dict(p, signature="", template=True) for k, p in (template.get("pairs") or {}).items()})
        project["matrix_settings"].pop("stale", None)
        out["output"] = set_job.build(ctx, project_folder, project, app_settings)["output"]
        return out
    for k, sid in enumerate(recheck):
        src = project_store.source(project, sid)
        src["runs"] = src.get("runs_tracked") or src.get("runs")
        ctx.status(f"Checking the lineup of Recording {sid}")
        lineup_job.auto_drift(ctx, project_folder, project, sid, app_settings)
        matrix_job.confirm(project_folder, project, sid)
    ctx.status("Building the blend")
    project["matrix_settings"].pop("stale", None)
    out["output"] = matrix_job.build(ctx, project_folder, project, app_settings)["output"]
    project_store.save(project_folder, project)
    return out
