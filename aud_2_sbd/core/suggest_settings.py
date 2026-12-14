"""Turn analysis results into suggestions the user can apply or ignore. Nothing applies by itself."""
import numpy as np

from aud_2_sbd import constants
from aud_2_sbd.core import target_curve


def _offset(diff):
    """Half the measured excess, capped: the dynamic mode does the rest only when the band is loud."""
    return round(float(np.clip(diff / 2, -constants.SUGGEST_MAX_BAND_OFFSET_DB, constants.SUGGEST_MAX_BAND_OFFSET_DB)), 1)


def _band_diff(bands, levels, lo, hi, points):
    m = (bands >= lo) & (bands <= hi)
    if not m.any():
        return 0.0
    return float(np.mean(levels[m] - target_curve.curve_at(bands[m], points)))


def suggest(report, points=target_curve.DEFAULT_POINTS):
    """report: output of the analyze job. Returns a list of suggestions:
    {"title", "reason", "stage", "changes": {param: value}}."""
    out = []
    measured = report.get("band_levels_values", {})   # Problem bands thresholds follow these
    bands = np.asarray(report["bands_hz"])
    levels = np.asarray(report["bands_db_norm"])

    bass = _band_diff(bands, levels, 50, 160, points)
    if bass > 3:
        out.append({"title": "Blown out bass", "stage": "problem_bands",
                    "reason": f"Bass is {bass:.1f} dB over target between 50 and 160 Hz.",
                    "changes": {**measured, "bass_mode": "Tame loud", "bass_above_db": 0.0,
                                "bass_ratio": 3.0, "bass_offset_db": -_offset(bass)}})
    elif bass < -3:
        out.append({"title": "Not enough bass", "stage": "problem_bands",
                    "reason": f"Bass is {-bass:.1f} dB under target between 50 and 160 Hz.",
                    "changes": {**measured, "bass_mode": "Lift quiet", "bass_above_db": 0.0,
                                "bass_offset_db": _offset(-bass)}})

    mud = _band_diff(bands, levels, 200, 500, points)
    if mud > 2:
        out.append({"title": "Muddy mids", "stage": "problem_bands",
                    "reason": f"200 to 500 Hz sits {mud:.1f} dB over target.",
                    "changes": {**measured, "mud_mode": "Tame loud", "mud_above_db": 0.0, "mud_ratio": 2.0,
                                "mud_offset_db": -_offset(mud)}})

    harsh = _band_diff(bands, levels, 2000, 6300, points)
    if harsh > 3:
        out.append({"title": "Blown out highs", "stage": "problem_bands",
                    "reason": f"2 to 6 kHz is {harsh:.1f} dB over target.",
                    "changes": {**measured, "harsh_mode": "Tame loud", "harsh_above_db": 0.0, "harsh_ratio": 3.0}})

    air = _band_diff(bands, levels, 8000, 16000, points)
    if air < -4:
        out.append({"title": "Not enough highs", "stage": "enhance",
                    "reason": f"8 to 16 kHz is {-air:.1f} dB under target. Boosting it raises hiss too, "
                              "so the exciter is suggested instead of a big shelf.",
                    "changes": {"enabled": True, "exciter_amount_pct": min(-air * 4, 40.0)}})

    if report.get("clipped_samples", 0) > 100:
        out.append({"title": "Clipping", "stage": "declip",
                    "reason": f"{report['clipped_samples']} clipped samples found.", "changes": {"enabled": True}})
    if report.get("dropouts_short"):
        out.append({"title": "Short dropouts", "stage": "declick",
                    "reason": f"{len(report['dropouts_short'])} short digital mutes can be filled.",
                    "changes": {"enabled": True, "fill_dropouts": True}})
    if abs(report.get("balance_db", 0.0)) > 1.0:
        out.append({"title": "Channel balance", "stage": "channels",
                    "reason": f"One side is {abs(report['balance_db']):.1f} dB louder.",
                    "changes": {"balance_db": -report["balance_db"]}})
    if max(abs(v) for v in report.get("dc", [0.0])) > 0.001:
        out.append({"title": "DC offset", "stage": "channels", "reason": "DC offset found.",
                    "changes": {"dc_remove": True}})
    for r in report.get("resonances", [])[:3]:
        out.append({"title": f"Room resonance near {r['hz']:.0f} Hz", "stage": "param_eq",
                    "reason": f"Narrow peak {r['rise_db']:.1f} dB above its surroundings.",
                    "changes": {"_add_notch": {"hz": r["hz"], "gain_db": -min(r["rise_db"], 8.0), "q": 6.0}}})
    return out
