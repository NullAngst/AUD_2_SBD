"""One card per recording: its measured condition in a line, and how good it is as a lead or a layer.

Measured on the loudest steady minute, or on the same song in every recording when the songs are known.
Everything here comes from the analysis files; this one only collects it. The weights are the ones that
held up by ear over several sets; the signs that lead to them are starting values.
"""
import numpy as np

from aud_2_sbd import constants
from aud_2_sbd.core import analyze_loudness, clip_repair, long_term_spectrum as lts, room_layer

WORDS = {"clean": "clean and open", "quiet": "quiet but open", "thin": "near-mono or thin", "squashed": "squashed",
         "boomy": "boomy", "muffled": "muffled", "clipped": "clipped"}


def loudest_minute(x, sr):
    """Start frame of the loudest steady minute: the highest median of 5 s levels over CARD_EXCERPT_S."""
    step = int(5 * sr)
    n = max(x.shape[0] // step, 1)
    lv = np.array([np.sqrt(np.mean(np.asarray(x[i * step:i * step + sr], dtype=np.float32) ** 2)) for i in range(n)])
    per = max(int(constants.CARD_EXCERPT_S / 5), 1)
    if n <= per:
        return 0
    med = [np.median(lv[i:i + per]) for i in range(n - per + 1)]
    return int(np.argmax(med)) * step


def measure(x, sr, start=None):
    """The numbers of a card, from a minute of a (memmapped) recording; clipping is counted over all of it."""
    a = loudest_minute(x, sr) if start is None else int(start)
    seg = np.asarray(x[a:a + int(constants.CARD_EXCERPT_S * sr)], dtype=np.float32)
    f, p = lts.power(seg, sr)
    total = p.sum() + 1e-20
    bands = [float(10 * np.log10(p[(f >= lo) & (f < hi)].sum() / total + 1e-12)) for lo, hi in constants.CARD_BANDS_HZ]
    side, corr = room_layer.width(seg)
    peak = analyze_loudness.sample_peak_db(seg)
    rms = 20 * np.log10(np.sqrt(np.mean(seg ** 2)) + 1e-9)
    lufs = float(analyze_loudness.integrated_lufs(seg, sr))
    return {"lufs": round(lufs, 1) if np.isfinite(lufs) else None, "true_peak_db": round(float(analyze_loudness.true_peak_db(seg, sr=sr)), 1),
            "crest_db": round(float(peak - rms), 1), "lra": round(float(analyze_loudness.loudness_range(seg, sr)), 1),
            "width": round(side, 3), "correlation": round(corr, 3), "bands_db": [round(b, 1) for b in bands],
            "clips": clip_repair.count(x), "at_s": round(a / sr, 1)}


def signs(src, others=()):
    """What is wrong with a recording, worst first. others: the other recordings' cards, for the signs that
    only mean something next to them."""
    c = src.get("card") or {}
    if not c:
        return []
    found = []
    if (c.get("clips") or {}).get("samples", 0) > constants.CLIP_WARN_SAMPLES:
        found.append("clipped")
    if others:
        def gap(k):
            return c["bands_db"][k] - float(np.median([o["bands_db"][k] for o in others]))
        if gap(4) < -constants.CARD_BAND_OFF_DB:
            found.append("muffled")
        if gap(0) > constants.CARD_BAND_OFF_DB:
            found.append("boomy")
    if c.get("lra") is not None and c["lra"] < constants.CARD_SQUASHED_LRA and c.get("crest_db", 20) < 12:
        found.append("squashed")
    if c.get("width", 1) < constants.CARD_THIN_WIDTH and not is_in_ear(src):
        found.append("thin")
    if c.get("lufs") is not None and c["lufs"] < constants.CARD_QUIET_LUFS:
        found.append("quiet")
    return sorted(found, key=lambda s: constants.CARD_WEIGHTS[s])


def is_in_ear(src):
    label = (src.get("label") or "").upper()
    return label.startswith("IEM") or "IN-EAR" in label or bool((src.get("pilot") or {}).get("found") and not label.startswith("FM"))


def summary(src, others=()):
    """'clean and open' or 'muffled, near-mono or thin' for the card."""
    if not src.get("card"):
        return ""
    words = [WORDS[s] for s in signs(src, others)]
    if is_in_ear(src):
        words.insert(0, "in-ear feed, dry")
    return ", ".join(words) or WORDS["clean"]


def weight(src, others=()):
    """Starting weight as a layer or lead: the lowest of what its signs say; an in-ear feed is a clean lead."""
    if is_in_ear(src):
        return 1.0
    return min([constants.CARD_WEIGHTS[s] for s in signs(src, others)] or [1.0])


def suggested_lead(sources):
    """Source id to put in front: a board recording before any audience one, then the best weight."""
    def rank(s):
        others = [o["card"] for o in sources if o is not s and o.get("card")]
        return (0 if s.get("type") == "SBD" else 1, -weight(s, others), s["id"])
    known = [s for s in sources if s.get("card")]
    return min(known, key=rank)["id"] if known else None


def warning(src):
    """What to say when this recording is picked as the lead."""
    if "squashed" in signs(src):
        return "This one is squashed: other nights match it less well, since the beats hardly stand out."
    return ""
