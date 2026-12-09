import numpy as np
import pytest

from aud_2_sbd.core import sync_pins, transient_snap, waveform_pyramid


def test_pyramid_matches_brute_force_at_every_zoom(tmp_path):
    rng = np.random.default_rng(0)
    audio = rng.standard_normal((300_000, 2)).astype(np.float32)
    pyr = waveform_pyramid.Pyramid.build(audio, tmp_path / "p.npz")
    mono = audio.mean(axis=1)
    for width in (0.5, 3.0, 200.0, 5000.0, 60000.0):
        edges = np.arange(1000.0, min(1000.0 + width * 40, 299_000), width)
        mins, maxs, valid = pyr.minmax(edges)
        for i in (0, len(mins) // 2, len(mins) - 1):
            a, b = int(np.floor(edges[i])), int(np.floor(edges[i + 1]))
            seg = mono[a:max(b, a + 1)]
            size = pyr.levels[0][0]
            if width >= size:
                # a coarse pixel covers the level's bins from the one its left edge falls in up to
                # the one its right edge falls in, exclusive
                bs = max(s for s, _, _ in pyr.levels if s <= width)
                lo, hi = (a // bs) * bs, max((b // bs) * bs, (a // bs + 1) * bs)
                assert mins[i] == pytest.approx(mono[lo:hi].min()) and maxs[i] == pytest.approx(mono[lo:hi].max())
            else:
                assert mins[i] == pytest.approx(seg.min()) and maxs[i] == pytest.approx(seg.max())
        assert valid.all()
    again = waveform_pyramid.Pyramid.build(audio, tmp_path / "p.npz")      # from the saved cache
    assert len(again.levels) == len(pyr.levels)


def test_pyramid_marks_outside_as_invalid():
    pyr = waveform_pyramid.Pyramid.build(np.ones((10_000, 1), np.float32))
    _, _, valid = pyr.minmax(np.array([-5000.0, -100.0, 500.0, 9_000.0, 20_000.0, 30_000.0]))
    assert valid.tolist() == [False, True, True, True, False]


def test_snap_finds_the_hit():
    sr = 44100
    rng = np.random.default_rng(1)
    x = rng.standard_normal(sr) * 0.01
    hit = int(0.5 * sr)
    x[hit:hit + 400] += rng.standard_normal(400) * np.exp(-np.arange(400) / 80)
    audio = x.astype(np.float32)[:, None]
    assert transient_snap.snap(audio, sr, 0.47) == pytest.approx(0.5, abs=0.002)
    quiet = (rng.standard_normal(sr) * 0.01).astype(np.float32)[:, None]
    assert transient_snap.snap(quiet, sr, 0.3) == 0.3        # nothing to snap to


def test_trim_cuts_the_runs():
    s = sync_pins.new_state()
    sync_pins.add_pin(s, 1, 10.0)
    sync_pins.add_pin(s, 2, 20.0)
    res = sync_pins.solve(s, 600.0, trim=(30.0, 500.0))
    r = res["runs"][0]
    assert r["knots_t"][0] == 30.0 and r["knots_t"][-1] == 500.0
    assert r["knots_v"][0] == pytest.approx(20.0)
