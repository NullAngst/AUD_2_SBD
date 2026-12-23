"""A set from different shows: owns the order from song lists to one finished recording.

1. Bring every recording's repairs up to date and read its song list (core/set_builder.py).
2. Measure each song against its lead in every other recording (jobs/beat_map_job.py).
3. Pick the layers per song, by coverage and by how good the recording is.
4. Render song by song: the lead, the layers on its time, then join the songs (core/set_joins.py).
5. Note what plays where, name the tracks, and write the report's lines.

The result takes the place of the blend: Clean up, Tracks and Export work on it. A layer goes under the
lead ("under") or around it ("room", core/room_layer.py).
"""
import hashlib
import json
from pathlib import Path

import numpy as np
from scipy import signal

from aud_2_sbd import constants
from aud_2_sbd.core import (analyze_loudness, matrix_blend, project_store, recording_card, room_layer, set_builder,
                            set_joins, song_pair, stage_stems, track_coverage, working_file)
from aud_2_sbd.jobs import beat_map_job, matrix_job


def is_set(project):
    """Some recording is a different show, so the project is put together song by song."""
    return bool(project and any(s.get("other_show") for s in project["sources"][1:]))


def song_lists(project):
    return {s["id"]: set_builder.songs_of(s, matrix_job.file_lengths_s(project, s)) for s in project["sources"] if s.get("files")}


def songs(project, everything=False):
    """(the set's songs in running order with the user's choices, every recording's song list). everything:
    songs left out too."""
    lists = song_lists(project)
    dates = {s["id"]: s.get("show_date") for s in project["sources"]}
    return set_builder.with_choices(project, set_builder.entries(project, lists), lists, dates, everything), lists


def unpaired(project):
    """[(source id, title)] of songs only one recording has: maybe a title that needs pairing by hand."""
    lists = song_lists(project)
    return [(next(iter(e["members"])), e["title"]) for e in set_builder.entries(project, lists) if len(e["members"]) == 1]


def weights(project):
    """How good each recording is as a layer: typed by the user, else from its card."""
    out = {}
    for s in project["sources"]:
        w = s.get("layer_weight")
        others = [o["card"] for o in project["sources"] if o is not s and o.get("card")]
        out[s["id"]] = float(w) if w is not None else recording_card.weight(s, others)
    return out


def _wanted(project, entries, lists, paths, lengths):
    out = []
    for e in entries:
        for sid in set_builder.candidates(e):
            i = e["members"][sid]
            song = lists[sid][i]
            src = project_store.source(project, sid)
            pad = beat_map_job.PAD_S
            out.append({"id": set_builder.pair_id(e, sid), "a": paths[e["lead"]], "a_span": [e["from"], e["to"]],
                        "b": paths[sid], "b_span": [max(song["from"] - pad, 0.0), min(song["to"] + pad, lengths[sid])],
                        "medium": src.get("preset") or "", "group": f"{e['lead']}>{sid}"})
    return out


def audio_paths(ctx, project_folder, project, app_settings, ids):
    return {sid: matrix_job.source_audio(ctx, project_folder, project, sid, app_settings)[1] for sid in ids}


def measure(ctx, project_folder, project, app_settings):
    """{song key: {source id: pair}} for every candidate layer. What is already measured is kept."""
    entries, lists = songs(project)
    ctx.status("Bringing the recordings up to date")
    paths = audio_paths(ctx, project_folder, project, app_settings, lists)
    lengths = {sid: working_file.frames(p) / project["sample_rate"] for sid, p in paths.items()}
    wanted = _wanted(project, entries, lists, paths, lengths)
    pairs = beat_map_job.run(ctx, project_folder, project, wanted) if wanted else {}
    return entries, paths, {e["key"]: {sid: pairs[set_builder.pair_id(e, sid)] for sid in set_builder.candidates(e)} for e in entries}


def quiet_vocal(ctx, project_folder, project, sid, path, app_settings):
    """The recording with its singer turned down in the centre, for a room layer (AI build only)."""
    if not can_lower_vocal(app_settings):
        return path, False
    cfg = (app_settings or {}).get("demucs") or {}
    key = hashlib.sha256(json.dumps([Path(path).name, cfg.get("model"), constants.ROOM_VOCAL_DB]).encode()).hexdigest()[:20]
    out = project_store.cache_dir(project_folder) / f"singer{sid}_{key}.npy"
    if not out.exists():
        ctx.status(f"Turning down the singer in Recording {sid} (slow: about as long as the show, or longer)")
        stage_stems.lower_centre_vocal(path, out, project["sample_rate"], cfg, ctx.progress)
    return str(out), True


