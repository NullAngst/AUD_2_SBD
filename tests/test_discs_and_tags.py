"""CD layout, cue sheets, file names, chapters, tags, artwork and a whole CD export."""
import hashlib
import re
import shutil
import subprocess

import numpy as np
import pytest
import soundfile as sf
from mutagen.flac import FLAC

from aud_2_sbd import constants
from aud_2_sbd.core import (chapter_list, cue_sheet, disc_layout, project_store, replay_gain, safe_filename, split_markers,
                            tag_writer)
from aud_2_sbd.jobs import export_job, import_job, job_runner

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg")


def _tracks(minutes, breaks=(), switches=()):
    out, at = [], 0.0
    for i, m in enumerate(minutes):
        out.append({"start": at, "end": at + m * 60, "break": i in breaks, "switch": i in switches, "title": f"Song {i + 1}"})
        at += m * 60
    return out


def test_two_discs_change_at_the_break():
    tracks = _tracks([5] * 14 + [2] + [5] * 8 + [4], breaks={14})            # 116 minutes
    assert disc_layout.plan(tracks, 4797.0) == [15]
    assert disc_layout.plan(_tracks([5] * 24, switches={13}), 4797.0) == [13]
    even = disc_layout.plan(_tracks([5] * 24), 4797.0)
    assert even == [12]
    assert disc_layout.plan(_tracks([5] * 10), 4797.0) == []
    with pytest.raises(ValueError):
        disc_layout.plan(_tracks([85]), 4797.0)
    assert disc_layout.move([12], 0, 1, 24) == [13] and disc_layout.move([1], 0, -1, 24) == [1]


def test_cuts_are_cd_frames_and_add_up():
    sr = 44100
    tracks = _tracks([0.21, 0.34, 0.123, 0.4])
    total = int(tracks[-1]["end"] * sr)
    master = np.random.default_rng(0).uniform(-0.5, 0.5, (total, 2)).astype(np.float32)
    discs = disc_layout.cut(tracks, [2], sr, total, fades=False)
    assert discs[0]["start"] == 0 and discs[0]["end"] == discs[1]["start"] and discs[1]["end"] == total
    for d in discs:
        assert all(c % 588 == 0 for c in d["cuts"])
        audio = disc_layout.DiscAudio(master, d["start"], d["end"])
        assert d["cuts"][-1] == len(audio) and len(audio) - (d["end"] - d["start"]) < 588
        whole = np.concatenate([audio[a:b] for a, b in zip(d["cuts"], d["cuts"][1:])])
        assert np.array_equal(whole[:d["end"] - d["start"]], master[d["start"]:d["end"]])
        assert not whole[d["end"] - d["start"]:].any()


def test_cue_sheets():
    text = cue_sheet.image({"artist": "Band", "album": 'The "Hall"', "date": "2001"}, "a.flac", [("One", 0), ("Two", 588 * 75 * 61)])
    assert "INDEX 01 01:01:00" in text and "TITLE \"The 'Hall'\"" in text
    assert cue_sheet.per_track({}, [("01 - A.flac", "A"), ("02 - B.flac", "B")]).count("INDEX 01 00:00:00") == 2


def test_safe_names():
    assert safe_filename.clean("5/4") == "5-4"
    assert safe_filename.clean("What? No! \"Way\" <a>: b|c*") == "What No Way a bc"
    assert safe_filename.clean("Über & über, já") == "Über and über já"
    assert safe_filename.clean("Don't") == "Dont" and safe_filename.clean("???") == "Untitled"
    assert safe_filename.clean("..hidden.") == "hidden"


def test_chapters():
    text = chapter_list.text([[("Intro/5?", 3599.6), ("Two", 200.0)], [("Three", 10.0)]])
    assert text.splitlines()[:3] == ["0:00 Intro/5?", "59:59 Two", "1:03:19 Three"]
    assert "CD2\n0:00 Three" in text


def test_placeholders_and_extra_tags():
    info = {"lead": "SBD", "layers": "AUD 95%", "coverage": "SBD 100%, AUD 95%", "date": "2001-02-03"}
    assert tag_writer.fill("{lead} over {layers}, {date}", info) == "SBD over AUD 95%, 2001-02-03"
    v = tag_writer.values({"title": "A", "extra": {"my key=": "x", "empty": " "}, "comment": "Note."})
    assert v["MY KEY"] == "x" and "EMPTY" not in v and v["COMMENT"].startswith("Note. Processed with")


def _show(home, seconds=(7, 5, 6, 8), sr=48000, name="CD show"):
    rng = np.random.default_rng(1)
    total = int(sum(seconds) * sr)
    x = rng.standard_normal((total, 2)) * 0.05
    (home / "in").mkdir(exist_ok=True)
    sf.write(home / "in" / "show.wav", x.astype(np.float32), sr, subtype="PCM_24")
    folder = project_store.project_dir(name)
    project = project_store.new_project(name)
    project["tags"].update(artist="Band", album="Live / Hall", date="2000", label="Own", catalognumber="X-1", genre="Rock")
    ctx = job_runner.JobContext()
    import_job.run(ctx, folder, project, 1, [home / "in" / "show.wav"], "join")
    at = 0.0
    for k, s in enumerate(seconds):
        split_markers.add(project["markers"], at, f"Song {k + 1}")
        at += s
    return ctx, folder, project


