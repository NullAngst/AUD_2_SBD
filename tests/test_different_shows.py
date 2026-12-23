"""Two performances of the same songs: beat map, click lock, room layer, joins, and a whole set."""
import json
import sys

import numpy as np
import pytest
import soundfile as sf

from aud_2_sbd import constants
from aud_2_sbd.core import (beat_map, click_lock, project_store, room_layer, set_builder, set_joins, song_pair, stage_stems)
from aud_2_sbd.jobs import beat_map_job, export_job, import_job, job_runner, matrix_job, set_job

SR = 44100
rubberband = pytest.mark.skipif(beat_map.available() is None, reason="needs rubberband")


def _take(bpm, bars, seed=0, tail_s=2.0, pause_after=None, pause_s=0.0, repeat_bar=None):
    """A made-up song: a bass, chords and drums on a grid. The same seed is the same song."""
    rng = np.random.default_rng(seed)
    beat = 60.0 / bpm
    order = list(range(bars))
    if repeat_bar is not None:
        order.insert(repeat_bar, repeat_bar)
    chords = [rng.choice([0, 3, 5, 7, 8, 10], 3, replace=False) for _ in range(bars)]
    hits = [rng.random(16) for _ in range(bars)]
    n = int((len(order) * 4 * beat + pause_s + tail_s) * SR)
    x = np.zeros(n + SR)
    t = np.arange(int(0.45 * SR)) / SR
    snare = np.random.default_rng(5).standard_normal(len(t)) * np.exp(-t * 30)
    at = 0.0
    for k, bar in enumerate(order):
        if pause_after is not None and k == pause_after:
            at += pause_s
        for b in range(4):
            i = int(round((at + b * beat) * SR))
            root = 110 * 2 ** (chords[bar][0] / 12)
            x[i:i + len(t)] += 0.5 * np.sin(2 * np.pi * root * t) * np.exp(-t * 4)
            for c in chords[bar]:
                x[i:i + len(t)] += 0.15 * sum(np.sin(2 * np.pi * 220 * 2 ** (c / 12) * h * t) / h for h in (1, 2, 3)) * np.exp(-t * 5)
            if b % 2:
                x[i:i + len(t)] += 0.4 * snare
            for s in range(4):
                if hits[bar][b * 4 + s] > 0.55:
                    j = int(round((at + (b + s / 4) * beat) * SR))
                    x[j:j + 2000] += 0.2 * snare[:2000]
        at += 4 * beat
    return (x[:n] / 1.6).astype(np.float32)


def _stereo(mono, seed=0, side=0.02):
    rng = np.random.default_rng(seed + 100)
    s = rng.standard_normal(len(mono)) * side
    return np.stack([mono + s, mono - s], 1).astype(np.float32)


def test_same_click_needs_only_a_shift():
    a = _stereo(_take(120, 40, 1), 1)
    b = _stereo(np.concatenate([np.zeros(int(3.217 * SR), np.float32), _take(120, 40, 1, pause_after=20, pause_s=4.0)]), 2)
    pair = song_pair.measure(a, b, SR)
    assert pair["kind"] == "shift" and pair["coverage"] > 0.85
    shifts = [p["offset"] for p in pair["parts"]]
    assert len(shifts) == 2 and abs(shifts[0] - 3.217) < 0.003 and abs(shifts[1] - 7.217) < 0.003
    y, w = song_pair.render(pair, b, SR, len(a))
    p = pair["parts"][0]
    i0, i1, shift = int((p["start"] + 0.2) * SR), int((p["end"] - 0.2) * SR), int(round(p["offset"] * SR))
    assert np.array_equal(y[i0:i1], b[i0 + shift:i1 + shift])              # every sample is an original one
    assert song_pair.verdict(pair)[0] == "use"


@rubberband
def test_other_tempo_is_stretched_and_an_extra_bar_is_a_break():
    a = _stereo(_take(120, 40, 2), 1)
    b = _stereo(_take(123, 40, 2, repeat_bar=20), 2)
    pair = song_pair.measure(a, b, SR)
    assert pair["kind"] == "stretch" and len(pair["parts"]) == 2
    assert pair["coverage"] > 0.8 and pair["p90_ms"] < 10.0
    left, right = (np.array(p["beats"]) for p in pair["parts"])
    jump = (right[0, 1] - right[0, 0] * 120 / 123) - (left[-1, 1] - left[-1, 0] * 120 / 123)
    assert abs(jump - 4 * 60 / 123) < 0.05


