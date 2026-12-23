"""The fixed stage order. Repair comes before tone, since EQ boosts make clipping and hiss worse;
loudness comes last, so nothing after it can push past the ceiling."""
from aud_2_sbd.core import (stage_azimuth, stage_channels, stage_compression, stage_crowd, stage_declick,
                            stage_declip, stage_deesser, stage_dereverb, stage_enhance, stage_graphic_eq, stage_hum,
                            stage_loudness, stage_noise, stage_param_eq, stage_pilot, stage_problem_bands, stage_reference_match, stage_release_eq,
                            stage_rumble,
                            stage_speed, stage_stems, stage_stereo)
from aud_2_sbd.core.stage_spec import merged

REPAIR = (stage_channels, stage_pilot, stage_speed, stage_azimuth, stage_declip, stage_declick, stage_hum, stage_noise,
          stage_stems, stage_dereverb)
LIVE = (stage_rumble, stage_problem_bands, stage_graphic_eq, stage_param_eq, stage_reference_match, stage_enhance,
        stage_deesser, stage_crowd, stage_stereo, stage_compression, stage_release_eq, stage_loudness)


def repair_stages(ai_build=None):
    if ai_build is None:
        ai_build = stage_stems.available()
    return [m for m in REPAIR if ai_build or not m.SPEC.ai_only]


def by_id(stage_id):
    for m in REPAIR + LIVE:
        if m.SPEC.id == stage_id:
            return m
    raise KeyError(stage_id)


def values(store, module):
    """A stage's merged values from a settings dict keyed by stage id."""
    return merged(module.SPEC, (store or {}).get(module.SPEC.id, {}))
