"""Per-track shaping of the finished recording or blend: level across the set, tone, width.

Owns the order: measure every track (kept, so it runs once per blend and set of track marks), work out
a plan (core/set_level.py, core/tone_match.py, core/pseudo_stereo.py), write it in one pass
(core/track_shape.py). With nothing switched on, the audio it was given is the audio it returns.

project["shape"]: {"level", "tone", "pseudo"} on or off. Each track mark can carry "quiet" (sits under
the songs), "gain_db" (typed over) and "no_tone" (left out of the tone match).
"""
import hashlib
import json
from pathlib import Path

import numpy as np

from aud_2_sbd import constants
from aud_2_sbd.core import (analyze_loudness, long_term_spectrum as lts, project_store, pseudo_stereo, set_level,
                            split_markers, tone_match, track_coverage, track_shape, working_file)

DEFAULTS = {"level": False, "tone": True, "pseudo": False}


def settings(project):
    return dict(DEFAULTS, **(project.get("shape") or {}))


def tracks(project, total_s):
    """[{"start", "end", "title", "number", "marker" (dict or {})}] of the output timeline."""
    markers = project.get("markers") or []
    by_t = {round(m["t"], 6): m for m in markers}
    return [{"start": a, "end": b, "number": n, "title": title, "marker": by_t.get(round(a, 6)) or {}}
            for a, b, n, title in split_markers.segments(markers, total_s)]


def _singles(project, tr):
    """Source id per track that only one recording plays, None for the rest."""
    return [tone_match.single_recording(track_coverage.shares(project, t["start"], t["end"])) for t in tr]


def wanted(project, total_s):
    """Whether anything is switched on that would change this project's audio."""
    s = settings(project)
    tr = tracks(project, total_s)
    singles = _singles(project, tr)
    blended = any(x is None for x in singles) and bool(track_coverage.spans(project))
    return s["level"] and len(tr) > 1 or s["pseudo"] or (s["tone"] and blended and any(x is not None for x in singles))


