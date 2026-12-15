"""Source-type presets that turn on what each source usually needs, plus the user's own presets.

Every value stays editable after a preset loads.
"""
import json
from pathlib import Path

from aud_2_sbd import constants
from aud_2_sbd.core import goal_controls, project_store

# What each built-in preset sets on Clean up's goal sliders. The stages those sliders own are set
# through them, so the sliders show where the preset put them instead of reading "custom".
GOALS = {
    "Cassette": {"hiss": 3.0, "air": 3.0},
    "DAT": {"boom": 2.0, "crowd": 3.0},
    "Handheld recorder": {"boom": 2.0, "harsh": 2.0, "crowd": 3.0},
    "Phone or video": {"boom": -2.0, "harsh": 2.0},
}
GOAL_STAGES = {"noise", "problem_bands", "enhance", "crowd"}

BUILT_IN = {
    "Cassette": {
        "repair": {"channels": {"enabled": True}, "speed": {"enabled": True}, "azimuth": {"enabled": True},
                   "noise": {"enabled": True, "above_hz": 4000.0, "amount_pct": 60.0, "stationary": True}},
        "live": {"rumble": {"enabled": True}, "problem_bands": {"enabled": True, "air_mode": "Lift quiet"},
                 "enhance": {"enabled": True, "exciter_amount_pct": 20.0}, "loudness": {"enabled": True}},
    },
    "DAT": {
        "repair": {"channels": {"enabled": True}, "declick": {"enabled": True, "fill_dropouts": True},
                   "declip": {"enabled": True}},
        "live": {"rumble": {"enabled": True}, "problem_bands": {"enabled": True, "bass_mode": "Tame loud"},
                 "crowd": {"enabled": True}, "loudness": {"enabled": True}},
    },
    "Handheld recorder": {
        "repair": {"channels": {"enabled": True}, "declip": {"enabled": True}},
        "live": {"rumble": {"enabled": True},
                 "problem_bands": {"enabled": True, "bass_mode": "Tame loud", "harsh_mode": "Tame loud"},
                 "crowd": {"enabled": True}, "loudness": {"enabled": True}},
    },
    "Phone or video": {
        "repair": {"channels": {"enabled": True}},
        "live": {"rumble": {"enabled": True},
                 "problem_bands": {"enabled": True, "harsh_mode": "Tame loud", "bass_mode": "Lift quiet"},
                 "compression": {"enabled": True, "mode": "Upward"}, "stereo": {"enabled": True, "mono_below_hz": 150.0},
                 "loudness": {"enabled": True}},
    },
}


def apply(project, source_id, preset):
    """Load a preset's settings into a source (repair) and the project (live)."""
    src = project_store.source(project, source_id)
    for stage, values in preset.get("repair", {}).items():
        src.setdefault("repair", {}).setdefault(stage, {}).update(values)
    if source_id == 1:
        for stage, values in preset.get("live", {}).items():
            project.setdefault("live", {}).setdefault(stage, {}).update(values)


def apply_built_in(project, source_id, name):
    """A built-in preset at project start: its other stages as they are, its goal stages through
    the goal sliders."""
    preset = BUILT_IN[name]
    rest = {tier: {k: v for k, v in preset.get(tier, {}).items() if k not in GOAL_STAGES}
            for tier in ("repair", "live")}
    apply(project, source_id, rest)
    goals = project.setdefault("goals", {})
    goals.update(GOALS.get(name, {}))
    src = project_store.source(project, source_id)
    for key, value in GOALS.get(name, {}).items():
        for (tier, stage), changes in goal_controls.stage_changes(key, value, goals).items():
            store = project.setdefault("live", {}) if tier == "live" else src.setdefault("repair", {})
            store.setdefault(stage, {}).update(changes)


def user_presets():
    folder = constants.PRESETS_DIR
    if not folder.exists():
        return {}
    out = {}
    for p in sorted(folder.glob("*.json")):
        try:
            out[p.stem] = json.loads(p.read_text())
        except (OSError, json.JSONDecodeError):
            continue
    return out


def save_user_preset(name, project, source_id):
    folder = constants.PRESETS_DIR
    folder.mkdir(parents=True, exist_ok=True)
    src = project_store.source(project, source_id)
    data = {"repair": src.get("repair", {}), "live": project.get("live", {})}
    path = Path(folder) / (project_store.safe_name(name) + ".json")
    path.write_text(json.dumps(data, indent=2))
    return path


def all_presets():
    out = dict(BUILT_IN)
    out.update({f"{k} (mine)": v for k, v in user_presets().items()})
    return out
