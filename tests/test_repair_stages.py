import numpy as np
from scipy import signal

from aud_2_sbd.core import (stage_azimuth, stage_channels, stage_declick, stage_declip, stage_hum, stage_noise,
                            stage_speed, stage_registry, working_file)


def values(module, **kw):
    v = module.SPEC.defaults()
    v.update(kw)
    return v


def test_channels_swap_and_mono(sr):
    x = np.zeros((1000, 2), dtype=np.float32)
    x[:, 0] = 1.0
    y = stage_channels.process(x, sr, values(stage_channels, mode="Swap L/R", dc_remove=False), {})
    assert y[500, 1] == 1.0 and y[500, 0] == 0.0
    m = stage_channels.process(x, sr, values(stage_channels, mode="Mono sum", dc_remove=False), {})
    assert np.allclose(m[:, 0], 0.5) and np.allclose(m[:, 1], 0.5)


def test_speed_ratio_and_length(tmp_path, sr):
    x = np.random.default_rng(0).standard_normal((sr * 4, 2)).astype(np.float32) * 0.1
    arr, tmp = working_file.create(tmp_path / "in.npy", len(x), 2)
    arr[:] = x
    src = working_file.finish(arr, tmp, tmp_path / "in.npy")
    v = values(stage_speed, cents=30.0)
    out = stage_speed.render(tmp_path / "in.npy", tmp_path / "out.npy", sr, v)
    assert abs(out.shape[0] - round(len(src) * 2 ** (30 / 1200))) <= 2


def test_azimuth_detects_and_fixes(sr, music):
    x = music(sr, 20)
    mono = x[:, 0]
    delayed = signal.lfilter(stage_azimuth.fractional_delay_fir(3.25, 63), 1, mono)[31:]
    stereo = np.stack([mono[:len(delayed)], delayed], axis=1).astype(np.float32)
    d = stage_azimuth.detect(stereo, sr, excerpt_s=5, excerpts=3)
    assert abs(d - 3.25) < 0.15
    fixed = stage_azimuth.process(stereo, sr, {"delay_samples": d}, {})
    assert abs(stage_azimuth.detect(fixed, sr, excerpt_s=5, excerpts=3)) < 0.15


def test_declip_reduces_clipping(sr):
    t = np.arange(sr * 2) / sr
    x = (np.sin(2 * np.pi * 220 * t) * 1.6).clip(-1, 1).astype(np.float32) * 0.9
    st = np.stack([x, x], axis=1)
    y = stage_declip.process(st, sr, values(stage_declip), {})
    flat_before = np.sum(np.abs(np.diff(st[:, 0])) < 1e-6)
    flat_after = np.sum(np.abs(np.diff(y[:, 0])) < 1e-6)
    assert flat_after < flat_before / 2


def test_dropout_fill(sr, music):
    x = music(sr, 3)
    x[sr:sr + 300] = 0.0
    runs = stage_declick.find_zero_runs(x, 10, 2000)
    assert runs == [(sr, sr + 300)]
    y = stage_declick.fill_runs(x.copy(), runs, sr)
    assert np.abs(y[sr:sr + 300]).max() > 0


def test_hum_notch(sr):
    t = np.arange(sr * 3) / sr
    hum = 0.3 * np.sin(2 * np.pi * 60 * t)
    x = np.stack([hum, hum], axis=1).astype(np.float32)
    y = stage_hum.process(x, sr, values(stage_hum, mains_hz="60", harmonics=4, q=30.0), {})
    mid = slice(sr, 2 * sr)
    drop = 20 * np.log10(np.std(x[mid, 0]) / np.std(y[mid, 0]))
    assert drop > 20


def test_noise_reduction_lowers_hiss(sr):
    rng = np.random.default_rng(1)
    hiss = (rng.standard_normal((sr * 4, 2)) * 0.02).astype(np.float32)
    y = stage_noise.process(hiss, sr, values(stage_noise, amount_pct=90.0), {"noise_clip": hiss[:sr]})
    assert np.std(y[sr:]) < 0.5 * np.std(hiss[sr:])


def test_registry_order_repair_before_live():
    ids = [m.SPEC.id for m in stage_registry.REPAIR]
    assert ids[0] == "channels" and "speed" in ids
    assert [m.SPEC.id for m in stage_registry.LIVE][-1] == "loudness"
