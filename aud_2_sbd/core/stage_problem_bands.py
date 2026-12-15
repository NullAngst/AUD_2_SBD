"""Problem bands: dynamic control of bass, mud, harsh and air, on LSP's multiband compressor.

Most of the five core problems change with the music, so each band only acts when it needs to:
"Tame loud" pulls a band down when it gets louder than it usually runs at its loudest (blown
bass, mud, harsh highs), "Lift quiet" brings a band up when it drops below its usual level
(thin bass, dull highs). The static offset adds a fixed cut or boost on top. Bands sit between
five edges; the stretches below Bass and between Mud and Harsh pass through untouched.

Thresholds are relative to this recording's own band levels (core/analyze_bands.py, filled in
by Measure or by Analyze). Fixed thresholds cut a hot recording's band by 10 dB or more all the
time. Until the levels are measured, a band's mode does nothing and only its offset applies.
"""
from aud_2_sbd import constants
from aud_2_sbd.core import lsp_plugin_loader
from aud_2_sbd.core.stage_spec import Param, StageSpec

BANDS = ("bass", "mud", "harsh", "air")
MODES = ("Off", "Tame loud", "Lift quiet")
LSP_MODES = {"Tame loud": "Down", "Lift quiet": "Up"}


def _band_params(name, label, ratio, attack, release):
    return (
        Param(f"{name}_mode", "Mode", "Off", kind="choice", choices=MODES, group=label),
        Param(f"{name}_above_db", "Acts past usual level by", 0.0, minimum=-12.0, maximum=12.0, step=0.5, unit="dB",
              group=label, help="Tame loud: 0 acts on the loudest tenth of the show, higher acts on less. "
                                "Lift quiet: 0 lifts whatever falls under the band's usual level."),
        Param(f"{name}_ratio", "Ratio", ratio, minimum=1.0, maximum=10.0, step=0.1, group=label),
        Param(f"{name}_attack_ms", "Attack", attack, minimum=0.5, maximum=200.0, step=0.5, unit="ms", group=label),
        Param(f"{name}_release_ms", "Release", release, minimum=10.0, maximum=2000.0, step=5.0, unit="ms", group=label),
        Param(f"{name}_offset_db", "Static offset", 0.0, minimum=-12.0, maximum=12.0, step=0.1, unit="dB", group=label),
        Param(f"{name}_typical_db", "Usual level (measured)", 0.0, minimum=-120.0, maximum=0.0, step=0.1, unit="dBFS",
              group=label, help="Filled in by Measure or Analyze. 0 means not measured yet."),
        Param(f"{name}_loud_db", "Loud level (measured)", 0.0, minimum=-120.0, maximum=0.0, step=0.1, unit="dBFS",
              group=label),
    )


SPEC = StageSpec(
    id="problem_bands", name="Problem bands", tier="live",
    help="Listen solos one band so you can hear what it is working on.",
    params=(
        Param("edge_bass_lo", "Bass starts", 40.0, minimum=20.0, maximum=120.0, step=1.0, unit="Hz", group="Band edges"),
        Param("edge_bass_mud", "Bass / mud", 200.0, minimum=100.0, maximum=350.0, step=5.0, unit="Hz", group="Band edges"),
        Param("edge_mud_hi", "Mud ends", 500.0, minimum=300.0, maximum=1200.0, step=10.0, unit="Hz", group="Band edges"),
        Param("edge_harsh_lo", "Harsh starts", 2000.0, minimum=1000.0, maximum=4000.0, step=50.0, unit="Hz", group="Band edges"),
        Param("edge_harsh_air", "Harsh / air", 8000.0, minimum=4000.0, maximum=12000.0, step=100.0, unit="Hz", group="Band edges"),
        Param("listen", "Listen to band", "None", kind="choice", choices=("None", "Bass", "Mud", "Harsh", "Air"),
              group="Band edges"),
        *_band_params("bass", "Bass", 3.0, 20.0, 150.0),
        *_band_params("mud", "Mud", 2.0, 15.0, 120.0),
        *_band_params("harsh", "Harsh", 3.0, 3.0, 60.0),
        *_band_params("air", "Air", 2.0, 5.0, 100.0),
    ),
    actions=(("measure", "Measure band levels"),),
)

# LSP band numbers: band 1 runs from 0 Hz, band N starts at split frequency N
LAYOUT = {"bass": 2, "mud": 3, "harsh": 5, "air": 6}
SPLITS = {2: "edge_bass_lo", 3: "edge_bass_mud", 4: "edge_mud_hi", 5: "edge_harsh_lo", 6: "edge_harsh_air"}


def measured(v, name):
    return v.get(f"{name}_typical_db", 0.0) != 0.0 and v.get(f"{name}_loud_db", 0.0) != 0.0


def threshold_db(v, name):
    """The absolute threshold LSP gets: the band's measured loud level (Tame loud) or usual level
    (Lift quiet) plus the user's offset, clamped to what LSP accepts. None until measured."""
    if not measured(v, name):
        return None
    base = v[f"{name}_loud_db"] if v[f"{name}_mode"] == "Tame loud" else v[f"{name}_typical_db"]
    return float(min(max(base + v[f"{name}_above_db"], -60.0), 0.0))


def lsp_values(v):
    out = {}
    for n in range(2, 9):
        out[f"compression_band_enable_{n}"] = n in SPLITS
    for n, key in SPLITS.items():
        out[f"split_frequency_{n}_hz"] = float(v[key])
    for n in range(1, 9):
        out[f"compressor_enable_{n}"] = False
        out[f"solo_band_{n}"] = False
        out[f"makeup_gain_{n}_db"] = 0.0
    for name, n in LAYOUT.items():
        mode = v[f"{name}_mode"]
        out[f"makeup_gain_{n}_db"] = float(v[f"{name}_offset_db"])
        threshold = threshold_db(v, name)
        if mode == "Off" or threshold is None:
            continue
        out[f"compressor_enable_{n}"] = True
        out[f"compression_mode_{n}"] = LSP_MODES[mode]
        out[f"attack_threshold_{n}_db"] = threshold
        out[f"ratio_{n}"] = float(v[f"{name}_ratio"])
        out[f"attack_time_{n}_ms"] = float(v[f"{name}_attack_ms"])
        out[f"release_time_{n}_ms"] = float(v[f"{name}_release_ms"])
    if v.get("listen", "None") != "None":
        out[f"solo_band_{LAYOUT[v['listen'].lower()]}"] = True
    return out


def update(proc, values, sr):
    lsp_plugin_loader.set_params(proc.plugin, lsp_values(values))
    return True


def build(values, sr, ctx):
    plugin = lsp_plugin_loader.load(constants.LSP_MULTIBAND_COMPRESSOR)
    lsp_plugin_loader.set_params(plugin, lsp_values(values))
    return lsp_plugin_loader.PluginProcessor(plugin, sr)
