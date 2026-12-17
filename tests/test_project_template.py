"""Templates: a project's lineup, settings and marks carried to another copy of the same recordings."""
import json

import pytest

from aud_2_sbd.core import project_store, project_template, source_slots

SR = 44100


def make(lengths_1, lengths_2):
    p = project_store.new_project("Show")
    p["matrix"] = True
    p["sample_rate"] = SR
    p["sources"][0]["type"] = "SBD"
    source_slots.add_slot(p, "AUD")
    for src, lengths in zip(p["sources"], (lengths_1, lengths_2)):
        src["files"] = [{"original": f"t{i + 1:02d}.flac", "frames": int(round(n * SR))} for i, n in enumerate(lengths)]
    return p


def test_round_trip_keeps_maps_marks_and_settings(tmp_path):
    a = make([100.0, 50.0], [60.0, 95.0])
    ms = a["matrix_settings"]
    ms.update(master_gaps=[20.0], steady_source=1, steady_override=True, start_shift_s=0.0)
    a["sources"][1]["runs_tracked"] = [{"files": [0, 1], "knots_t": [0.0, 60.0, 155.0],
                                        "knots_v": [10.0, 71.0, 168.0]}]
    a["sources"][1]["layer"]["level_db"] = -12.0
    a["markers"] = [{"t": 0.0, "title": "Intro"}, {"t": 130.0, "title": "Song"}]
    a["live"] = {"rumble": {"enabled": True, "cutoff_hz": 30.0}}
    a["tags"] = {"artist": "Band"}
    a["exports"] = [{"name": "x", "format": "FLAC", "depth": 16}]
    path = project_template.save(a, tmp_path)
    assert path.name.startswith("Show-") and path.suffix == ".json"
    t = project_template.load(path)

    # the same recordings, but Source 1's first file and Source 2's first file are 0.5 s longer at
    # their ends (padding): every point keeps its place relative to its own file
    b = make([100.5, 50.0], [60.5, 95.0])
    problems, notes = project_template.check(t, b)
    assert not problems and len(notes) == 2
    recheck = project_template.apply(t, b)
    assert recheck == [2]
    r = b["sources"][1]["runs_tracked"][0]
    assert r["knots_t"] == pytest.approx([0.0, 60.5, 155.5])      # file 2 starts 0.5 s later
    # timeline: Source 1 file 2 now starts at 100.5 + 20 gap = 120.5, so points on it move by 0.5
    assert r["knots_v"] == pytest.approx([10.0, 71.0, 168.5])
    assert [m["t"] for m in b["markers"]] == pytest.approx([0.0, 130.5])
    assert b["sources"][1]["layer"]["level_db"] == -12.0
    assert b["live"]["rumble"]["cutoff_hz"] == 30.0 and b["tags"]["artist"] == "Band"
    assert b["matrix_settings"]["master_gaps"] == [20.0] and b["matrix_settings"]["master_gaps_locked"]
    assert b["template_export"] == {"format": "FLAC", "depth": 16}
    json.dumps(b)          # still saves


def test_exact_lengths_need_no_recheck(tmp_path):
    a = make([100.0], [90.0])
    a["sources"][1]["runs_tracked"] = [{"files": [0], "knots_t": [0.0, 90.0], "knots_v": [5.0, 95.0]}]
    t = project_template.load(project_template.save(a, tmp_path))
    b = make([100.0], [90.0])
    assert project_template.apply(t, b) == []
    assert b["sources"][1]["runs_tracked"][0]["knots_v"] == pytest.approx([5.0, 95.0])


def test_wrong_recordings_are_refused(tmp_path):
    t = project_template.load(project_template.save(make([100.0, 50.0], [90.0]), tmp_path))
    problems, _ = project_template.check(t, make([100.0], [90.0]))
    assert problems and "files" in problems[0]
    problems, _ = project_template.check(t, make([100.0, 80.0], [90.0]))
    assert problems and "length" in problems[0]
    with pytest.raises(ValueError):
        project_template.apply(t, make([100.0], [90.0]))
