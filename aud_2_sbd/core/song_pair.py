"""One song, two nights: measure how the second performance lies on the first, and render it there.

measure() gives a small dict that can be kept in a file; render() turns it back into audio, so the
measuring runs once and a set worked out on MP3 copies can be rebuilt from the lossless files.
"""
import numpy as np
import soxr

from aud_2_sbd import constants
from aud_2_sbd.core import beat_map, click_lock


def _pitched(b, sr, cents):
    """b with its pitch offset taken out (cents above the first performance)."""
    if abs(cents) < 0.05:
        return np.asarray(b, dtype=np.float32)
    return soxr.resample(np.asarray(b, dtype=np.float32), sr, sr * 2 ** (cents / 1200), quality="VHQ").astype(np.float32)


def measure(a, b, sr, cents=0.0):
    """a, b: (frames, 2) audio of the same song. Returns the pair's map: 'kind' is "shift" (played to one
    click), "stretch" (some or all of it stretched to the beats), or "none"."""
    am = beat_map.to_rate(a, sr)
    bp = _pitched(b, sr, cents)
    bm = beat_map.to_rate(bp, sr)
    rows, cost = beat_map.beats(am, bm)
    found = beat_map.sections(rows)
    out = {"kind": "none", "cents": round(float(cents), 2), "cost": round(cost, 4), "coverage": 0.0, "median_ms": None,
           "p90_ms": None, "beats": 0, "locked": 0.0, "len_a": len(a) / sr, "parts": []}
    if not found:
        return out
    locked, free = click_lock.split(am, bm, found)
    flat = sum(k["end"] - k["start"] for k in locked)
    loose = sum(s[-1, 0] - s[0, 0] for s in free)
    parts = [{"start": round(s["start"], 4), "end": round(s["end"], 4), "offset": round(s["offset"], 5),
              "drift_ppm": round(s["drift_ppm"], 1)} for s in click_lock.reach(locked, free, len(a) / sr, len(bp) / sr)]
    if beat_map.available():
        parts += [{"beats": np.round(s, 4).tolist()} for s in free]
    if not parts:
        return out
    out["parts"] = sorted(parts, key=lambda p: p["start"] if "start" in p else p["beats"][0][0])
    out["locked"] = round(flat / max(flat + loose, 1e-6), 3)
    out["kind"] = "shift" if flat >= constants.CLICK_MOSTLY * (flat + loose) else "stretch"
    rows = np.vstack(found)
    placed, weight = render(out, b, sr, len(a))
    finer = beat_map.to_rate(placed, sr)
    kept = [p for p in out["parts"] if "offset" in p or _holds(am, finer, weight, p, sr)]
    if len(kept) < len(out["parts"]):
        out["parts"] = kept
        if not kept:
            return dict(out, kind="none")
        placed, weight = render(out, b, sr, len(a))
        finer = beat_map.to_rate(placed, sr)
    out["coverage"] = round(float(weight.mean()), 4)
    out["median_ms"], out["p90_ms"], out["beats"] = beat_map.accuracy(am, finer, weight, rows, sr)
    return out


def _holds(am, finer, weight, part, sr):
    """A stretched section whose own beats ended up where they should."""
    median, p90, _ = beat_map.accuracy(am, finer, weight, np.asarray(part["beats"]), sr)
    return median is not None and median <= constants.BEAT_PART_MAX_MS and p90 <= constants.LAYER_MAX_P90_MS


