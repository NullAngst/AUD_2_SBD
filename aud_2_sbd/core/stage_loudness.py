"""Loudness: gain to a LUFS target, then LSP's limiter in true-peak mode at the ceiling.

The gain comes from measuring the chain's output (Measure, and again at export, which
measures in a first pass and applies in a second). pedalboard's own Limiter must not be used
anywhere: it adds about 5 dB of hidden gain on top of limiting.
"""
import numpy as np

from aud_2_sbd import constants
from aud_2_sbd.core import lsp_plugin_loader
from aud_2_sbd.core.stage_spec import Param, StageSpec

SPEC = StageSpec(
    id="loudness", name="Loudness", tier="live", enabled_by_default=True,
    params=(
        Param("target_lufs", "Target", constants.LOUDNESS_TARGET_LUFS, minimum=constants.LOUDNESS_RANGE_LUFS[0],
              maximum=constants.LOUDNESS_RANGE_LUFS[1], step=0.5, unit="LUFS"),
        Param("ceiling_db", "True-peak ceiling", constants.TRUE_PEAK_CEILING_DB, minimum=constants.TRUE_PEAK_RANGE_DB[0],
              maximum=constants.TRUE_PEAK_RANGE_DB[1], step=0.1, unit="dBTP"),
        Param("measured_lufs", "Measured (before gain)", 0.0, minimum=-70.0, maximum=0.0, step=0.1, unit="LUFS",
              help="Filled in by Measure and by export. 0 means not measured yet."),
    ),
    actions=(("measure", "Measure"),),
)


def gain_db(values):
    m = float(values.get("measured_lufs", 0.0))
    if m == 0.0 or not np.isfinite(m):
        return 0.0
    return float(values["target_lufs"]) - m


class Processor:
    def __init__(self, v, sr):
        self.gain = np.float32(10 ** (gain_db(v) / 20))
        plugin = lsp_plugin_loader.load(constants.LSP_LIMITER)
        lsp_plugin_loader.set_params(plugin, {
            "threshold_db": float(v["ceiling_db"]), "gain_boost": False, "oversampling": "True Peak/24 bit",
            "lookahead_ms": 5.0, "automatic_level_regulation": True,
        })
        self.limiter = lsp_plugin_loader.PluginProcessor(plugin, sr)

    def process(self, block):
        return self.limiter.process(np.asarray(block, dtype=np.float32) * self.gain)

    def reset(self):
        self.limiter.reset()


def update(proc, values, sr):
    proc.gain = np.float32(10 ** (gain_db(values) / 20))
    lsp_plugin_loader.set_params(proc.limiter.plugin, {"threshold_db": float(values["ceiling_db"])})
    return True


def build(values, sr, ctx):
    return Processor(values, sr)
