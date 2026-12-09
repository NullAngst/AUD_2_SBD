import numpy as np
import pytest

from aud_2_sbd.core import lane_mix, run_map

SR = 8000


def test_lined_up_lanes_add_up_in_phase():
    t = np.arange(SR * 10) / SR
    master = np.stack([np.sin(2 * np.pi * 50 * t)] * 2, axis=1).astype(np.float32)
    # source 2 starts 2 s into the show and runs 1% fast
    tau = np.arange(int(SR * 7.5)) / SR
    src = np.stack([np.sin(2 * np.pi * 50 * (2 + 1.01 * tau))] * 2, axis=1).astype(np.float32)
    runs = [{"knots_t": [0.0, 7.5], "knots_v": [2.0, 2.0 + 7.5 * 1.01]}]
    mix = lane_mix.LaneMix(SR, len(master))
    mix.add(master, None, 0.5)
    mix.add(src, runs, 0.5)
    y = mix[SR * 4:SR * 5]
    ref = master[SR * 4:SR * 5]
    assert np.max(np.abs(y - ref)) < 0.01          # in phase, so the half-level sum is the master
    mix.set_gains([1.0, 0.0])
    assert np.allclose(mix[0:SR], master[0:SR])


def test_run_map_round_trip():
    runs = [{"knots_t": [0.0, 100.0], "knots_v": [5.0, 106.0]}, {"knots_t": [100.0, 200.0], "knots_v": [140.0, 241.0]}]
    t = np.array([10.0, 150.0])
    v = run_map.to_timeline(runs, t)
    assert np.allclose(run_map.to_source(runs, v), t)
    assert np.isnan(run_map.to_source(runs, np.array([120.0])))[0]     # the gap between runs
    assert run_map.end_time(runs, 200.0) == pytest.approx(241.0)
