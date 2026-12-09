"""Adding CD 2 to a project that has CD 1. Uses real files through ffmpeg."""
import shutil

import numpy as np
import pytest
import soundfile as sf

from aud_2_sbd.core import original_copy, project_store
from aud_2_sbd.jobs import export_job, import_job, job_runner, repair_job

SR = 44100
pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg")


def tone(path, seconds, hz):
    t = np.arange(int(seconds * SR)) / SR
    x = (0.2 * np.sin(2 * np.pi * hz * t)).astype(np.float32)
    sf.write(path, np.stack([x, x], axis=1), SR, subtype="PCM_16")
    return path


@pytest.fixture
def home(tmp_path, monkeypatch):
    from aud_2_sbd import constants
    monkeypatch.setattr(constants, "PROJECTS_ROOT", tmp_path / "projects")
    monkeypatch.setattr(constants, "CACHE_ROOT", tmp_path / "cache")
    return tmp_path


def test_cd2_as_tracks_goes_after_cd1(home):
    (home / "cd1").mkdir()
    (home / "cd2").mkdir()
    cd1 = [tone(home / "cd1" / "track01.wav", 3, 220), tone(home / "cd1" / "track02.wav", 2, 330)]
    cd2 = [tone(home / "cd2" / "track01.wav", 4, 440), tone(home / "cd2" / "track02.wav", 1, 550)]
    folder = project_store.project_dir("Two CD set")
    project = project_store.new_project("Two CD set")
    project_store.save(folder, project)
    ctx = job_runner.JobContext()
    import_job.run(ctx, folder, project, 1, cd1, "tracks")
    before = [(m["t"], m["title"]) for m in project["markers"]]
    assert import_job.next_disc(project["sources"][0]) == 2

    work = import_job.append(ctx, folder, project, 1, cd2, "tracks", disc=2)
    src = project["sources"][0]
    assert work.shape[0] == pytest.approx(10 * SR, abs=4)
    assert [f["original"] for f in src["files"]] == ["track01.wav", "track02.wav",
                                                     "Disc 2/track01.wav", "Disc 2/track02.wav"]
    assert all(original_copy.verify(f, folder) for f in src["files"])
    # CD 1's audio and markers did not move; CD 2 starts right after it
    assert [(m["t"], m["title"]) for m in project["markers"]][:2] == before
    assert [round(m["t"], 3) for m in project["markers"]] == [0.0, 3.0, 5.0, 9.0]
    seg = np.asarray(work[int(6 * SR):int(7 * SR), 0])
    assert abs(np.abs(np.fft.rfft(seg)).argmax() - 440) <= 1  # CD 2 track 1 plays at 5..9 s
    disc_of, total = export_job.disc_lookup(project)
    assert (disc_of(1.0), disc_of(4.0), disc_of(6.0), disc_of(9.5), total) == (1, 1, 2, 2, 2)
    # the source changed, so the repair cache key changes and it re-renders
    assert repair_job.plan(folder, project, 1)[0].exists()


def test_cd2_as_one_file_adds_a_disc_marker(home):
    (home / "in").mkdir()
    cd1 = tone(home / "in" / "disc1.wav", 3, 220)
    cd2 = tone(home / "in" / "disc2.wav", 2, 330)
    folder = project_store.project_dir("Joined set")
    project = project_store.new_project("Joined set")
    project_store.save(folder, project)
    ctx = job_runner.JobContext()
    import_job.run(ctx, folder, project, 1, [cd1], "join")
    import_job.append(ctx, folder, project, 1, [cd2], "join")
    assert [round(m["t"], 3) for m in project["markers"]] == [3.0]
    disc_of, total = export_job.disc_lookup(project)
    assert (disc_of(1.0), disc_of(4.0), total) == (1, 2, 2)
    reloaded = project_store.load(folder)
    assert reloaded["sources"][0]["files"][1]["original"] == "Disc 2/disc2.wav"