def can_lower_vocal(app_settings):
    cfg = (app_settings or {}).get("demucs") or {}
    return stage_stems.available() or (cfg.get("mode") == "external" and bool(cfg.get("command")))


def _lufs_on(x, weight, sr):
    on = weight > 0.99
    return float(analyze_loudness.integrated_lufs(x[on], sr)) if on.sum() > 5 * sr else float("nan")


def _under(lead, layer, weight, level_db, sr):
    """A layer under the lead: level against it, no low end, a bit wider."""
    gap = _lufs_on(lead, weight, sr) - _lufs_on(layer, weight, sr)
    if not np.isfinite(gap):
        return None
    hp = signal.butter(4, constants.SET_LAYER_HIGHPASS_HZ, "highpass", fs=sr, output="sos")
    y = signal.sosfiltfilt(hp, layer, axis=0).astype(np.float32) * np.float32(10 ** ((gap + level_db) / 20))
    return matrix_blend.widen(y, constants.SET_LAYER_WIDTH) * weight[:, None]


def _room(lead, b, pair, weight, layer, sr):
    """(the treated room on the song, its tail after the song or None, level against the lead in dB)."""
    late = int(constants.ROOM_DELAY_MS * sr / 1000)
    room = room_layer.treat(layer, sr) * weight[:, None]
    level = _lufs_on(lead, weight, sr) - _lufs_on(room, weight, sr)
    last = pair["parts"][-1]
    if "offset" in last:                            # at one shift the crowd after the song can stay on
        end = int(round(last["end"] * sr))
        at = end + int(round(last["offset"] * sr))
        n = min(len(lead) - end, len(b) - at)
        if n > 2 * sr:
            n = min(n, int(room_layer.crowd_until(b[at:], sr, n / sr) * sr))
        if n > 2 * sr:
            fade = int(constants.BEAT_FADE_S * sr)
            tail = room_layer.treat(np.asarray(b[at - fade:at + n], dtype=np.float32), sr)
            tail[:fade] *= np.linspace(0, 1, fade, dtype=np.float32)[:, None]
            g = room_layer.after_song_gain(lead[end - fade:end + n], sr, float(analyze_loudness.integrated_lufs(lead, sr)))
            out = min(int(1.5 * sr), n // 2)
            tail *= (10 ** (g / 20)).astype(np.float32)[:, None]
            tail[-out:] *= np.linspace(1, 0, out, dtype=np.float32)[:, None]
            room[end - fade:end + n] += tail
            weight = weight.copy()
    return np.concatenate([np.zeros((late, 2), dtype=np.float32), room[:-late]]), level if np.isfinite(level) else None


def _read(path, sr, start, end):
    x = working_file.open_read(path)
    return np.asarray(x[max(int(round(start * sr)), 0):min(int(round(end * sr)), x.shape[0])], dtype=np.float32)


def build(ctx, project_folder, project, app_settings, force=False):
    """{'output': path}. A set that is already there with these settings is reused."""
    s = set_builder.settings(project)
    sr = project["sample_rate"]
    ms = project["matrix_settings"]
    sub = matrix_job._Sub(ctx, ctx.sub(0.0, 0.7))
    entries, paths, pairs = measure(sub, project_folder, project, app_settings)
    if not entries:
        raise ValueError("The set has no songs. Give the recordings a song list first.")
    room = s["mode"] == "room"
    count = 1 if room else len(s["levels_db"])
    rank = weights(project)
    chosen = {e["key"]: set_builder.choose_layers(e, pairs[e["key"]], rank, count) for e in entries}
    placed, total = set_joins.layout(entries, sr)
    lowered = False
    layer_paths = dict(paths)
    if room and s["lower_vocal"]:
        for sid in {sid for picks in chosen.values() for sid, _ in picks}:
            layer_paths[sid], lowered = quiet_vocal(matrix_job._Sub(ctx, ctx.sub(0.7, 0.1)), project_folder, project, sid,
                                                    paths[sid], app_settings)
    key = hashlib.sha256(json.dumps([
        constants.APP_VERSION, s["mode"], s["levels_db"], s.get("room_db"), lowered,
        [[p["key"], p["lead"], p["source_frame"], p["frames"], p["fade"], Path(paths[p["lead"]]).name,
          [[sid, pr["signature"], Path(layer_paths[sid]).name] for sid, pr in chosen[p["key"]]]] for p in placed]],
        default=str).encode()).hexdigest()[:20]
    cache = project_store.cache_dir(project_folder)
    out_path = cache / f"set_{key}.npy"
    notes_path = cache / f"set_{key}.json"
    if force or not (out_path.exists() and notes_path.exists()):
        for old in cache.glob("set_*.np*"):
            old.unlink(missing_ok=True)
        notes = _render(matrix_job._Sub(ctx, ctx.sub(0.8, 0.2)), placed, total, chosen, paths, layer_paths, s, sr, out_path)
        notes_path.write_text(json.dumps(notes))
    notes = json.loads(notes_path.read_text())
    _record(project, placed, chosen, pairs, notes, total, sr, lowered)
    ms["output"] = str(out_path)
    ms["start_shift_s"] = 0.0
    ms.pop("final_runs", None)
    project_store.save(project_folder, project)
    ctx.progress(1.0)
    return {"output": str(out_path)}


def _render(ctx, placed, total, chosen, paths, layer_paths, s, sr, out_path):
    """Write the set. Returns {song key: {"width_before", "corr_before", "width_after", "corr_after"}}."""
    room = s["mode"] == "room"
    levels = [None] * len(placed)

    def layered(i, lead):
        """The room of song i and its level against the lead, or the layers under it."""
        p = placed[i]
        for sid, pair in chosen[p["key"]][:1]:
            x = working_file.open_read(layer_paths[sid])
            b = x[int(round(pair["b_from"] * sr)):]
            seg = np.asarray(b[:int((pair["len_a"] + 90) * sr)], dtype=np.float32)
            y, w = song_pair.render(pair, seg, sr, len(lead))
            return _room(lead, seg, pair, w, y, sr)
        return None, None
    if room:                                        # one level for the whole night needs every song's first
        for i, p in enumerate(placed):
            ctx.status(f"Measuring the room: {p['title']}")
            lead = _read(paths[p["lead"]], sr, p["from"], p["to"])
            levels[i] = layered(i, lead)[1]
            ctx.progress(0.4 * (i + 1) / len(placed))
        want = float(s.get("room_db") or constants.ROOM_LEVEL_DB)
        levels = [v + want for v in room_layer.steady_levels(levels)]
    writer = set_joins.SetWriter(out_path, placed, total)
    notes = {}
    for i, p in enumerate(placed):
        ctx.status(f"Putting the set together: {p['title']}")
        n = p["frames"]
        src = working_file.open_read(paths[p["lead"]])
        lead = np.zeros((n, 2), dtype=np.float32)
        got = np.asarray(src[p["source_frame"]:p["source_frame"] + n], dtype=np.float32)
        lead[:len(got)] = got
        mix = lead
        if room:
            layer, _ = layered(i, lead)
            before = int(min(room_layer.CONTEXT_S * sr, p["source_frame"]))
            ctx_audio = np.concatenate([np.asarray(src[p["source_frame"] - before:p["source_frame"]], dtype=np.float32), lead])
            mix = room_layer.open_lead(ctx_audio, sr)[before:]
            if layer is not None:
                mix = mix + layer * np.float32(10 ** (levels[i] / 20))
        else:
            for level, (sid, pair) in zip(s["levels_db"], chosen[p["key"]]):
                x = working_file.open_read(layer_paths[sid])
                b0 = int(round(pair["b_from"] * sr))
                y, w = song_pair.render(pair, np.asarray(x[b0:b0 + int((pair["len_a"] + 90) * sr)], dtype=np.float32), sr, n)
                add = _under(lead, y, w, float(level), sr)
                if add is not None:
                    mix = mix + add
        writer.add(i, mix)
        w0, c0 = room_layer.width(lead)
        w1, c1 = room_layer.width(mix)
        notes[p["key"]] = {"width": [round(w0, 3), round(w1, 3)], "corr": [round(c0, 3), round(c1, 3)]}
        ctx.progress((0.4 if room else 0.0) + (0.6 if room else 1.0) * (i + 1) / len(placed))
    writer.finish()
    return notes


def _record(project, placed, chosen, pairs, notes, total, sr, lowered):
    """What plays where, the track marks, and the report lines."""
    ms = project["matrix_settings"]
    s = set_builder.settings(project)
    cover, rows, marks = {}, [], []
    old = {m.get("set_key"): m for m in project.get("markers") or [] if m.get("set_key")}
    for i, p in enumerate(placed):
        start = p["boundary"] / sr
        end = placed[i + 1]["boundary"] / sr if i + 1 < len(placed) else total / sr
        cover.setdefault(p["lead"], []).append([round(start, 4), round(end, 4)])
        layers = []
        for level, (sid, pair) in zip(s["levels_db"] if s["mode"] != "room" else [s.get("room_db") or constants.ROOM_LEVEL_DB], chosen[p["key"]]):
            spans = [[round(p["at"] / sr + a, 4), round(p["at"] / sr + b, 4)] for a, b in song_pair.covered(pair, p["frames"], sr)]
            cover.setdefault(sid, []).extend(spans)
            layers.append({"source": sid, "coverage": pair["coverage"], "median_ms": pair["median_ms"], "p90_ms": pair["p90_ms"],
                           "kind": pair["kind"], "level_db": level, "spans": spans})
        rows.append({"key": p["key"], "title": p["title"], "lead": p["lead"], "start": round(start, 4), "end": round(end, 4),
                     "layers": layers, "join": "fade" if p["fade"] else ("start" if i == 0 else "native"),
                     "playback": p["playback"], "own_version": p["own_version"], **notes.get(p["key"], {})})
        m = dict(old.get(p["key"]) or {"title": p["title"], "number": None})
        m.update(t=start, set_key=p["key"])
        if p["playback"]:
            m.setdefault("quiet", True)
        marks.append(m)
    ms["coverage"] = {str(k): v for k, v in cover.items()}
    ms["set_songs"] = rows
    ms["set_report"] = report_lines(project, rows, pairs, lowered)
    project["markers"] = marks
    project["splits_enabled"] = True
    from aud_2_sbd.core import split_markers
    split_markers.renumber(project["markers"])


def report_lines(project, rows, pairs, lowered):
    names = track_coverage.labels(project)
    dated = {s["id"]: names[s["id"]] + (f" ({s['show_date']})" if s.get("show_date") else "") for s in project["sources"]}
    s = set_builder.settings(project)
    leads = sorted({r["lead"] for r in rows})
    out = ["Set: put together song by song from different shows. " +
           (f"{dated[leads[0]]} leads every song" if len(leads) == 1 else "Leads: " + "; ".join(
               f"{dated[sid]}: {', '.join(r['title'] for r in rows if r['lead'] == sid)}" for sid in leads))]
    if s["mode"] == "room":
        after = [r["corr"] for r in rows if r.get("corr") and r["layers"]]
        text = f"Room: the other night around the lead, {room_layer.describe({'level_db': s.get('room_db') or constants.ROOM_LEVEL_DB})}"
        if after:
            text += (f"; left/right correlation from {np.median([c[0] for c in after]):.2f} to {np.median([c[1] for c in after]):.2f} "
                     f"at the median")
        text += (f"; its singer is {-constants.ROOM_VOCAL_DB:g} dB down in the centre, a faint trace of the second voice can remain"
                 if lowered else "; its singer was not turned down, so two voices can be heard in places")
        out.append(text)
        holes = []
        for r in rows:
            covered = [x for ly in r["layers"] for x in ly["spans"]]
            if covered:                             # after the last bar the room's crowd goes on by itself
                holes += [(r["title"], h) for h in room_layer.holes(covered, r["start"], max(b for _, b in covered))]
        if holes:
            out.append("Bars with no room under them: " + ", ".join(f"{t} ({b - a:.0f} s)" for t, (a, b) in holes))
    for r in rows:
        if not r["layers"]:
            continue
        bits = []
        for ly in r["layers"]:
            how = "one fixed shift" if ly["kind"] == "shift" else "stretched to the beats"
            acc = f", beats within {ly['median_ms']:g} ms at the median, {ly['p90_ms']:g} ms for 90%" if ly["median_ms"] is not None else ""
            bits.append(f"{names[ly['source']]} {100 * ly['coverage']:.0f}% ({how}{acc})")
        out.append(f"Layers in {r['title']}: " + "; ".join(bits))
    turned = [(k, sid, song_pair.verdict(p)[1]) for k, group in pairs.items() for sid, p in group.items() if song_pair.verdict(p)[0] == "no"]
    if turned:
        titles = {r["key"]: r["title"] for r in rows}
        out.append("Not used: " + "; ".join(f"{titles.get(k, k)} from {names[sid]} ({why})" for k, sid, why in turned))
    fades = [r["title"] for r in rows if r["join"] == "fade"]
    if fades:
        out.append(f"Joins: {constants.SET_CROSSFADE_S:g} s crossfade into " + ", ".join(fades) + "; every other song follows on its own recording")
    return out
