import numpy as np
import pyloudnorm as pyln

from aud_2_sbd.core import analyze_clipping, analyze_dropouts, analyze_loudness, analyze_spectrum, level_meter


def test_lufs_matches_pyloudnorm(sr, music):
    x = music(sr, 20)
    ours = analyze_loudness.integrated_lufs(x, sr)
    ref = pyln.Meter(sr).integrated_loudness(x.astype(np.float64))
    assert abs(ours - ref) < 0.1


def test_level_meter_integrated_matches(sr, music):
    x = music(sr, 15)
    m = level_meter.LevelMeter(sr)
    for i in range(0, len(x), 2048):
        m.feed(x[i:i + 2048])
    assert abs(m.integrated - analyze_loudness.integrated_lufs(x, sr)) < 0.3


def test_clipping_found(sr):
    x = np.zeros((sr, 2), dtype=np.float32)
    x[100:110] = 0.9
    x[500] = 0.5
    r = analyze_clipping.analyze(x, sr)
    assert r["clipped_samples"] >= 20


def test_dropouts_split_short_and_long(sr, music):
    x = music(sr, 30)
    x[:500] = 0
    x[sr * 5:sr * 5 + 200] = 0
    x[sr * 10:sr * 10 + 4000] = 0
    r = analyze_dropouts.analyze(x, sr, chunk=sr * 3)
    assert len(r["short"]) == 1 and len(r["long"]) == 1


def test_resonance_finder(sr):
    rng = np.random.default_rng(2)
    t = np.arange(sr * 10) / sr
    x = rng.standard_normal(len(t)) * 0.05 + 0.05 * np.sin(2 * np.pi * 400 * t)
    f, p = analyze_spectrum.ltas(np.stack([x, x], axis=1), sr)
    found = [r["hz"] for r in analyze_spectrum.resonances(f, p)]
    assert any(abs(h - 400) < 10 for h in found)
