"""The fixes for cleanup that thinned out the sound: Problem bands follows the recording's own
band levels, LSP's tilted detector is off, delta listen is latency-aligned, safer defaults."""
import os

import numpy as np
import pytest
from scipy import signal

from aud_2_sbd import constants
from aud_2_sbd.core import (analyze_bands, live_chain, lsp_plugin_loader, stage_noise, stage_problem_bands,
                            stage_registry, suggest_settings)

need_lsp = pytest.mark.skipif(not lsp_plugin_loader.available() and not os.environ.get("CI_REQUIRE_LSP"),
                              reason="LSP Plugins not installed")


def _band_db(x, y, sr, lo, hi):
    f, px = signal.welch(x.mean(axis=1), sr, nperseg=8192)
    _, py = signal.welch(y.mean(axis=1), sr, nperseg=8192)
    m = (f >= lo) & (f <= hi)
    return 10 * np.log10(py[m].mean() / px[m].mean())


def _run(chain, x, block=2048, **kw):
    return np.concatenate([chain.process(x[i:i + block], **kw) for i in range(0, len(x), block)])[:len(x)]


@need_lsp
def test_multiband_detector_is_not_tilted():
    plugin = lsp_plugin_loader.load(constants.LSP_MULTIBAND_COMPRESSOR)
    assert plugin.envelope_boost == "None"


def test_unmeasured_band_mode_does_nothing():
    v = stage_registry.values({"problem_bands": {"mud_mode": "Tame loud"}}, stage_problem_bands)
    assert stage_problem_bands.threshold_db(v, "mud") is None
    assert stage_problem_bands.lsp_values(v)["compressor_enable_3"] is False


def test_threshold_follows_measured_levels():
    v = stage_registry.values({"problem_bands": {"mud_mode": "Tame loud", "mud_typical_db": -20.0, "mud_loud_db": -15.0,
                                                 "mud_above_db": 2.0, "bass_mode": "Lift quiet",
                                                 "bass_typical_db": -30.0, "bass_loud_db": -25.0}}, stage_problem_bands)
    assert stage_problem_bands.threshold_db(v, "mud") == -13.0
    assert stage_problem_bands.threshold_db(v, "bass") == -30.0


def test_band_levels_measure_a_hot_band(sr, music):
    x = music(sr, 20)
    v = stage_registry.values({}, stage_problem_bands)
    quiet = analyze_bands.levels(x * 0.1, sr, v)
    loud = analyze_bands.levels(x, sr, v)
    for name in ("bass", "mud", "harsh"):
        assert loud[name]["loud_db"] >= loud[name]["typical_db"]
        assert abs((loud[name]["typical_db"] - quiet[name]["typical_db"]) - 20.0) < 1.0


@need_lsp
def test_tame_loud_at_default_is_gentle(sr, music):
    """The old fixed thresholds cut a loud recording's mud band by 16 dB all the time."""
    x = music(sr, 20) * 2.0
    v = stage_registry.values({}, stage_problem_bands)
    meas = analyze_bands.as_stage_values(analyze_bands.levels(x, sr, v))
    for band, lo, hi in (("bass", 50, 160), ("mud", 250, 450), ("harsh", 2500, 6000)):
        settings = {"rumble": {"enabled": False}, "loudness": {"enabled": False},
                    "problem_bands": {"enabled": True, **meas, f"{band}_mode": "Tame loud"}}
        y = _run(live_chain.build(settings, sr), x)
        assert -4.0 < _band_db(x[sr:], y[sr:], sr, lo, hi) <= 0.1, band


@need_lsp
def test_delta_listen_is_latency_aligned(sr, music):
    x = music(sr, 8) * 0.5
    chain = live_chain.build({"rumble": {"enabled": False}}, sr)     # Loudness only: a limiter with lookahead
    assert chain.latency_of("loudness") > 0
    d = _run(chain, x, delta_stage="loudness")
    ratio = 10 * np.log10(np.mean(d[sr:] ** 2) / np.mean(x[sr:] ** 2))
    assert ratio < -20.0      # a quiet input barely touches the limiter; unaligned this was about 0 dB


def test_suggestions_cap_static_band_changes():
    bands = np.array([63, 80, 100, 125, 160, 200, 250, 315, 400, 500, 1000, 2000, 4000, 8000, 16000], dtype=float)
    report = {"bands_hz": bands.tolist(), "bands_db_norm": [20.0] * 10 + [0.0] * 5,
              "band_levels_values": {"mud_typical_db": -20.0, "mud_loud_db": -15.0}}
    for s in suggest_settings.suggest(report):
        for k, v in s["changes"].items():
            if k.endswith("_offset_db"):
                assert abs(v) <= constants.SUGGEST_MAX_BAND_OFFSET_DB
        if s["stage"] == "problem_bands":
            assert s["changes"]["mud_typical_db"] == -20.0


def test_noise_reduction_defaults_target_hiss():
    v = stage_noise.SPEC.defaults()
    assert v["above_hz"] >= 3000 and v["amount_pct"] <= 50


@need_lsp
def test_graphic_eq_moves_its_band(sr, music):
    from aud_2_sbd.core import stage_graphic_eq as geq
    x = music(sr, 6) * 0.3
    flat = live_chain.build({"rumble": {"enabled": False}, "loudness": {"enabled": False},
                             "graphic_eq": {"enabled": True}}, sr)
    assert flat.stages == []          # a flat graphic EQ is not even in the chain
    settings = {"rumble": {"enabled": False}, "loudness": {"enabled": False},
                "graphic_eq": {"enabled": True, f"g_{geq.key(1000)}": 6.0}}
    chain = live_chain.build(settings, sr)
    y = _run(chain, x)
    lat = int(round(chain.latency()))
    gain = _band_db(x[sr:len(x) - lat], y[sr + lat:], sr, 900, 1100)
    assert 3.0 < gain < 7.0     # LSP's bands overlap so neighbours sum flat: one band alone peaks a bit under its fader
    assert abs(_band_db(x[sr:len(x) - lat], y[sr + lat:], sr, 100, 200)) < 1.0
