"""Crowd tamer: a downward expander that pulls between-song crowd down, plus mid/side balance.

Range limits how far the crowd gets pulled down, by mixing the dry signal back in at -range,
so quiet music in a song never vanishes. Crowd sits more in the sides than the band, so
trimming the side channel helps too.
"""
import numpy as np

from aud_2_sbd import constants
from aud_2_sbd.core import lsp_plugin_loader
from aud_2_sbd.core.stage_spec import Param, StageSpec

SPEC = StageSpec(
    id="crowd", name="Crowd tamer", tier="live",
    params=(
        Param("threshold_db", "Threshold", -36.0, minimum=-70.0, maximum=-6.0, step=0.5, unit="dB"),
        Param("range_db", "Range", 10.0, minimum=1.0, maximum=30.0, step=0.5, unit="dB"),
        Param("ratio", "Ratio", 2.0, minimum=1.0, maximum=10.0, step=0.1),
        Param("attack_ms", "Attack", 10.0, minimum=0.5, maximum=200.0, step=0.5, unit="ms"),
        Param("hold_ms", "Hold", 200.0, minimum=0.0, maximum=1000.0, step=10.0, unit="ms"),
        Param("release_ms", "Release", 400.0, minimum=20.0, maximum=3000.0, step=10.0, unit="ms"),
        Param("side_db", "Side level", 0.0, minimum=-12.0, maximum=3.0, step=0.1, unit="dB",
              help="Below 0 pulls down what is only in the sides, where crowd usually sits."),
    ),
)


class Processor:
    def __init__(self, v, sr):
        self.expander = None
        if v["range_db"] > 0:
            plugin = lsp_plugin_loader.load(constants.LSP_EXPANDER)
            dry = 10 ** (-v["range_db"] / 20)
            lsp_plugin_loader.set_params(plugin, {
                "expander_mode": "Down", "attack_threshold_db": float(v["threshold_db"]), "ratio": float(v["ratio"]),
                "attack_time_ms": float(v["attack_ms"]), "hold_time_ms": float(v["hold_ms"]),
                "release_time_ms": float(v["release_ms"]), "dry_gain_db": float(-v["range_db"]), "wet_gain_db": 0.0,
                "output_gain_db": float(-20 * np.log10(1 + dry)),
            })
            self.expander = lsp_plugin_loader.PluginProcessor(plugin, sr)
        self.side = 10 ** (v["side_db"] / 20)

    def process(self, block):
        x = self.expander.process(block) if self.expander else np.asarray(block, dtype=np.float32)
        if self.side != 1.0 and x.shape[1] == 2:
            mid = (x[:, 0] + x[:, 1]) * 0.5
            side = (x[:, 0] - x[:, 1]) * 0.5 * self.side
            x = np.stack([mid + side, mid - side], axis=1).astype(np.float32)
        return x

    def reset(self):
        if self.expander:
            self.expander.reset()


def update(proc, values, sr):
    if proc.expander is None:
        return False
    dry = 10 ** (-values["range_db"] / 20)
    lsp_plugin_loader.set_params(proc.expander.plugin, {
        "attack_threshold_db": float(values["threshold_db"]), "ratio": float(values["ratio"]),
        "attack_time_ms": float(values["attack_ms"]), "hold_time_ms": float(values["hold_ms"]),
        "release_time_ms": float(values["release_ms"]), "dry_gain_db": float(-values["range_db"]),
        "output_gain_db": float(-20 * np.log10(1 + dry))})
    proc.side = 10 ** (values["side_db"] / 20)
    return True


def build(values, sr, ctx):
    return Processor(values, sr)
