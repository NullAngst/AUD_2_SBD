"""Measure every song pair of a set, two at a time.

Each pair is one small file in the project's cache, written as soon as it is done. A pair that fails is
noted and skipped, an interrupted run picks up where it stopped, and one pair can be measured again
alone (forget it first). The finished maps are also kept in the project folder (set_pairs.json), so
clearing the cache or making a template does not cost the measuring.
"""
import hashlib
import json
import os
import traceback
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import numpy as np

from aud_2_sbd import constants
from aud_2_sbd.core import pitch_offset, project_store, song_pair, working_file

PAD_S = constants.LOCATE_PAD_S
MAPS_FILE = "set_pairs.json"


def maps_path(project_folder):
    return Path(project_folder) / MAPS_FILE


def load_maps(project_folder):
    try:
        return json.loads(maps_path(project_folder).read_text())
    except (OSError, json.JSONDecodeError):
        return {}


def save_maps(project_folder, maps):
    maps_path(project_folder).write_text(json.dumps(maps))


def forget(project_folder, pair_ids):
    maps = load_maps(project_folder)
    for p in pair_ids:
        maps.pop(p, None)
    save_maps(project_folder, maps)


def _span(path, sr, start, end):
    x = working_file.open_read(path)
    return x[max(int(round(start * sr)), 0):min(int(round(end * sr)), x.shape[0])]


def _pitch(args):
    a_path, b_path, sr, a_span, b_span = args
    a, b = _span(a_path, sr, *a_span), _span(b_path, sr, *b_span)
    return pitch_offset.pairwise(pitch_offset.partials(pitch_offset.to_rate(a, sr)),
                                 pitch_offset.partials(pitch_offset.to_rate(b, sr)))


def _measure(args):
    a_path, b_path, sr, a_span, b_span, cents, out_file = args
    a, b = np.asarray(_span(a_path, sr, *a_span)), np.asarray(_span(b_path, sr, *b_span))
    pair = song_pair.measure(a, b, sr, cents)
    pair["b_from"] = b_span[0]
    tmp = Path(out_file).with_suffix(".tmp")
    tmp.write_text(json.dumps(pair))
    tmp.replace(out_file)
    return pair


def _recheck(args):
    a_path, b_path, sr, a_span, b_span, pair = args
    a, b = np.asarray(_span(a_path, sr, *a_span)), np.asarray(_span(b_path, sr, *b_span))
    return dict(song_pair.recheck(pair, a, b, sr), b_from=b_span[0])


def _pool(ctx, fn, jobs, label, base, span, on_result):
    """Run fn over {id: args} in SET_WORKERS processes; failures go to on_result as an Exception."""
    done = 0
    workers = min(constants.SET_WORKERS, os.cpu_count() or 1, max(len(jobs), 1))
    with ProcessPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(fn, args): k for k, args in jobs.items()}
        try:
            for f in as_completed(futures):
                try:
                    on_result(futures[f], f.result())
                except Exception as e:  # noqa: BLE001 - one bad pair must not stop the set
                    traceback.print_exc()
                    on_result(futures[f], e)
                done += 1
                ctx.status(f"{label}: {done} of {len(jobs)}")
                ctx.progress(base + span * done / len(jobs))
        except BaseException:
            for f in futures:
                f.cancel()
            raise


def run(ctx, project_folder, project, wanted):
    """wanted: [{"id", "a" (path), "a_span", "b" (path), "b_span", "medium", "group"}] in seconds of each
    recording. group: pairs of the same two recordings, whose pitch offsets are settled together. Returns
    {id: pair}; a pair that failed has kind "none" and an "error"."""
    sr = project["sample_rate"]
    cache = project_store.cache_dir(project_folder) / "pairs"
    cache.mkdir(parents=True, exist_ok=True)
    maps = load_maps(project_folder)
    signature = {w["id"]: hashlib.sha256(json.dumps([Path(w["a"]).name, w["a_span"], Path(w["b"]).name, w["b_span"],
                                                     w["medium"]]).encode()).hexdigest()[:20] for w in wanted}
    known = {w["id"]: (w["a"], w["b"], sr, w["a_span"], w["b_span"], maps[w["id"]]) for w in wanted
             if (maps.get(w["id"]) or {}).get("template")}
    if known:
        def moved(k, r):
            maps[k] = {} if isinstance(r, Exception) else dict(r, signature=signature[k], template=False)
        _pool(ctx, _recheck, known, "Checking the template's song pairs", 0.0, 1.0, moved)
        save_maps(project_folder, maps)
    todo = [w for w in wanted if (maps.get(w["id"]) or {}).get("signature") != signature[w["id"]]]
    if todo:
        cents = {}
        _pool(ctx, _pitch, {w["id"]: (w["a"], w["b"], sr, w["a_span"], w["b_span"]) for w in todo},
              "Measuring pitch", 0.0, 0.1, lambda k, r: cents.__setitem__(k, (0.0, 0.0) if isinstance(r, Exception) else r))
        use = {}
        for group in {w["group"] for w in todo}:
            ids = [w["id"] for w in todo if w["group"] == group]
            medium = next(w["medium"] for w in todo if w["group"] == group)
            settled, flags = pitch_offset.settle([cents[i][0] for i in ids], [cents[i][1] for i in ids], medium)
            use.update({i: (c, f, cents[i]) for i, c, f in zip(ids, settled, flags)})

        def keep(k, r):
            if isinstance(r, Exception):
                r = {"kind": "none", "coverage": 0.0, "median_ms": None, "p90_ms": None, "parts": [], "cents": 0.0,
                     "error": f"{type(r).__name__}: {r}"}
            r.update(signature=signature[k], pitch_flag=use[k][1], pitch_read=round(use[k][2][0], 1))
            maps[k] = r
            save_maps(project_folder, maps)
        jobs = {}
        for w in todo:
            out_file = cache / f"{signature[w['id']]}.json"
            if out_file.exists():
                keep(w["id"], json.loads(out_file.read_text()))
            else:
                jobs[w["id"]] = (w["a"], w["b"], sr, w["a_span"], w["b_span"], use[w["id"]][0], str(out_file))
        if jobs:
            _pool(ctx, _measure, jobs, "Matching songs beat by beat", 0.1, 0.9, keep)
    return {w["id"]: maps[w["id"]] for w in wanted}
