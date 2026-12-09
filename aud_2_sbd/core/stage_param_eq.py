"""Parametric EQ: 16 free bands on LSP's parametric equalizer, for fine work and resonance notches."""
from aud_2_sbd import constants
from aud_2_sbd.core import lsp_plugin_loader
from aud_2_sbd.core.stage_spec import Param, StageSpec

BAND_COUNT = 16
TYPES = ("Off", "Bell", "Notch", "Lo-shelf", "Hi-shelf", "Hi-pass", "Lo-pass")
DEFAULT_HZ = (60, 120, 250, 500, 1000, 2000, 4000, 8000, 12000, 80, 180, 350, 700, 1400, 3000, 6000)


def _band(i):
    g = f"Band {i + 1}"
    return (
        Param(f"band{i}_type", "Type", "Off", kind="choice", choices=TYPES, group=g),
        Param(f"band{i}_hz", "Frequency", float(DEFAULT_HZ[i]), minimum=20.0, maximum=20000.0, step=1.0, unit="Hz", group=g),
        Param(f"band{i}_gain_db", "Gain", 0.0, minimum=-24.0, maximum=24.0, step=0.1, unit="dB", group=g),
        Param(f"band{i}_q", "Q", 1.0, minimum=0.1, maximum=30.0, step=0.05, group=g),
    )


SPEC = StageSpec(
    id="param_eq", name="Parametric EQ", tier="live",
    help="Drag points on the spectrum, or type values. Resonance markers from Analyze can be added as notches.",
    params=tuple(p for i in range(BAND_COUNT) for p in _band(i)),
)


def lsp_values(v):
    out = {}
    for i in range(BAND_COUNT):
        out[f"filter_type_{i}"] = v[f"band{i}_type"]
        out[f"frequency_{i}_hz"] = float(v[f"band{i}_hz"])
        out[f"gain_{i}_db"] = float(v[f"band{i}_gain_db"])
        out[f"quality_factor_{i}"] = float(v[f"band{i}_q"])
    return out


def add_notch(values, hz, gain_db, q):
    """Put a resonance notch in the first unused band. Returns the band index or None."""
    for i in range(BAND_COUNT):
        if values.get(f"band{i}_type", "Off") == "Off":
            values[f"band{i}_type"] = "Bell"
            values[f"band{i}_hz"] = float(hz)
            values[f"band{i}_gain_db"] = float(gain_db)
            values[f"band{i}_q"] = float(q)
            return i
    return None


def update(proc, values, sr):
    if proc is None:
        return False
    lsp_plugin_loader.set_params(proc.plugin, lsp_values(values))
    return True


def build(values, sr, ctx):
    if all(values[f"band{i}_type"] == "Off" for i in range(BAND_COUNT)):
        return None
    plugin = lsp_plugin_loader.load(constants.LSP_PARAMETRIC_EQ)
    lsp_plugin_loader.set_params(plugin, lsp_values(values))
    return lsp_plugin_loader.PluginProcessor(plugin, sr)