def test_click_lock_refuses_another_tempo():
    a, b = _take(120, 30, 3), _take(120.6, 30, 3)
    am, bm = beat_map.to_rate(a, SR), beat_map.to_rate(b, SR)
    rows, _ = beat_map.beats(am, bm)
    locked, _ = click_lock.split(am, bm, beat_map.sections(rows))
    assert sum(k["end"] - k["start"] for k in locked) < 20


def test_room_layer():
    rng = np.random.default_rng(0)
    n = 10 * SR
    centre = rng.standard_normal(n) * 0.1
    lead = np.repeat(centre[:, None], 2, 1).astype(np.float32) + (rng.standard_normal((n, 2)) * 0.01).astype(np.float32)
    room = (rng.standard_normal((n, 2)) * 0.06 + centre[:, None] * 0.5).astype(np.float32)
    mix = room_layer.open_lead(lead, SR) + room_layer.treat(room, SR) * 0.6
    assert room_layer.width(lead)[1] > constants.DRY_LEAD_CORRELATION and room_layer.width(mix)[1] < 0.8
    add = room_layer.copies(centre, SR)
    sides = np.stack([add, -add], 1)
    assert np.abs(sides.sum(axis=1)).max() == 0.0 and np.abs(add).max() > 0.01
    # a voice in the centre of the layer goes down 16 dB, one at the side stays
    voice = (np.sin(2 * np.pi * 440 * np.arange(n) / SR) * 0.2).astype(np.float32)
    in_centre = np.stack([voice, voice], 1)
    down = room_layer.lower_centre(in_centre, in_centre)
    assert abs(20 * np.log10(np.abs(down).max() / 0.2) + 16) < 0.1
    at_side = np.stack([voice, -voice], 1)
    assert np.array_equal(room_layer.lower_centre(at_side, at_side), at_side)
    assert room_layer.steady_levels([-3.0, -9.0, None, -4.0]) == [-3.0, -5.2, -4.0, -4.0]
    assert room_layer.holes([(0, 20), (45, 60)], 0, 62) == [(20, 45)]


def test_joins(tmp_path):
    rng = np.random.default_rng(1)
    rec = {1: rng.standard_normal((60 * SR, 2)).astype(np.float32) * 0.1, 2: rng.standard_normal((60 * SR, 2)).astype(np.float32) * 0.1}
    songs = [{"lead": 1, "from": 0.0, "to": 20.0, "index": 0, "next_index": 1}, {"lead": 1, "from": 20.0, "to": 40.0, "index": 1, "next_index": 2},
             {"lead": 2, "from": 5.0, "to": 30.0, "index": 0, "next_index": 1}]
    placed, total = set_joins.layout(songs, SR)
    assert [p["fade"] for p in placed] == [0, 0, 4 * SR] and total == int(61 * SR)
    w = set_joins.SetWriter(tmp_path / "s.npy", placed, total)
    for i, p in enumerate(placed):
        w.add(i, rec[p["lead"]][p["source_frame"]:p["source_frame"] + p["frames"]])
    y = w.finish()
    assert np.array_equal(y[:36 * SR], rec[1][:36 * SR])                  # a native join is bit for bit
    level = [20 * np.log10(np.std(y[int(s * SR):int((s + 0.5) * SR)]) / 0.1) for s in np.arange(36, 40, 0.5)]
    assert max(abs(v) for v in level) < 0.5
    assert placed[2]["boundary"] == int(38 * SR)


def _project(home, takes, name="Set"):
    """takes: {source id: [(title, mono)]} as one file per song."""
    folder = project_store.project_dir(name)
    project = project_store.new_project(name)
    ctx = job_runner.JobContext()
    from aud_2_sbd.core import source_slots
    for sid, songs in takes.items():
        if sid > 1:
            source_slots.add_slot(project)
            project["matrix"] = True
            project["sources"][-1].update(other_show=True, show_date=f"2000-01-0{sid}")
    project["sources"][0]["show_date"] = "2000-01-01"
    project_store.save(folder, project)
    for sid, songs in takes.items():
        d = home / f"in{sid}"
        d.mkdir(exist_ok=True)
        paths = []
        for k, (title, x) in enumerate(songs, 1):
            paths.append(d / f"{k:02d} {title}.wav")
            sf.write(paths[-1], _stereo(x, 10 * sid + k), SR, subtype="PCM_24")
        import_job.run(ctx, folder, project, sid, paths, "tracks")
    return ctx, folder, project


