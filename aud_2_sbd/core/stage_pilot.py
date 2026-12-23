"""Pilot tone filter: takes out the 19 kHz tone a stereo in-ear transmitter or FM broadcast leaves in a
recording (core/pilot_tone.py). Import switches it on when it finds the tone."""
from aud_2_sbd import constants
from aud_2_sbd.core import pilot_tone
from aud_2_sbd.core.stage_spec import StageSpec
from scipy import signal

SPEC = StageSpec(
    id="pilot", name="Pilot tone filter", tier="repair", params=(),
    help=f"A steep low-pass at {constants.PILOT_LOWPASS_HZ / 1000:g} kHz. Only for recordings with a 19 kHz pilot tone: "
         "in-ear feeds and FM.",
)


def process(block, sr, params, ctx):
    if sr < 2 * constants.PILOT_LOWPASS_HZ:
        return block
    return signal.oaconvolve(block, pilot_tone.lowpass(sr)[:, None], mode="same", axes=0)