def measure(ctx, project_folder, path, tr):
    """[{"lufs", "width", "spectrum"}] per track, cached beside the audio."""
    src = working_file.open_read(path)
    sr = tr[0]["sr"]
    key = hashlib.sha256(json.dumps([Path(path).name, [[round(t["start"], 3), round(t["end"], 3)] for t in tr]]).encode())
    cached = project_store.cache_dir(project_folder) / f"tracks_{key.hexdigest()[:20]}.json"
    if cached.exists():
        return json.loads(cached.read_text())
    out = []
    for k, t in enumerate(tr):
        a, b = int(t["start"] * sr), min(int(t["end"] * sr), src.shape[0])
        mid = src[a + (b - a) // 2:a + (b - a) // 2 + min(b - a, 60 * sr) // 2]
        lufs = analyze_loudness.integrated_lufs(src[a:b], sr)
        out.append({"lufs": float(lufs) if np.isfinite(lufs) else None, "width": pseudo_stereo.width(mid),
                    "spectrum": np.round(lts.measure(src, sr, a, b), 2).tolist()})
        ctx.progress((k + 1) / len(tr))
    cached.write_text(json.dumps(out))
    return out


def plan(project, tr, measured):
    """(track_shape plan, report rows)."""
    s = settings(project)
    singles = _singles(project, tr)
    lead_id = project["sources"][0]["id"]
    spectra = [np.asarray(m["spectrum"]) for m in measured]
    seconds = [t["end"] - t["start"] for t in tr]
    lufs = [m["lufs"] if m["lufs"] is not None else float("nan") for m in measured]
    quiet = [bool(t["marker"].get("quiet")) for t in tr]
    level = s["level"] and len(tr) > 1
    gains = set_level.gains(lufs, quiet, [t["marker"].get("gain_db") for t in tr]) if level else [0.0] * len(tr)
    set_curves = set_level.tone_curves(spectra, seconds, quiet) if level else [None] * len(tr)
    blended = [i for i, sid in enumerate(singles) if sid is None]
    blend = lts.average([lts.centred(spectra[i]) for i in blended], [seconds[i] for i in blended]) \
        if blended and track_coverage.spans(project) else None
    entries, rows = [], []
    for i, t in enumerate(tr):
        e = {"start": t["start"], "end": t["end"], "gain_db": gains[i], "curve": set_curves[i], "side": 1.0, "pseudo": False}
        row = {"lufs": measured[i]["lufs"], "gain_db": round(gains[i], 1), "tone": "", "width": measured[i]["width"]}
        single = singles[i] is not None and blend is not None
        if single and s["tone"] and not t["marker"].get("no_tone"):
            from_lead = singles[i] == lead_id
            if e["curve"] is None:              # one tone match per track: the set's own curve wins
                e["curve"] = tone_match.curve(spectra[i], blend, from_lead)
            if not pseudo_stereo.is_near_mono(measured[i]["width"]):
                e["side"] = tone_match.width(from_lead)
            row["dull"] = tone_match.is_dull(spectra[i])
        if s["pseudo"] and pseudo_stereo.is_near_mono(measured[i]["width"]):
            e["pseudo"] = row["pseudo"] = True
        if e["curve"] is not None:
            row["tone"] = ", ".join(f"{hz if hz < 1000 else hz // 1000}{' Hz' if hz < 1000 else ' kHz'} "
                                    f"{lts.at(e['curve'], hz) + 0.0:+.1f}" for hz in (100, 1000, 4000, 10000))
            row["curve"] = np.round(e["curve"], 2).tolist()
        entries.append(e)
        rows.append(row)
    return entries, rows


def run(ctx, project_folder, project, in_path):
    """Path of the shaped audio (in_path itself when there is nothing to do). Fills
    project["shape_report"] with one row per track."""
    src = working_file.open_read(in_path)
    sr = project["sample_rate"]
    total_s = src.shape[0] / sr
    project["shape_report"] = []
    if not wanted(project, total_s):
        return str(in_path)
    tr = [dict(t, sr=sr) for t in tracks(project, total_s)]
    ctx.status("Measuring each track")
    measured = measure(ctx, project_folder, in_path, tr)
    entries, rows = plan(project, tr, measured)
    project["shape_report"] = rows
    if track_shape.nothing_to_do(entries):
        return str(in_path)
    key = hashlib.sha256(json.dumps([Path(in_path).name, constants.APP_VERSION, [
        {k: (np.round(v, 3).tolist() if isinstance(v, np.ndarray) else v) for k, v in e.items()} for e in entries]],
        default=float).encode()).hexdigest()[:20]
    cache = project_store.cache_dir(project_folder)
    out = cache / f"shaped_{key}.npy"
    if not out.exists():
        for old in cache.glob("shaped_*.npy"):
            old.unlink(missing_ok=True)
        ctx.status("Matching level and tone track by track")
        track_shape.render(src, out, sr, entries, progress=ctx.progress)
    return str(out)


def table(project, total_s, rows):
    """What the Tracks page shows: per track its loudness before, the gain, and whether it is quiet."""
    return [dict(t, **(rows[i] if i < len(rows) else {})) for i, t in enumerate(tracks(project, total_s))]


def raises(project, count):
    """How much each track was raised, for the limiter guard (0 for tracks turned down or left alone)."""
    rows = project.get("shape_report") or []
    return [max(rows[i]["gain_db"], 0.0) if i < len(rows) else 0.0 for i in range(count)]


def report_lines(project, titles):
    """The report's lines about per-track level, tone and width."""
    rows = project.get("shape_report") or []
    out = []
    moved = [(t, r) for t, r in zip(titles, rows) if abs(r["gain_db"]) >= 0.05]
    if moved:
        out.append("Level per track: " + "; ".join(f"{t} {r['lufs']:.1f} LUFS, {r['gain_db']:+.1f} dB" for t, r in moved
                                                   if r["lufs"] is not None))
    toned = [(t, r) for t, r in zip(titles, rows) if r.get("tone")]
    if toned:
        out.append("Tone per track: " + "; ".join(f"{t} ({r['tone']})" for t, r in toned))
    dull = [t for t, r in zip(titles, rows) if r.get("dull")]
    if dull:
        out.append("Nothing above 8 kHz was recorded in: " + ", ".join(dull) + ". It is lifted a little, not rebuilt")
    wide = [t for t, r in zip(titles, rows) if r.get("pseudo")]
    if wide:
        out.append("Pseudo-stereo (a quiet late copy of the centre in the sides, near-mono recording): " + ", ".join(wide))
    return out
