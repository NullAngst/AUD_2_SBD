"""Cleaning up working files, and a long export that stays small in memory."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from aud_2_sbd import constants
from aud_2_sbd.core import cache_manager

LONG_EXPORT = r"""
import json, re, sys, threading, time
from pathlib import Path
import numpy as np
from aud_2_sbd import constants
home = Path(sys.argv[1])
constants.PROJECTS_ROOT, constants.CACHE_ROOT = home / "projects", home / "cache"
from aud_2_sbd.core import project_store, split_markers, working_file
from aud_2_sbd.jobs import export_job, import_job, job_runner
peak = [0]
def own_memory():
    while True:
        peak[0] = max(peak[0], int(re.search(r"RssAnon:\s+(\d+)", Path("/proc/self/status").read_text())[1]) // 1024)
        time.sleep(0.02)
threading.Thread(target=own_memory, daemon=True).start()
sr, minutes = 44100, 20
folder = project_store.project_dir("Long")
project = project_store.new_project("Long")
project["sample_rate"] = sr
total = sr * 60 * minutes
arr, tmp = working_file.create(import_job.working_path(project_store.cache_dir(folder), 1), total, 2)
rng = np.random.default_rng(0)
piece = (rng.standard_normal((sr * 60, 2)) * 0.06).astype(np.float32)
for m in range(minutes):
    arr[m * sr * 60:(m + 1) * sr * 60] = piece * (0.5 if m % 7 == 0 else 1.0)
working_file.finish(arr, tmp, import_job.working_path(project_store.cache_dir(folder), 1))
project["sources"][0]["files"] = [{"original": "a.wav", "frames": total, "start_frame": 0, "sha256": "x"}]
for k in range(4):
    split_markers.add(project["markers"], k * 300.0, f"Song {k + 1}")
project["shape"] = {"level": True, "tone": True, "pseudo": False}
project["live"]["release_eq"] = {"enabled": True}
project_store.save(folder, project)
project["discs"]["enabled"] = True
export_job.run(job_runner.JobContext(), folder, project, {}, {"name": "Out", "full_show": False})
print(json.dumps({"peak_mb": peak[0]}))
"""


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg")
def test_long_export_stays_small(tmp_path):
    out = subprocess.run([sys.executable, "-c", LONG_EXPORT, str(tmp_path)], capture_output=True, text=True,
                         cwd=Path(__file__).resolve().parents[1], check=False)
    assert out.returncode == 0, out.stderr[-2000:]
    used = json.loads(out.stdout.strip().splitlines()[-1])
    # the app's own memory, without the working files the system keeps in its cache. Holding this show once
    # would take 400 MB on top of the 170 MB the libraries need; twice in 64-bit, well over a gigabyte
    assert used["peak_mb"] < 650, used


def test_tidy_keeps_what_plays(tmp_path):
    folder = tmp_path / "show-abc"
    (folder / "pairs").mkdir(parents=True)
    names = ["working_source1.npy", "matrix_new.npy", "matrix_old.npy", "warp_final_s1.npy", "speed_123.npy", "shaped_1.npy",
             "layer_novocal2_x.npy", "tracks_a.json", "pairs/a.json"]
    for n in names:
        (folder / n).write_bytes(b"0" * 1000)
    freed = cache_manager.tidy_blend(folder, folder / "matrix_new.npy")
    left = {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()}
    assert left == {"working_source1.npy", "matrix_new.npy", "shaped_1.npy", "tracks_a.json"} and freed == 5000


def test_sizes_and_orphans(tmp_path, monkeypatch):
    monkeypatch.setattr(constants, "CACHE_ROOT", tmp_path)
    (tmp_path / "a-1").mkdir()
    np.save(tmp_path / "a-1" / "x.npy", np.zeros(1000))
    cache_manager.remember(tmp_path / "b-2", tmp_path / "gone")
    assert [p[1] for p in cache_manager.projects()] == ["a", "b"]
    assert [p[1] for p in cache_manager.project_folder_names()] == ["b"]
    assert cache_manager.clean(tmp_path / "a-1") > 8000 and not (tmp_path / "a-1").exists()
