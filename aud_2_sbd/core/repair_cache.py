"""Cache repair renders by the hash of everything that produced them.

A render's key covers its input's key, the stage id, the stage's settings and the app
version, so a render is reused until its own settings or an earlier stage's change.
"""
import hashlib
import json
import shutil
from pathlib import Path

from aud_2_sbd import constants


def key(input_key, stage_id, settings):
    blob = json.dumps({"in": input_key, "stage": stage_id, "settings": settings,
                       "version": constants.APP_VERSION}, sort_keys=True, default=str)
    return hashlib.sha256(blob.encode()).hexdigest()


def path(cache_folder, stage_id, k):
    return Path(cache_folder) / f"{stage_id}_{k[:20]}.npy"


def has(cache_folder, stage_id, k):
    return path(cache_folder, stage_id, k).exists()


def size_bytes(cache_folder):
    folder = Path(cache_folder)
    if not folder.exists():
        return 0
    return sum(p.stat().st_size for p in folder.rglob("*") if p.is_file())


def prune(cache_folder, keep_paths):
    """Delete renders that no current chain points at."""
    keep = {Path(p).resolve() for p in keep_paths}
    folder = Path(cache_folder)
    if not folder.exists():
        return
    for p in folder.glob("*.npy"):
        if p.resolve() not in keep and not p.name.startswith("working_"):
            p.unlink(missing_ok=True)


def clear(cache_folder):
    shutil.rmtree(cache_folder, ignore_errors=True)
