"""Measure recordings after import: the card (core/recording_card.py) and the pilot tone check. When the
19 kHz tone is there, its filter goes on by itself; the user can take it off."""
from aud_2_sbd.core import pilot_tone, project_store, recording_card, working_file
from aud_2_sbd.jobs import repair_job


def run(ctx, project_folder, project, ids=None):
    todo = [s for s in project["sources"] if s.get("files") and (s["id"] in ids if ids else not s.get("card"))]
    sr = project["sample_rate"]
    for k, src in enumerate(todo):
        ctx.status(f"Measuring Recording {src['id']}")
        x = working_file.open_read(repair_job.input_path(project_folder, project, src["id"]))
        if "pilot" not in src:
            src["pilot"] = pilot_tone.detect(x, sr)
            if src["pilot"]["found"]:
                src.setdefault("repair", {})["pilot"] = {"enabled": True}
        src["card"] = recording_card.measure(x, sr)
        src["clips"] = src["card"]["clips"]
        ctx.progress((k + 1) / len(todo))
    project_store.save(project_folder, project)
    return [s["id"] for s in todo]
