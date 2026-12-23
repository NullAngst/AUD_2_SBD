"""Repairs: split, join, cut and trim, without touching the imported audio."""
import numpy as np

from aud_2_sbd.core import track_edit, working_file

SR = 1000


def _source(*seconds):
    return {"files": [{"original": f"{i}.wav", "frames": int(s * SR), "sha256": str(i)} for i, s in enumerate(seconds)]}


def _audio(path, seconds):
    x = np.random.default_rng(3).uniform(-0.5, 0.5, (int(seconds * SR), 2)).astype(np.float32)
    arr, tmp = working_file.create(path, len(x), 2)
    arr[:] = x
    return working_file.finish(arr, tmp, path)


def test_split_then_join_gives_back_the_same_samples(tmp_path):
    src = _source(30, 20)
    x = _audio(tmp_path / "w.npy", 50)
    track_edit.add(src, {"kind": "split", "at": 12.0}, SR)
    assert [p["frames"] for p in track_edit.pieces(src)] == [12000, 18000, 20000]
    track_edit.add(src, {"kind": "join", "at": 12.0}, SR)
    assert [p["frames"] for p in track_edit.pieces(src)] == [30000, 20000]
    track_edit.add(src, {"kind": "join", "at": 29.0}, SR)
    assert [p["frames"] for p in track_edit.pieces(src)] == [50000]
    y = track_edit.apply(x, tmp_path / "e.npy", src, SR)
    assert np.array_equal(x, y)


def test_cut_shortens_and_ends_at_silence(tmp_path):
    src = _source(30, 20)
    x = _audio(tmp_path / "w.npy", 50)
    track_edit.add(src, {"kind": "cut", "start": 10.0, "end": 25.0, "fade_s": 4.0}, SR)
    track_edit.add(src, {"kind": "cut", "start": 45.0, "end": 50.0, "fade_s": 2.0}, SR)
    y = track_edit.apply(x, tmp_path / "e.npy", src, SR)
    parts = track_edit.pieces(src)
    assert [p["frames"] for p in parts] == [15000, 15000] and len(y) == 30000
    assert np.array_equal(y[:6000], x[:6000]) and abs(y[9999]).max() < 1e-3
    assert np.array_equal(y[10000:12000], x[25000:27000])
    assert abs(y[-1]).max() < 1e-3
    assert track_edit.map_time(src, 30.0, SR) == 15.0 and track_edit.to_imported(src, 15.0, SR) == 30.0
    track_edit.remove(src, 1)
    track_edit.remove(src, 0)
    assert track_edit.pieces(src) == src["files"]


def test_a_later_start_fades_in(tmp_path):
    src = _source(50)
    x = _audio(tmp_path / "w.npy", 50)
    track_edit.add(src, {"kind": "cut", "start": 0.0, "end": 20.0, "fade_s": 0.0, "in_s": 4.0}, SR)
    y = track_edit.apply(x, tmp_path / "e.npy", src, SR)
    assert len(y) == 30000 and abs(y[0]).max() == 0 and np.array_equal(y[4000:], x[24000:])
    assert track_edit.report_lines(src, SR) == ["0:20 left off the start, with a 4 s fade in"]


def test_quietest_spot(tmp_path):
    x = np.random.default_rng(0).normal(0, 0.2, (40 * SR, 2)).astype(np.float32)
    x[18 * SR:21 * SR] *= 0.01
    assert abs(track_edit.quietest(x, SR, 5, 38) - 19.5) < 0.6
