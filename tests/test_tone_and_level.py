"""Tone match, level across a set, release EQ, pseudo-stereo, clip repair, limiter and its guard."""
import numpy as np
from scipy import signal

from aud_2_sbd import constants
from aud_2_sbd.core import (analyze_loudness, clip_repair, limiter_guard, long_term_spectrum as lts, peak_limiter,
                            pseudo_stereo, set_level, stage_release_eq, tone_match, track_shape, working_file)

SR = 44100


def _noise(seconds, seed=0, level=0.05, slope_db=-3.0):
    """Noise falling slope_db per octave, slightly different left and right."""
    rng = np.random.default_rng(seed)
    n = int(seconds * SR)
    f = np.fft.rfftfreq(n, 1 / SR)
    shape = np.maximum(f, 20) ** (slope_db / 6.0206)
    x = np.stack([np.fft.irfft(np.fft.rfft(rng.standard_normal(n)) * shape, n) for _ in range(2)], 1)
    mid = x.mean(axis=1, keepdims=True)
    x = mid + 0.3 * (x - mid)
    return (x / x.std() * level).astype(np.float32)


def _memmap(path, x):
    arr, tmp = working_file.create(path, len(x), 2)
    arr[:] = x
    return working_file.finish(arr, tmp, path)


def test_tone_match_lands_on_the_blend_and_caps_hold():
    blend = lts.measure(_noise(30, 1, slope_db=-3.0), SR)
    near = _noise(30, 2, slope_db=-3.4)
    c = tone_match.curve(lts.measure(near, SR), blend, from_lead=False)
    after = lts.measure(np.stack([signal.oaconvolve(near[:, k], lts.fir(c, SR), mode="same") for k in range(2)], 1), SR)
    band = (lts.GRID_HZ >= 250) & (lts.GRID_HZ <= 8000)
    assert np.abs(lts.centred(after) - lts.centred(blend))[band].max() < 1.0
    far = lts.measure(_noise(30, 3, slope_db=-9.0), SR)
    assert abs(tone_match.curve(far, blend, False)).max() <= constants.TONE_OTHER[1] + 1e-6
    assert abs(tone_match.curve(far, blend, True)).max() <= constants.TONE_LEAD[1] + 1e-6
    assert tone_match.single_recording({1: 1.0, 2: 0.02}) == 1 and tone_match.single_recording({1: 1.0, 2: 0.4}) is None


def test_shaping_never_steps_and_flat_plans_change_nothing(tmp_path):
    x = _memmap(tmp_path / "x.npy", _noise(30, 4))
    flat = [{"start": 0.0, "end": 15.0}, {"start": 15.0, "end": 30.0}]
    assert track_shape.nothing_to_do(flat)
    assert np.array_equal(track_shape.render(x, tmp_path / "a.npy", SR, flat), x)
    tone = np.full((SR * 30, 2), 0.1, dtype=np.float32) * np.sin(2 * np.pi * 440 * np.arange(SR * 30) / SR)[:, None]
    t = _memmap(tmp_path / "t.npy", tone.astype(np.float32))
    curve = np.full(len(lts.GRID_HZ), 6.0)
    plan = [{"start": 0.0, "end": 15.0, "gain_db": 0.0, "curve": curve}, {"start": 15.0, "end": 30.0, "gain_db": -6.0}]
    y = track_shape.render(t, tmp_path / "b.npy", SR, plan)
    env = np.abs(signal.hilbert(y[:, 0]))[SR:-SR]
    assert abs(20 * np.log10(env[5 * SR] / 0.1) - 6) < 0.2 and abs(20 * np.log10(env[-5 * SR] / 0.1) + 6) < 0.2
    assert np.abs(np.diff(20 * np.log10(env))).max() < 0.1


def test_set_level_flattens_known_steps(tmp_path):
    steps = [0.0, -9.0, 4.0, -14.0]
    parts = [_noise(12, 10 + i) * 10 ** (g / 20) for i, g in enumerate(steps)]
    x = _memmap(tmp_path / "x.npy", np.concatenate(parts))
    spans = [(12.0 * i, 12.0 * (i + 1)) for i in range(4)]
    quiet = [False, False, False, True]
    lufs = [analyze_loudness.integrated_lufs(x[int(a * SR):int(b * SR)], SR) for a, b in spans]
    assert set_level.suggested(lufs, quiet)
    plan = [{"start": a, "end": b, "gain_db": g} for (a, b), g in zip(spans, set_level.gains(lufs, quiet))]
    y = track_shape.render(x, tmp_path / "y.npy", SR, plan)
    mids = [analyze_loudness.integrated_lufs(y[int((a + 3) * SR):int((b - 3) * SR)], SR) for a, b in spans]
    assert max(mids[:3]) - min(mids[:3]) < 0.5
    assert abs(mids[3] - np.median(mids[:3]) - constants.SET_QUIET_DB) < 0.5
    g = set_level.gain_curve(spans, [p["gain_db"] for p in plan], np.arange(48 * SR) / SR)
    assert np.abs(np.diff(g)).max() < 0.1
    assert set_level.gains(lufs, quiet, [None, 1.5, None, None])[1] == 1.5