@needs_ffmpeg
def test_cd_export(home, monkeypatch):
    monkeypatch.setitem(constants.CD_LIMITS_S, "tiny", 15.0)
    ctx, folder, project = _show(home)
    art = home / "front.png"
    subprocess.run([shutil.which("ffmpeg"), "-v", "error", "-f", "lavfi", "-i", "color=red:s=1600x1600", "-frames:v", "1", str(art)], check=True)
    project["artwork"] = {"front": str(art), "back": "", "labels": [], "extra": []}
    project["discs"] = {"enabled": True, "limit": "tiny", "breaks": None, "fades": True, "images": True}
    project["chapters"] = True
    project["markers"][1].update(comment="{lead}", original_artist="Someone", tags={"MOOD": "loud"})
    export_job.run(ctx, folder, project, {}, {"name": "Out", "full_show": False})
    release = folder / "Out"
    cds = sorted(p.name for p in release.glob("CD*") if p.is_dir())
    assert cds == ["CD1", "CD2"]
    tracks = sorted(release.glob("CD*/*.flac"))
    assert [p.name for p in tracks] == ["01 - Song 1.flac", "02 - Song 2.flac", "01 - Song 3.flac", "02 - Song 4.flac"]
    for p in tracks:
        info = sf.info(p)
        assert info.samplerate == 44100 and info.subtype == "PCM_16" and info.frames % 588 == 0
        f = FLAC(p)
        assert f.pictures[0].type == 3 and f.pictures[0].width == 1000
        assert f["ALBUM"] == ["Live / Hall"] and f["LABEL"] == ["Own"] and f["CATALOGNUMBER"] == ["X-1"]
        if replay_gain.available():
            assert "REPLAYGAIN_TRACK_GAIN" in f and "REPLAYGAIN_ALBUM_GAIN" in f
    two = FLAC(tracks[1])
    assert two["DISCNUMBER"] == ["1"] and two["TRACKTOTAL"] == ["2"] and two["ORIGINALARTIST"] == ["Someone"] and two["MOOD"] == ["loud"]
    if replay_gain.available():
        assert len({FLAC(p)["REPLAYGAIN_ALBUM_GAIN"][0] for p in tracks}) == 1
    report = (release / "Out.txt").read_text()
    for line in (release / "Out.sha256").read_text().splitlines():
        digest, rel = line.split("  ", 1)
        assert hashlib.sha256((release / rel).read_bytes()).hexdigest() == digest
        assert "Disc images" in rel or digest in report
    for cue in list(release.glob("*.cue")) + list(release.glob("Disc images/*.cue")):
        files = re.findall(r'FILE "(.+?)" WAVE', cue.read_text())
        assert files and all((cue.parent / f).exists() for f in files)
    image = sf.info(next(release.glob("Disc images/* CD1.flac")))
    assert image.frames == sum(sf.info(p).frames for p in tracks[:2])
    assert (release / "folder.jpg").exists() and (release / "CD2" / "folder.jpg").exists() and (release / "Artwork" / "front.png").exists()
    assert "48 kHz -> 44.1 kHz (soxr VHQ)" in report and "48 kHz to 44.1 kHz" in report
    assert "Disc 1: limiter on" in report and "Verification: every file was read back" in report
    assert (release / "Live - Hall chapters.txt").read_text().startswith("0:00 Song 1\n0:07 Song 2\n")


@needs_ffmpeg
def test_one_gain_for_all_discs_and_overs_never_reach_a_file(home, monkeypatch):
    monkeypatch.setitem(constants.CD_LIMITS_S, "tiny", 15.0)
    ctx, folder, project = _show(home, (12, 12), 44100, "Two levels")
    path = import_job.working_path(project_store.cache_dir(folder), 1)
    x = np.load(path, mmap_mode="r+")
    x[12 * 44100:] *= 3.0                                   # the second half is 9.5 dB louder
    x.flush()
    project["discs"] = {"enabled": True, "limit": "tiny", "breaks": None, "fades": False, "images": False}
    export_job.run(ctx, folder, project, {}, {"name": "Out", "full_show": False})
    a, b = (sf.read(p)[0] for p in sorted((folder / "Out").glob("CD*/*.flac")))
    step = 20 * np.log10(np.sqrt(np.mean(b[:500000] ** 2)) / np.sqrt(np.mean(a[:500000] ** 2)))
    assert abs(step - 9.54) < 0.3
    project["live"]["loudness"] = {"enabled": False}
    x[1000:2000] = 1.7
    x.flush()
    export_job.run(ctx, folder, project, {}, {"name": "Raw", "splits": False, "full_show": True, "depth": 16, "discs": False})
    y = sf.read(folder / "Raw.flac")[0]
    assert np.abs(y).max() < 0.95