@pytest.fixture
def show(home):
    one = [("Alpha", _take(120, 16, 11)), ("Beta", _take(100, 14, 12)), ("Gamma", _take(130, 18, 13))]
    two = [("Alpha", _take(120, 16, 11, tail_s=5)), ("Gamma demo", _take(130, 18, 13, tail_s=4)), ("Delta", _take(90, 10, 14))]
    return _project(home, {1: one, 2: two})


def test_a_set_from_two_shows(show):
    ctx, folder, project = show
    assert set_job.is_set(project)
    entries, _ = set_job.songs(project)
    assert [e["title"] for e in entries] == ["Alpha", "Gamma demo", "Delta", "Beta", "Gamma"]
    assert (2, "Gamma demo") in set_job.unpaired(project)
    set_builder.settings(project)["renames"] = [["Gamma demo", "Gamma"]]
    entries, _ = set_job.songs(project)
    assert [e["title"] for e in entries] == ["Alpha", "Beta", "Gamma", "Delta"]
    choices = set_builder.settings(project)["songs"]
    choices[set_builder.key("Gamma")] = {"lead": 2}
    choices[set_builder.key("Alpha")] = {"playback": True}
    out = set_job.build(ctx, folder, project, {})["output"]
    rows = {r["title"]: r for r in project["matrix_settings"]["set_songs"]}
    assert rows["Alpha"]["layers"] == [] and rows["Beta"]["join"] == "native" and rows["Gamma"]["join"] == "fade"
    assert rows["Gamma"]["lead"] == 2 and rows["Gamma"]["layers"][0]["source"] == 1 and rows["Gamma"]["layers"][0]["coverage"] > 0.7
    assert rows["Delta"]["join"] == "native"
    assert [m["title"] for m in project["markers"]] == ["Alpha", "Beta", "Gamma", "Delta"]
    first, _ = matrix_job.source_audio(ctx, folder, project, 1, {})
    n = int(rows["Beta"]["start"] * SR)
    assert np.array_equal(np.load(out, mmap_mode="r")[:n], first[:n])     # playback: one recording, untouched
    # one pair can be forgotten and measured again; the rest is kept
    maps = beat_map_job.load_maps(folder)
    assert len(maps) == 1
    beat_map_job.forget(folder, list(maps))
    set_job.build(ctx, folder, project, {}, force=True)
    assert len(beat_map_job.load_maps(folder)) == 1
    files = export_job.run(ctx, folder, project, {}, {"name": "Out", "splits": True, "full_show": False, "depth": 16})
    report = (folder / "Out.txt").read_text()
    assert "Set: put together song by song" in report and "Layers in Gamma" in report and "4 s crossfade into Gamma" in report
    from mutagen.flac import FLAC
    tags = [FLAC(p) for p in files if str(p).endswith(".flac")]
    assert tags[0]["RECORDINGDATE"] == ["2000-01-01"] and tags[2]["RECORDINGDATE"] == ["2000-01-02"]
    assert tags[0]["RECORDINGDATES"] == ["2000-01-01; 2000-01-02"]


def test_a_set_with_a_room_around_the_lead(show):
    ctx, folder, project = show
    s = set_builder.settings(project)
    s["renames"] = [["Gamma demo", "Gamma"]]
    s["mode"] = "room"
    s["songs"] = {set_builder.key("Delta"): {"skip": True}}
    set_job.build(ctx, folder, project, {})
    rows = {r["title"]: r for r in project["matrix_settings"]["set_songs"]}
    assert set(rows) == {"Alpha", "Beta", "Gamma"}
    assert rows["Alpha"]["corr"][1] < rows["Alpha"]["corr"][0]
    assert any(line.startswith("Room: ") and "two voices" in line for line in project["matrix_settings"]["set_report"])