def test_release_eq_moves_toward_the_target_within_the_caps():
    x = _noise(60, 5, slope_db=-6.0)
    values = dict(stage_release_eq.SPEC.defaults(), spectrum=stage_release_eq.measure(x, SR))
    c = stage_release_eq.curve(values)
    assert c.max() <= 3.0 + 1e-6 and c.min() >= -2.5 - 1e-6 and abs(lts.at(c, 1000)) < 0.05
    want = stage_release_eq.wanted(values)
    band = (lts.GRID_HZ > 100) & (lts.GRID_HZ < 10000) & (np.abs(want) > 1)
    assert (np.sign(c[band]) == np.sign(want[band])).all()
    # a show already on the target is left alone
    flat = dict(values, spectrum=(stage_release_eq.target_db("Live rock") - 40).tolist())
    assert np.abs(stage_release_eq.curve(flat)).max() < 0.3
    assert stage_release_eq.build(dict(values, spectrum=()), SR, {}) is None


def test_pseudo_stereo_keeps_the_mono_sum():
    x = _noise(5, 6)
    mono = np.repeat(x.mean(axis=1, keepdims=True), 2, axis=1)
    assert pseudo_stereo.is_near_mono(pseudo_stereo.width(mono))
    y = pseudo_stereo.process(mono, SR)
    assert np.abs(y.mean(axis=1) - mono.mean(axis=1)).max() < 1e-6
    assert 0.05 < pseudo_stereo.width(y) < 0.2


def test_clip_repair():
    t = np.arange(SR) / SR
    sine = (0.9 * np.sin(2 * np.pi * 440 * t))[:, None].repeat(2, 1).astype(np.float32)
    top = 0.9 * 10 ** (-3 / 20)
    clipped = np.clip(sine, -top, top)
    found = clip_repair.count(clipped)
    assert found["runs"] >= 2 * 2 * 438 and found["longest"] >= 10
    fixed = clip_repair.process(clipped, clip_repair.peak(clipped))
    assert abs(20 * np.log10(np.abs(fixed[1000:-1000]).max() / 0.9)) < 0.5
    clean = _noise(5, 7)
    assert np.array_equal(clip_repair.process(clean, clip_repair.peak(clean)), clean)
    low = (0.9 * np.sin(2 * np.pi * 50 * t))[:, None].repeat(2, 1).astype(np.float32)
    assert clip_repair.count(low)["runs"] == 0


def _limit(x, block=5000):
    lim = peak_limiter.Limiter(SR)
    y = np.concatenate([x, np.zeros((lim.latency, 2), np.float32)])
    return np.concatenate([lim.process(y[i:i + block]) for i in range(0, len(y), block)])[lim.latency:]


def test_limiter_holds_the_ceiling_and_leaves_quiet_audio_alone():
    t = np.arange(2 * SR) / SR
    square = np.sign(np.sin(2 * np.pi * 443 * t))[:, None].repeat(2, 1).astype(np.float32)
    assert analyze_loudness.true_peak_db(_limit(square), sr=SR) <= -1.0
    x = _noise(3, 8, level=0.02)
    assert np.array_equal(_limit(x), x)
    loud = _noise(3, 9, level=0.4)
    assert np.array_equal(_limit(loud, 1777), _limit(loud, 40000))


def test_guard_takes_the_raise_off_the_spiky_track_only():
    calm = _noise(20, 11, level=0.05)
    spiky = _noise(20, 12, level=0.03)
    spiky[::SR // 20] = 0.9
    x = np.concatenate([calm, spiky, calm])
    env = peak_limiter.peak_envelope(x, SR)
    r = limiter_guard.brake(env, SR / limiter_guard.FACTOR, [(0, 20, 3.0), (20, 40, 6.0), (40, 60, 0.0)], 3.0, -1.0)
    assert r["gain_db"] == 3.0 and r["held_by"] is None
    assert r["track_db"][0] == 0 and r["track_db"][2] == 0 and r["track_db"][1] < 0
    # without a raise to give back, the whole release comes down
    r = limiter_guard.brake(env, SR / limiter_guard.FACTOR, [(0, 20, 0.0), (20, 40, 0.0), (40, 60, 0.0)], 3.0, -1.0)
    assert r["gain_db"] < 3.0 and r["held_by"] == 1 and all(limiter_guard.passes(v) for v in r["loads"])
