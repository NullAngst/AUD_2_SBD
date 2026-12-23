import numpy as np

from aud_2_sbd.core import master_gaps, matrix_blend, matrix_speed_sweep, steady_clock


def run(v0, v1, speed=1.0, t0=0.0):
    length = (v1 - v0) / speed
    return {"files": [0], "file_lengths": [length], "knots_t": [t0, t0 + length], "knots_v": [v0, v1]}


def drifting_run(v0, length, speeds):
    """A source whose speed against the timeline changes segment by segment."""
    kt, kv = [0.0], [v0]
    seg = length / len(speeds)
    for s in speeds:
        kt.append(kt[-1] + seg)
        kv.append(kv[-1] + seg * s)
    return {"files": [0], "file_lengths": [length], "knots_t": kt, "knots_v": kv}


def test_steady_clock_rules_out_the_drifting_source():
    master = [drifting_run(0.0, 1200.0, [1.0] * 10)]
    sbd = [drifting_run(0.0, 1200.0, list(np.linspace(1.0077, 1.0102, 10)))]
    aud = [drifting_run(0.0, 1200.0, list(np.linspace(0.9971, 0.9973, 10)))]
    idx, scores = steady_clock.pick([master, sbd, aud], ["Video", "SBD", "AUD"])
    assert scores[1] == max(scores)
    assert idx in (0, 2)


def test_clock_function_monotonic():
    f = steady_clock.clock_function([run(10.0, 70.0, 1.01), run(80.0, 140.0, 1.01, t0=59.4)])
    xs = np.linspace(0, 200, 500)
    ys = f(xs)
    assert np.all(np.diff(ys) > 0)


def test_master_gap_measured(music):
    sr = 22050
    whole = music(sr, 90, seed=5)
    a, b = whole[:sr * 40], whole[sr * 47:]          # 7 s missing between the parts
    env_a = matrix_speed_sweep.envelope(a, sr)
    env_b = matrix_speed_sweep.envelope(b, sr)
    env_f = matrix_speed_sweep.envelope(whole[sr * 20:sr * 70], sr)
    gap = master_gaps.measure_gap(env_a, 40.0, env_b, env_f)
    assert gap is not None and abs(gap - 7.0) < 0.05


def test_gap_fill_takes_over_where_master_is_missing(tmp_path):
    sr = 8000
    n = sr * 20
    master = np.full((n, 2), 0.1, dtype=np.float32)
    follower = np.full((n, 2), 0.3, dtype=np.float32)
    wm = np.ones((n, 1), dtype=np.float32)
    wm[sr * 8:sr * 12] = 0
    master[sr * 8:sr * 12] = 0
    wf = np.ones((n, 1), dtype=np.float32)
    sources = [{"id": 1, "type": "SBD", "audio": master, "weight": wm, "layer": {}},
               {"id": 2, "type": "AUD", "audio": follower, "weight": wf, "layer": {"enabled": False}}]
    for s in sources:
        s["match_fir"], s["lead_gain"], s["layer_gain"], s["layer_sos"] = None, 1.0, 0.0, None
    out = matrix_blend.blend(sources, sr, tmp_path / "m.npy", {"blend_modes": ["layer", "gap_fill"]})
    assert abs(out[sr * 3, 0] - 0.1) < 1e-4          # master leads
    assert abs(out[sr * 10, 0] - 0.3) < 1e-4         # follower fills the gap
    assert np.all(np.isfinite(out))


def test_room_layer_goes_around_a_dry_front_without_seams(tmp_path, music):
    sr = 24000
    dry = music(sr, 40, seed=3)
    dry = dry.mean(axis=1) if dry.ndim == 2 else dry
    hall = np.random.default_rng(1).standard_normal((len(dry), 2)).astype(np.float32) * 0.05
    hall += np.stack([np.roll(dry, 300), np.roll(dry, 410)], axis=1) * 0.5
    front = np.stack([dry, dry], axis=1).astype(np.float32)
    full = np.ones((len(dry), 1), dtype=np.float32)

    def made(name, mode, chunk_s):
        sources = [{"id": 1, "type": "SBD", "audio": front, "weight": full, "layer": {}},
                   {"id": 2, "type": "AUD", "audio": hall, "weight": full, "layer": {"enabled": True, "mode": mode}}]
        matrix_blend.prepare(sources, sr)
        return np.array(matrix_blend.blend(sources, sr, tmp_path / name, {"blend_modes": ["layer"]}, chunk_s=chunk_s))
    out = made("room.npy", "room", 30.0)
    mid, side = out.mean(axis=1), (out[:, 0] - out[:, 1]) / 2
    assert np.std(side) > 0.05 * np.std(mid)                            # the front had no width at all
    assert np.corrcoef(mid, dry)[0, 1] > 0.95                           # and still leads
    again = made("room_small.npy", "room", 7.0)
    assert np.abs(out - again).max() < 0.02 * np.abs(out).max()         # chunk edges leave no mark