def test_pair_maps_are_plain_json(show):
    ctx, folder, project = show
    set_job.measure(ctx, folder, project, {})
    json.dumps(beat_map_job.load_maps(folder))


def test_a_template_from_late_copies_rebuilds_on_the_originals(home):
    """The set is worked out on copies that start 25 ms late in one recording, then applied to the originals."""
    from aud_2_sbd.core import project_template
    from aud_2_sbd.jobs import template_job
    late = np.zeros(int(0.025 * SR), np.float32)
    one = [("Alpha", _take(120, 20, 21)), ("Beta", _take(100, 16, 22))]
    two = [("Alpha", _take(120, 20, 21, tail_s=4)), ("Beta", _take(102, 16, 22))]
    ctx, folder, project = _project(home, {1: one, 2: [(t, np.concatenate([late, x])) for t, x in two]}, "Copies")
    set_builder.settings(project)["songs"] = {set_builder.key("Beta"): {"lead": 2}}
    project["extra_tags"] = {"MOOD": "x"}
    set_job.build(ctx, folder, project, {})
    path = template_job.export(folder, project, home)
    before = beat_map_job.load_maps(folder)
    ctx, folder, fresh = _project(home, {1: one, 2: two}, "Originals")
    for s in fresh["sources"]:
        s["other_show"] = False
    template, problems, _ = template_job.preview(path, fresh)
    assert not problems and template["version"] == project_template.VERSION
    template_job.apply(ctx, folder, fresh, template, {})
    after = beat_map_job.load_maps(folder)
    assert set(after) == set(before) and fresh["extra_tags"] == {"MOOD": "x"}
    rows = {r["title"]: r for r in fresh["matrix_settings"]["set_songs"]}
    assert rows["Beta"]["lead"] == 2
    pair = after["alpha|1|2"]
    assert pair["kind"] == before["alpha|1|2"]["kind"] == "shift"
    # the originals of both nights start on the grid, so the right shift is a whole number of beats: 0
    assert abs(pair["parts"][0]["offset"] + pair["b_from"]) < 0.005
    assert abs(before["alpha|1|2"]["parts"][0]["offset"] + before["alpha|1|2"]["b_from"] - 0.025) < 0.005


FAKE_DEMUCS = '''
import sys
from pathlib import Path
import numpy as np, soundfile as sf, soxr
args = sys.argv[1:]
x, sr = sf.read(args[-1], dtype="float32", always_2d=True)
y = soxr.resample(x, sr, 44100)                                  # Demucs answers at its own rate
out = Path(args[args.index("-o") + 1]) / args[args.index("-n") + 1] / Path(args[-1]).stem
out.mkdir(parents=True)
for stem in ("drums", "bass", "other", "vocals"):
    sf.write(out / f"{stem}.wav", y if stem == "vocals" else y * 0, 44100, subtype="FLOAT")
'''


def test_singer_turned_down_through_demucs(tmp_path, monkeypatch):
    """Both ways to Demucs, with a stand-in that calls everything the vocal."""
    sr, n = 48000, 48000 * 30
    voice = (np.sin(2 * np.pi * 440 * np.arange(n) / sr) * 0.2).astype(np.float32)
    np.save(tmp_path / "in.npy", np.stack([voice, voice], 1))
    (tmp_path / "fake.py").write_text(FAKE_DEMUCS)
    cfg = {"mode": "external", "command": f"{sys.executable} {tmp_path / 'fake.py'}"}
    stage_stems.lower_centre_vocal(tmp_path / "in.npy", tmp_path / "out.npy", sr, cfg)
    down = np.load(tmp_path / "out.npy")
    middle = slice(sr, n - sr)
    assert down.shape == (n, 2) and abs(20 * np.log10(np.abs(down[middle]).max() / 0.2) - constants.ROOM_VOCAL_DB) < 0.3
    monkeypatch.setattr(stage_stems, "_separate", lambda block, rate, name: ({"vocals": np.asarray(block).T}, rate))
    block = np.stack([voice, voice], 1)[:sr * 5]
    inside = stage_stems.process_centre_vocal(block, sr, {}, {})
    assert abs(20 * np.log10(np.abs(inside).max() / 0.2) - constants.ROOM_VOCAL_DB) < 0.3
