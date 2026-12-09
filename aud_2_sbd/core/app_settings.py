"""App-wide settings in ~/.config/AUD_2_SBD/settings.json: theme, audio device, cache, Demucs."""
import json

from aud_2_sbd import constants

DEFAULTS = {
    "theme": "System",               # System, Light or Dark
    "audio_device": None,
    "cache_limit_gb": 50,
    "recent_projects": [],
    "demucs": {"mode": "bundled", "command": "demucs", "env": "", "model": "htdemucs"},
}


def load():
    data = {}
    try:
        data = json.loads(constants.SETTINGS_FILE.read_text())
    except (OSError, json.JSONDecodeError):
        pass
    out = json.loads(json.dumps(DEFAULTS))
    out.update({k: v for k, v in data.items() if k in DEFAULTS})
    if isinstance(data.get("demucs"), dict):
        out["demucs"].update(data["demucs"])
    return out


def save(settings):
    constants.CONFIG_ROOT.mkdir(parents=True, exist_ok=True)
    constants.SETTINGS_FILE.write_text(json.dumps(settings, indent=2))


def add_recent(settings, folder):
    folder = str(folder)
    recent = [p for p in settings.get("recent_projects", []) if p != folder]
    settings["recent_projects"] = [folder] + recent[:9]
