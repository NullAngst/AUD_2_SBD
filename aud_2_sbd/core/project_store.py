"""Read and write project.json, and work out where a project's files go.

A project folder holds the originals, the exports and project.json. Paths stored in
project.json are relative to the project folder, so a moved folder still opens.
"""
import copy
import datetime
import hashlib
import json
from pathlib import Path

from aud_2_sbd import constants

SCHEMA_VERSION = 1


def safe_name(name):
    """Project or output names become folder/file names: drop path separators and leading dots."""
    cleaned = "".join(c for c in str(name) if c not in "/\\\0").strip().lstrip(".").strip()
    return cleaned or "Untitled"


def project_dir(name, root=None):
    return Path(root or constants.PROJECTS_ROOT) / safe_name(name)


def cache_dir(project_folder):
    key = hashlib.sha256(str(Path(project_folder).resolve()).encode()).hexdigest()[:12]
    return constants.CACHE_ROOT / f"{Path(project_folder).name}-{key}"


def new_source(source_id, source_type="AUD"):
    return {
        "id": source_id,
        "type": source_type,
        "files": [],
        "import_mode": "join",       # join or tracks
        "preset": "",
        "label": "",                 # what it is, in the user's own words; "type" is what the rules go by
        "note": "",
        "show_date": "",
        "other_show": False,         # a different performance: its songs are matched one by one
        "finished": False,           # somebody's mastered release, not a raw recording
        "edits": [],
        "repair": {},
        "confirmed": source_id == 1,
        "placements": [],
        "drift": {},
        "pins": [],
        "layer": {"level_db": constants.LAYER_LEVEL_DB, "highpass_hz": constants.LAYER_HIGHPASS_HZ,
                  "width": constants.LAYER_WIDTH, "rise_db": constants.LAYER_RISE_DB,
                  "delay_ms": constants.LAYER_DELAY_MS},
    }


def new_project(name):
    return {
        "schema": SCHEMA_VERSION,
        "name": safe_name(name),
        "created": datetime.datetime.now().isoformat(timespec="seconds"),
        "app_version": constants.APP_VERSION,
        "sample_rate": 0,
        "channels": 2,
        "matrix": False,
        "sources": [new_source(1)],
        "live": {},
        "matrix_settings": {"steady_source": None, "steady_override": False, "blend_modes": ["layer", "gap_fill"],
                            "crossover": {"points_hz": [250.0], "band_sources": [2, 1]},
                            "gap_ranges": [], "master_gaps": []},
        "markers": [],
        "splits_enabled": False,
        "tags": {"artist": "", "album": "", "date": "", "venue": "", "location": "", "source": "",
                 "lineage": "", "taper": "", "transfer": "", "notes": ""},
        "extra_tags": {},
        "artwork": {"front": "", "back": "", "labels": [], "extra": []},
        "discs": {"enabled": False, "limit": next(iter(constants.CD_LIMITS_S)), "breaks": None, "fades": True,
                  "images": False},
        "replay_gain": True,
        "chapters": False,
        "shape": {"level": False, "tone": True, "pseudo": False},
        "info": {"auto_lineage": True, "auto_stages": True, "coverage_comment": False},
        "exports": [],
        "noise_profile": None,
        "loop": None,
    }


def source_folder(project_folder, project, source_id):
    """Single-source projects keep originals at the top; matrix projects use Source N folders."""
    if project.get("matrix"):
        return Path(project_folder) / f"Source {source_id}"
    return Path(project_folder)


def save(project_folder, project):
    folder = Path(project_folder)
    folder.mkdir(parents=True, exist_ok=True)
    tmp = folder / (constants.PROJECT_FILE_NAME + ".tmp")
    tmp.write_text(json.dumps(project, indent=2, sort_keys=False))
    tmp.replace(folder / constants.PROJECT_FILE_NAME)


def load(project_folder):
    data = json.loads((Path(project_folder) / constants.PROJECT_FILE_NAME).read_text())
    base = new_project(data.get("name", Path(project_folder).name))
    for key, value in base.items():
        data.setdefault(key, copy.deepcopy(value))
    for src in data["sources"]:
        for key, value in new_source(src.get("id", 1)).items():
            src.setdefault(key, copy.deepcopy(value))
        declip = src["repair"].get("declip")
        if declip and "method" not in declip:
            declip["method"] = "Model"          # the only method there was before 1.3.0
    return data


def exists(project_folder):
    return (Path(project_folder) / constants.PROJECT_FILE_NAME).exists()


def source(project, source_id):
    for s in project["sources"]:
        if s["id"] == source_id:
            return s
    raise KeyError(source_id)
