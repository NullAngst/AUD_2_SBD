"""Goal sliders: one control per problem, named for what it fixes, driving the real stages.

Clean up's "Fix problems" tab has seven of these. Each starts at 0, which leaves the sound
untouched, and each is capped so it cannot hollow out the music: band cuts top out at a few dB
and act only on the loud moments (Problem bands follows the recording's own levels), hiss
reduction stays above 4 kHz, the exciter stays modest. The full chain is still there under
Clean up's "Full chain" tab; once a stage is changed there, its slider reads "custom".

Goal values live in project["goals"]. stage_changes() says what a value sets; is_custom() says
whether the stages still hold what the stored value set.
"""
GOALS = (
    # key, label, minimum, maximum, left end, right end
    ("crowd", "Crowd noise", 0, 10, "leave it", "pull it down between and under songs"),
    ("hiss", "Tape hiss", 0, 10, "leave it", "remove more hiss (above 4 kHz only)"),
    ("boom", "Boomy bass", -5, 5, "more bass", "less boom"),
    ("mud", "Muddy mids", -5, 5, "fuller", "clearer"),
    ("harsh", "Harsh highs", -5, 5, "more bite", "smoother"),
    ("air", "Dull highs", 0, 10, "leave it", "brighter (adds harmonics, not hiss)"),
    ("width", "Stereo width", -5, 5, "narrower", "wider"),
)
BY_KEY = {g[0]: g for g in GOALS}
BAND_GOALS = {"boom": "bass", "mud": "mud", "harsh": "harsh"}

# (ratio at 1, ratio at 5, static cut per step, static boost per step) for each band goal
BAND_SHAPE = {"bass": (2.0, 4.0, 0.5, 0.6), "mud": (1.5, 3.0, 0.4, 0.5), "harsh": (2.0, 4.0, 0.3, 0.5)}


def clamp(key, value):
    _, _, lo, hi, _, _ = BY_KEY[key]
    return float(min(max(value, lo), hi))


def _band(band, v):
    """Problem bands settings for one band at goal value v (-5..5)."""
    r1, r5, cut, boost = BAND_SHAPE[band]
    if v > 0:
        return {f"{band}_mode": "Tame loud", f"{band}_above_db": round(4.0 - 0.8 * v, 2),
                f"{band}_ratio": round(r1 + (r5 - r1) * (v - 1) / 4, 2), f"{band}_offset_db": round(-cut * v, 2)}
    if v < 0:
        return {f"{band}_mode": "Lift quiet" if band == "bass" else "Off", f"{band}_above_db": 0.0,
                f"{band}_offset_db": round(boost * -v, 2)}
    return {f"{band}_mode": "Off", f"{band}_above_db": 0.0, f"{band}_offset_db": 0.0}


def stage_changes(key, value, goals=None):
    """{(tier, stage_id): {setting: value}} for one goal at one value. tier is "live" or "repair".
    goals: all current goal values, for the band goals that share the Problem bands stage."""
    v = clamp(key, value)
    if key == "crowd":
        return {("live", "crowd"): {"enabled": v > 0, "range_db": round(1.5 * v, 2) if v > 0 else 10.0}}
    if key == "hiss":
        return {("repair", "noise"): {"enabled": v > 0, "amount_pct": round(8.0 * v, 1) if v > 0 else 50.0,
                                      "above_hz": 4000.0, "stationary": True}}
    if key in BAND_GOALS:
        g = dict(goals or {})
        g[key] = v
        on = any(abs(g.get(k, 0.0)) > 0 for k in BAND_GOALS)
        return {("live", "problem_bands"): {"enabled": on, **_band(BAND_GOALS[key], v)}}
    if key == "air":
        return {("live", "enhance"): {"enabled": v > 0, "exciter_amount_pct": round(3.0 * v, 1)}}
    if key == "width":
        return {("live", "stereo"): {"enabled": v != 0, "width_pct": round(100.0 + 8.0 * v, 1)}}
    raise KeyError(key)


def is_custom(key, value, live, repair):
    """True when the stages no longer hold what this goal's value set (changed in Full chain)."""
    for (tier, stage), want in stage_changes(key, value).items():
        store = (live if tier == "live" else repair) or {}
        have = store.get(stage, {})
        for k, v in want.items():
            if k == "enabled":
                continue
            if k in have and have[k] != v and not (isinstance(v, float) and abs(float(have[k]) - v) < 1e-6):
                return True
    return False


def from_suggestions(suggestions):
    """Goal values for analysis suggestions, so Suggest settings moves the sliders rather than
    switching stages on behind them."""
    out = {}
    for s in suggestions:
        ch = s.get("changes", {})
        if s["stage"] == "problem_bands":
            if ch.get("bass_mode") == "Tame loud":
                out["boom"] = 3.0
            elif ch.get("bass_mode") == "Lift quiet":
                out["boom"] = -3.0
            if ch.get("mud_mode") == "Tame loud":
                out["mud"] = 2.0
            if ch.get("harsh_mode") == "Tame loud":
                out["harsh"] = 2.0
        elif s["stage"] == "enhance":
            out["air"] = 3.0
        elif s["stage"] == "noise":
            out["hiss"] = 3.0
        elif s["stage"] == "crowd":
            out["crowd"] = 3.0
    return out


def summary(goals):
    """'Boomy bass +3, Tape hiss 2' for the goals that are not at 0."""
    parts = []
    for key, label, lo, _, _, _ in GOALS:
        v = (goals or {}).get(key, 0.0)
        if v:
            parts.append(f"{label} {'+' if lo < 0 and v > 0 else ''}{v:g}")
    return ", ".join(parts)