def _place(out, weight, at, y, sr):
    """Add y at frame `at` with short fades, counting how much covers each frame."""
    i0, i1 = max(at, 0), min(at + len(y), len(out))
    if i1 - i0 < 4:
        return
    y = y[i0 - at:i1 - at]
    n = min(int(constants.BEAT_FADE_S * sr), len(y) // 2)
    env = np.ones(len(y), dtype=np.float32)
    env[:n] = np.linspace(0, 1, n, dtype=np.float32)
    env[-n:] = np.linspace(1, 0, n, dtype=np.float32)
    out[i0:i1] += y * env[:, None]
    weight[i0:i1] += env


def render(pair, b, sr, frames):
    """(audio, weight) of the second performance on the first's time: weight 1 where it plays."""
    out, weight = np.zeros((frames, 2), dtype=np.float32), np.zeros(frames, dtype=np.float32)
    bp = _pitched(b, sr, pair.get("cents", 0.0))
    for p in pair["parts"]:
        if "offset" in p:
            a0, a1 = int(round(p["start"] * sr)), int(round(p["end"] * sr))
            shift = int(round(p["offset"] * sr))
            lo, hi = max(a0 + shift, 0), min(a1 + shift, len(bp))
            if hi > lo:
                _place(out, weight, lo - shift, bp[lo:hi], sr)
        else:
            at, y = beat_map.stretch(bp, sr, np.asarray(p["beats"]), frames / sr)
            _place(out, weight, int(round(at * sr)), y, sr)
    over = weight > 1
    out[over] /= weight[over, None]
    return out, np.minimum(weight, 1.0)


def recheck(pair, a, b, sr):
    """A pair measured on other copies of the same files, checked on these. An MP3 starts a little later
    than the lossless file it came from, so both performances may sit a few ms off; one onset check over
    the song finds by how much, and the map moves with it."""
    if not pair["parts"]:
        return dict(pair)
    am = beat_map.to_rate(a, sr)
    hop = constants.CLICK_HOP
    fr = hop / beat_map.SR
    out = dict(pair, parts=[dict(p) for p in pair["parts"]], len_a=len(a) / sr)
    for _ in range(2):
        placed, weight = render(out, b, sr, len(a))
        oa, ob = beat_map.onsets(am, hop), beat_map.onsets(beat_map.to_rate(placed, sr), hop)
        lags = []
        for lo, hi in covered(out, len(a), sr):
            for t in np.arange(lo + 5, hi - 5, 5.0):
                hit = beat_map.local_lag(oa, ob, int(t / fr), int(t / fr), int(4.0 / fr), int(0.08 / fr))
                if hit and hit[1] > 0.25:
                    lags.append(hit[0] * fr)
        late = float(np.median(lags)) if len(lags) >= 3 else 0.0
        if abs(late) < 0.0005:
            break
        for p in out["parts"]:                      # what plays late is taken from later in the second performance
            if "offset" in p:
                p["offset"] = round(p["offset"] + late, 5)
            else:
                p["beats"] = [[t, round(u + late, 4), q] for t, u, q in p["beats"]]
    return out


def covered(pair, frames, sr):
    """[(start s, end s)] the pair covers, without rendering it."""
    out = []
    for p in pair["parts"]:
        if "offset" in p:
            out.append((p["start"], p["end"]))
        else:
            t = [r[0] for r in p["beats"]]
            out.append((max(t[0] - constants.BEAT_EDGE_S, 0.0), min(t[-1] + constants.BEAT_EDGE_S, frames / sr)))
    return out


def verdict(pair):
    """('use', 'listen' or 'no', why) for a measured pair."""
    if pair["kind"] == "none":
        return "no", "nothing matched"
    if pair["coverage"] < constants.LAYER_MIN_COVERAGE:
        return "no", f"only {100 * pair['coverage']:.0f}% of the song matches"
    # where one shift holds, the fine fit has already judged the pair; beat by beat a boomy room only blurs that
    if pair.get("locked", 0) < 0.5 and (pair["p90_ms"] is None or pair["p90_ms"] > constants.LAYER_MAX_P90_MS):
        return "no", "the beats do not hold" + (f" ({pair['p90_ms']:.0f} ms for 90%)" if pair["p90_ms"] else "")
    if pair["coverage"] < constants.LAYER_LISTEN_COVERAGE:
        return "listen", f"{100 * pair['coverage']:.0f}% matches: listen to this one, it may be another version"
    return "use", "one shift" if pair["kind"] == "shift" else "stretched to the beats"
