"""Loudness: gain to a LUFS target, then a true-peak limiter at the ceiling.

LSP's limiter runs when LSP Plugins are there, the built-in one (core/peak_limiter.py) when they are
not. While listening, the gain comes from Measure. Export measures the whole release itself and may
settle under the target when the limiter would have to work too hard (core/limiter_guard.py).
pedalboard's own Limiter must not be used anywhere: it adds about 5 dB of hidden gain on top of
limiting.
"""
import numpy as np

from aud_2_sbd import constants
from aud_2_sbd.core import lsp_plugin_loader, peak_limiter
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


def limiter(sr, ceiling_db):
    """(processor, its name for the report)."""
    try:
        plugin = lsp_plugin_loader.load(constants.LSP_LIMITER)
    except (FileNotFoundError, ImportError, RuntimeError, ValueError, OSError):
        return peak_limiter.Limiter(sr, ceiling_db), "built-in true-peak limiter"
    lsp_plugin_loader.set_params(plugin, {
        "threshold_db": float(ceiling_db), "gain_boost": False, "oversampling": "True Peak/24 bit",
        "lookahead_ms": 5.0,
        # its level regulation turns down music whose peaks are already under the ceiling, by over a dB
        "automatic_level_regulation": False,
    })
    return lsp_plugin_loader.PluginProcessor(plugin, sr), "LSP Limiter"


class Processor:
    def __init__(self, v, sr):
        self.gain = np.float32(10 ** (gain_db(v) / 20))
        self.limiter, self.name = limiter(sr, v["ceiling_db"])

    def process(self, block):
        return self.limiter.process(np.asarray(block, dtype=np.float32) * self.gain)

    def reset(self):
        self.limiter.reset()


def update(proc, values, sr):
    proc.gain = np.float32(10 ** (gain_db(values) / 20))
    if isinstance(proc.limiter, peak_limiter.Limiter):
        proc.limiter.ceiling_db = float(values["ceiling_db"])
    else:
        lsp_plugin_loader.set_params(proc.limiter.plugin, {"threshold_db": float(values["ceiling_db"])})
    return True


def build(values, sr, ctx):
    return Processor(values, sr)
