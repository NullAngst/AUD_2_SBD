"""A whole export: files written, read back, hashed, and the report lists each track's hash."""
import hashlib
import shutil

import numpy as np
import pytest
import soundfile as sf

from aud_2_sbd.core import project_store, split_markers
from aud_2_sbd.jobs import export_job, import_job, job_runner
from tests.test_import_append import tone

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg")


def test_export_writes_verified_report(home):
    (home / "in").mkdir()
    wav = tone(home / "in" / "show.wav", 6, 220)
    folder = project_store.project_dir("Show")
    project = project_store.new_project("Show")
    project["tags"] = {"artist": "Band", "album": "Live at the Hall", "venue": "Hall", "date": "2000-06-01"}
    project_store.save(folder, project)
    ctx = job_runner.JobContext()
    import_job.run(ctx, folder, project, 1, [wav], "join")
    project["markers"] = []
    split_markers.add(project["markers"], 0.0, "First")
    split_markers.add(project["markers"], 2.5, "Second")
    out = export_job.run(ctx, folder, project, {}, {"name": "Show out", "format": "FLAC", "depth": 16,
                                                     "splits": True, "full_show": True})
    report = (folder / "Show out.txt").read_text()
    sums = (folder / "Show out.sha256").read_text().splitlines()
    assert len(sums) == 3
    for line in sums:
        digest, rel = line.split("  ", 1)
        path = folder / rel
        assert hashlib.sha256(path.read_bytes()).hexdigest() == digest
        assert f"SHA256: {digest}" in report
    assert "01. First - 0:02" in report and "02. Second - 0:04" in report
    assert "Verification: every file was read back in full" in report
    assert "\nChain: " in report and "\nLeveling: " in report and "LRA nan" not in report
    total = sum(sf.info(p).frames for p in out if str(p).endswith(".flac") and "Show out/" in str(p))
    assert total == sf.info(folder / "Show out.flac").frames


def test_read_back_catches_a_bad_file(tmp_path):
    from aud_2_sbd.core import export_verify
    x = (np.random.default_rng(0).standard_normal((4410, 2)) * 0.1).astype(np.float32)
    p = tmp_path / "a.flac"
    sf.write(p, x, 44100, subtype="PCM_24")
    assert export_verify.read_back(p, x, 0, len(x), 24, "FLAC")["ok"]
    y = x.copy()
    y[100] += 0.01
    assert not export_verify.read_back(p, y, 0, len(y), 24, "FLAC")["ok"]
    assert not export_verify.read_back(p, x, 0, len(x) + 10, 24, "FLAC")["ok"]
