"""Graphic EQ on LSP's Graphic Equalizer x32: a fader per third of an octave, 16 Hz to 20 kHz.

The quick way to dial in tone by ear, next to the parametric EQ's few exact bands. It runs in
the plugin's minimum-phase FIR mode: the IIR mode rings audibly on stacked bands, and
linear-phase modes add a long delay.
"""
from aud_2_sbd import constants
from aud_2_sbd.core import lsp_plugin_loader
from aud_2_sbd.core.stage_spec import Param, StageSpec

BANDS = (16, 20, 25, 31.5, 40, 50, 63, 80, 100, 125, 160, 200, 250, 315, 400, 500, 630, 800, 1000, 1250, 1600,
         2000, 2500, 3150, 4000, 5000, 6300, 8000, 10000, 12500, 16000, 20000)


def key(hz):
    """Parameter name for a band, the way LSP names it: 31.5 Hz is band_gain_31_5_db, 1 kHz is band_gain_1k_db."""
    if hz >= 1000:
        k = hz / 1000
        txt = f"{k:g}".replace(".", "_") + "k"
    else:
        txt = f"{hz:g}".replace(".", "_")
    return txt


def label(hz):
    return f"{hz / 1000:g}k" if hz >= 1000 else f"{hz:g}"


SPEC = StageSpec(
    id="graphic_eq", name="Graphic EQ", tier="live",
    params=tuple(Param(f"g_{key(hz)}", f"{label(hz)} Hz", 0.0, minimum=-12.0, maximum=12.0, step=0.1, unit="dB",
                       group="Bands") for hz in BANDS),
)


def lsp_values(v, names=None):
    out = {"equalizer_mode": "Minimum phase (FIR)"}
    for hz in BANDS:
        name = f"band_gain_{key(hz)}_db"
        if names is None or name in names:
            out[name] = float(v[f"g_{key(hz)}"])
    return out


def update(proc, values, sr):
    lsp_plugin_loader.set_params(proc.plugin, lsp_values(values, proc.plugin.parameters))
    return True


def build(values, sr, ctx):
    if all(abs(values[f"g_{key(hz)}"]) < 0.05 for hz in BANDS):
        return None     # flat: skip the plugin and its delay entirely
    plugin = lsp_plugin_loader.load(constants.LSP_GRAPHIC_EQ)
    lsp_plugin_loader.set_params(plugin, lsp_values(values, plugin.parameters))
    return lsp_plugin_loader.PluginProcessor(plugin, sr)
