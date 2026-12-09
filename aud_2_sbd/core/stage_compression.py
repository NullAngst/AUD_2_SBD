"""Compression: a glue compressor, optionally multiband, with an upward mode for phone AGC pumping."""
from aud_2_sbd import constants
from aud_2_sbd.core import lsp_plugin_loader
from aud_2_sbd.core.stage_spec import Param, StageSpec

SPEC = StageSpec(
    id="compression", name="Compression", tier="live",
    help="Upward mode lifts the quiet stretches a phone's automatic gain pushed down.",
    params=(
        Param("mode", "Mode", "Glue", kind="choice", choices=("Glue", "Upward", "Multiband")),
        Param("threshold_db", "Threshold", -18.0, minimum=-60.0, maximum=0.0, step=0.5, unit="dB"),
        Param("ratio", "Ratio", 2.0, minimum=1.0, maximum=20.0, step=0.1),
        Param("attack_ms", "Attack", 30.0, minimum=0.1, maximum=200.0, step=0.5, unit="ms"),
        Param("release_ms", "Release", 200.0, minimum=10.0, maximum=3000.0, step=5.0, unit="ms"),
        Param("makeup_db", "Makeup gain", 0.0, minimum=-12.0, maximum=24.0, step=0.1, unit="dB"),
        Param("mb_split_low_hz", "Multiband: low / mid", 200.0, minimum=60.0, maximum=600.0, step=5.0, unit="Hz", group="Multiband"),
        Param("mb_split_high_hz", "Multiband: mid / high", 3000.0, minimum=1000.0, maximum=10000.0, step=50.0, unit="Hz", group="Multiband"),
    ),
)


def single_values(v):
    return {
        "compression_mode": "Up" if v["mode"] == "Upward" else "Down",
        "attack_threshold_db": float(v["threshold_db"]), "ratio": float(v["ratio"]),
        "attack_time_ms": float(v["attack_ms"]), "release_time_ms": float(v["release_ms"]),
        "makeup_gain_db": float(v["makeup_db"]),
    }


def multiband_values(v):
    out = {}
    for n in range(2, 9):
        out[f"compression_band_enable_{n}"] = n in (2, 3)
    out["split_frequency_2_hz"] = float(v["mb_split_low_hz"])
    out["split_frequency_3_hz"] = float(v["mb_split_high_hz"])
    for n in (1, 2, 3):
        out[f"compressor_enable_{n}"] = True
        out[f"compression_mode_{n}"] = "Down"
        out[f"attack_threshold_{n}_db"] = float(v["threshold_db"])
        out[f"ratio_{n}"] = float(v["ratio"])
        out[f"attack_time_{n}_ms"] = float(v["attack_ms"])
        out[f"release_time_{n}_ms"] = float(v["release_ms"])
        out[f"makeup_gain_{n}_db"] = float(v["makeup_db"])
    return out


def update(proc, values, sr):
    multiband = "compression_band_enable_2" in proc.plugin.parameters
    if multiband != (values["mode"] == "Multiband"):
        return False
    lsp_plugin_loader.set_params(proc.plugin, multiband_values(values) if multiband else single_values(values))
    return True


def build(values, sr, ctx):
    if values["mode"] == "Multiband":
        plugin = lsp_plugin_loader.load(constants.LSP_MULTIBAND_COMPRESSOR)
        lsp_plugin_loader.set_params(plugin, multiband_values(values))
    else:
        plugin = lsp_plugin_loader.load(constants.LSP_COMPRESSOR)
        lsp_plugin_loader.set_params(plugin, single_values(values))
    return lsp_plugin_loader.PluginProcessor(plugin, sr)
