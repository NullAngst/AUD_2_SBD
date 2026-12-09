"""De-esser on LSP's deesser: tames vocal "s" and cymbal splash."""
from aud_2_sbd import constants
from aud_2_sbd.core import lsp_plugin_loader
from aud_2_sbd.core.stage_spec import Param, StageSpec

SPEC = StageSpec(
    id="deesser", name="De-esser", tier="live",
    params=(
        Param("threshold_db", "Threshold", -24.0, minimum=-60.0, maximum=0.0, step=0.5, unit="dB"),
        Param("ratio", "Ratio", 4.0, minimum=1.0, maximum=20.0, step=0.1),
        Param("detect_hz", "Detect above", 5000.0, minimum=2000.0, maximum=12000.0, step=100.0, unit="Hz"),
        Param("attack_ms", "Attack", 2.0, minimum=0.1, maximum=50.0, step=0.1, unit="ms"),
        Param("release_ms", "Release", 40.0, minimum=5.0, maximum=500.0, step=1.0, unit="ms"),
        Param("listen", "Listen to detector", False, kind="bool"),
    ),
)


def lsp_values(v):
    return {
        "threshold_db": float(v["threshold_db"]), "ratio": float(v["ratio"]),
        # the plugin's crossover only goes to 4 kHz; the sidechain high-pass does the real targeting
        "split_frequency_hz": min(max(float(v["detect_hz"]), 500.0), 4000.0),
        "high_pass_filter_frequency_hz": float(v["detect_hz"]),
        "attack_time_ms": float(v["attack_ms"]), "release_time_ms": float(v["release_ms"]),
        "sidechain_listen": bool(v["listen"]), "peak_filter_1_on": False,
    }


def update(proc, values, sr):
    lsp_plugin_loader.set_params(proc.plugin, lsp_values(values))
    return True


def build(values, sr, ctx):
    plugin = lsp_plugin_loader.load(constants.LSP_DEESSER)
    lsp_plugin_loader.set_params(plugin, lsp_values(values))
    return lsp_plugin_loader.PluginProcessor(plugin, sr)
