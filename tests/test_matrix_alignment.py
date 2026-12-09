"""Rebuilds the field case from the build spec synthetically: a follower running 1.75% fast with a
4 ms wobble on a 35 s period plus uncorrelated room noise. The tracker must recover the speed
within 50 ppm and the offset within 1 ms."""
import numpy as np

from aud_2_sbd.core import matrix_drift_track, matrix_place, matrix_speed_sweep, matrix_warp

SR = 22050
SPEED = 1.0175
WOBBLE_S = 0.004
PERIOD_S = 35.0


def make_pair(music):
    master = music(SR, 145, seed=3)
    tau = np.arange(int(140 / SPEED * SR)) / SR
    t_master = SPEED * tau + WOBBLE_S * np.sin(2 * np.pi * tau / PERIOD_S)
    follower = np.stack([np.interp(t_master * SR, np.arange(len(master)), master[:, c]) for c in range(2)], axis=1)
    rng = np.random.default_rng(9)
    room = rng.standard_normal(follower.shape) * np.std(follower) * 0.2
    return master, (follower + room).astype(np.float32)


def test_speed_and_drift_recovered(tmp_path, music):
    master, follower = make_pair(music)
    env_m = matrix_speed_sweep.envelope(master, SR)
    env_f = matrix_speed_sweep.envelope(follower, SR)
    length = len(follower) / SR
    placements = matrix_place.place_files(env_m, [env_f], [length])
    p = placements[0]
    assert p["confident"]
    assert abs(p["speed"] - SPEED) / SPEED < 50e-6

    runs = matrix_place.join_runs(placements, [length])
    total = len(master)
    mov, w = matrix_warp.render(follower, runs, SR, tmp_path / "f.npy", total)
    cov = np.load(w, mmap_mode="r")[:, 0] > 0.5
    times, offs, scores = matrix_drift_track.track(master, mov, cov, SR)
    t, o, conf = matrix_drift_track.smooth(times, offs, scores)
    assert conf > 0.5
    runs2 = matrix_drift_track.apply_to_runs(runs, t, o)

    mov2, w2 = matrix_warp.render(follower, runs2, SR, tmp_path / "f2.npy", total)
    cov2 = np.load(w2, mmap_mode="r")[:, 0] > 0.5
    times2, offs2, scores2 = matrix_drift_track.track(master, mov2, cov2, SR)
    ok = scores2 > 0.3
    assert np.median(np.abs(offs2[ok])) < 0.001


def test_contiguous_files_join_into_one_run():
    placements = [{"start": 10.0, "end": 70.0}, {"start": 70.02, "end": 130.0}, {"start": 200.0, "end": 260.0}]
    runs = matrix_place.join_runs(placements, [60.0, 60.0, 60.0])
    assert len(runs) == 2
    assert runs[0]["files"] == [0, 1]
    assert abs(runs[0]["knots_v"][1] - 70.01) < 1e-9
    assert abs(placements[0]["gap_to_next_ms"] - 20.0) < 1e-6
