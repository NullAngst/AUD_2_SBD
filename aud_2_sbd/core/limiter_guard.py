"""The loudness brake: how hard the limiter would work, and what to turn down when it is too hard.

A track passes when the limiter touches GUARD_TOUCHED of it or less, and GUARD_DEEP or less by more
than GUARD_DEEP_DB. A track that fails and was raised by the level or tone matching loses some of
that raise, half a dB at a time; the other tracks keep theirs. A track that fails without a raise
brings the gain of the whole release down, since every track of a release shares one gain.

In testing, spiky recordings raised to match the rest had a third of their samples limited; a couple
of dB less brought that under 4%.
"""
import numpy as np

from aud_2_sbd import constants
from aud_2_sbd.core import peak_limiter

FACTOR = 8


def load(env, env_sr, gain_db, ceiling_db):
    """{'touched', 'deep', 'deepest_db'}: shares of a stretch the limiter would act on."""
    if not len(env):
        return {"touched": 0.0, "deep": 0.0, "deepest_db": 0.0}
    g = peak_limiter.gain_from_envelope(env, env_sr, gain_db, ceiling_db)
    return {"touched": float((g < 0.999).mean()), "deep": float((g < 10 ** (-constants.GUARD_DEEP_DB / 20)).mean()),
            "deepest_db": float(-20 * np.log10(max(float(g.min()), 1e-6)))}


def passes(result):
    return result["touched"] <= constants.GUARD_TOUCHED and result["deep"] <= constants.GUARD_DEEP


def brake(env, env_sr, tracks, gain_db, ceiling_db):
    """env: peak envelope of the whole release. tracks: [(start s, end s, raise in dB already applied)].
    Returns {'gain_db', 'track_db' (how much each track comes down), 'held_by' (index of the track that
    brought the release gain down, or None), 'loads' (one per track, at the end)}."""
    parts = [env[int(a * env_sr):int(b * env_sr)] for a, b, _ in tracks]
    down = [0.0] * len(tracks)
    held = None
    for _ in range(constants.GUARD_MAX_STEPS * (len(tracks) + 1)):
        loads = [load(p, env_sr, gain_db + d, ceiling_db) for p, d in zip(parts, down)]
        bad = [k for k, r in enumerate(loads) if not passes(r)]
        if not bad:
            break
        own = [k for k in bad if tracks[k][2] + down[k] > 1e-6]
        if own:
            for k in own:
                down[k] -= min(constants.GUARD_STEP_DB, tracks[k][2] + down[k])
        else:
            gain_db -= constants.GUARD_STEP_DB
            held = max(bad, key=lambda k: loads[k]["touched"])
    return {"gain_db": gain_db, "track_db": [round(d, 2) for d in down], "held_by": held, "loads": loads if tracks else []}
