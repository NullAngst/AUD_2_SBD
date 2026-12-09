"""Live tier. With LSP Plugins available (CI downloads them), every LSP parameter name the wrappers
use must still exist, so an upstream rename fails here instead of silently doing nothing."""
import os

import numpy as np
import pytest
from scipy import signal

from aud_2_sbd.core import (analyze_loudness, live_chain, lsp_plugin_loader, stage_compression, stage_crowd,
                            stage_deesser, stage_loudness, stage_param_eq, stage_problem_bands, stage_reference_match,
                            stage_registry)

need_lsp = pytest.mark.skipif(not lsp_plugin_loader.available() and not os.environ.get("CI_REQUIRE_LSP"),
                              reason="LSP Plugins not installed")


@need_lsp
def test_lsp_parameter_names_exist():
    for module in (stage_problem_bands, stage_param_eq, stage_deesser, stage_compression, stage_crowd, stage_loudness):
        values = module.SPEC.defaults()
        if module is stage_param_eq:
            values["band0_type"] = "Bell"
        if module is stage_compression:
            for mode in ("Glue", "Multiband"):
                values["mode"] = mode
                assert module.build(values, 44100, {}) is not None
            continue
        assert module.build(values, 44100, {}) is not None


@need_lsp
def test_loudness_stage_respects_ceiling(sr, music):
    x = music(sr, 10) * 3.0
    v = stage_loudness.SPEC.defaults()
    proc = stage_loudness.build(v, sr, {})
    y = np.concatenate([proc.process(x[i:i + 4096]) for i in range(0, len(x), 4096)])
    assert analyze_loudness.true_peak_db(y[sr:], sr=sr) < -0.5


@need_lsp
def test_full_chain_runs(sr, music):
    live = {m.SPEC.id: {"enabled": True} for m in stage_registry.LIVE}
    chain = live_chain.build(live, sr)
    assert not chain.errors, chain.errors
    x = music(sr, 3)
    y = np.concatenate([chain.process(x[i:i + 2048]) for i in range(0, len(x), 2048)])
    assert y.shape == x.shape and np.all(np.isfinite(y))


def test_reference_fir_streaming_matches_offline(sr):
    rng = np.random.default_rng(3)
    x = rng.standard_normal((sr, 2)).astype(np.float32)
    f = np.linspace(0, sr / 2, 513)
    db = np.where(f < 200, 6.0, 0.0)
    taps = stage_reference_match.fir(f, db, sr, taps=511)
    proc = stage_reference_match.Processor(taps)
    y = np.concatenate([proc.process(x[i:i + 1000]) for i in range(0, len(x), 1000)])
    ref = np.stack([signal.lfilter(taps, 1, x[:, c]) for c in range(2)], axis=1)
    assert np.allclose(y, ref, atol=1e-4)


def test_reference_curve_points_the_right_way(sr):
    rng = np.random.default_rng(4)
    ref = rng.standard_normal((sr * 10, 2)).astype(np.float32)
    dull = signal.sosfilt(signal.butter(2, 2000, "low", fs=sr, output="sos"), ref, axis=0).astype(np.float32)
    f, db = stage_reference_match.curve(dull, ref, sr, sr, stage_reference_match.SPEC.defaults())
    assert db[np.argmin(np.abs(f - 8000))] > 3.0
