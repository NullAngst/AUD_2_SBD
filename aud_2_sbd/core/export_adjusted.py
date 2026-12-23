"""Adjusted source output: each non-master source on its own, fully corrected, on the matrix clock.

Every file keeps its original name and starts at sample 0 of the matrix timeline (silence until
its own audio begins), so it lines up with the matrix from the first sample in any editor.
SBD sources go to Adjusted SBD/Source N, AUD and video sources to Adjusted AUD/Source N.
"""
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy import signal

from aud_2_sbd.core import export_dither, source_slots, tag_writer


def file_spans(runs, sr):
    """{file index: (start_frame, end_frame)} on the timeline, from each run's knots and file lengths.

    A file normally sits whole inside one run. A cut placed by hand can fall inside a file, so
    each end of a file is mapped through whichever run covers that moment. Runs that carry
    file_starts (manual lineup) give each file's start in source time; others are laid end to
    end from the run's first knot."""
    files = {}
    for r in runs:
        starts = r.get("file_starts")
        t = r["knots_t"][0]
        for n, (fi, length) in enumerate(zip(r["files"], r["file_lengths"])):
            start = starts[n] if starts else t
            files.setdefault(fi, (start, length))
            t += length
    spans = {}
    for fi, (start, length) in files.items():
        v0, v1 = _map(runs, start, at_start=True), _map(runs, start + length, at_start=False)
        spans[fi] = (int(round(v0 * sr)), int(round(v1 * sr)))
    return spans


def _map(runs, t, at_start):
    """Timeline time of source time t, through the run that covers t (else the nearest run).
    On a boundary between two runs, a file's start belongs to the run that begins there and its
    end to the run that ends there."""
    best, best_d = None, None
    for r in runs:
        kt = r["knots_t"]
        inside = kt[0] <= t < kt[-1] if at_start else kt[0] < t <= kt[-1]
        d = 0.0 if inside else min(abs(t - kt[0]), abs(t - kt[-1])) + 1e-9
        if best is None or d < best_d:
            best, best_d = r, d
    return float(np.interp(t, best["knots_t"], best["knots_v"]))


def _processed(audio, weight, i, j, match_fir):
    x = np.asarray(audio[i:j], dtype=np.float32) * np.asarray(weight[i:j, 0])[:, None]
    if match_fir is None:
        return x
    m = len(match_fir)
    a0, a1 = max(0, i - m), min(audio.shape[0], j + m)
    ctx = np.asarray(audio[a0:a1], dtype=np.float32)
    y = np.stack([signal.oaconvolve(ctx[:, c], match_fir, mode="same") for c in range(ctx.shape[1])], axis=1)
    return y[i - a0:i - a0 + (j - i)] * np.asarray(weight[i:j, 0])[:, None]


def safe_gain(audio, weight, spans, match_fir, gain, ceiling_db=-1.5, block=1 << 20):
    """Loudness matching can push peaks past full scale; lower the gain until the peak sits at the ceiling."""
    peak = 0.0
    for s0, s1 in spans.values():
        for i in range(max(s0, 0), min(s1, audio.shape[0]), block):
            j = min(i + block, s1, audio.shape[0])
            peak = max(peak, float(np.max(np.abs(_processed(audio, weight, i, j, match_fir)))))
    limit = 10 ** (ceiling_db / 20)
    return min(gain, limit / peak) if peak * gain > limit else gain


def write_source(project_folder, source, audio, weight, runs, sr, file_records, fmt, depth, tags, match_fir=None,
                 gain=1.0, progress=None):
    folder = Path(project_folder) / source_slots.adjusted_folder_name(source["type"]) / f"Source {source['id']}"
    folder.mkdir(parents=True, exist_ok=True)
    spans = file_spans(runs, sr)
    gain = safe_gain(audio, weight, spans, match_fir, gain)
    written = []
    for n, (fi, (s0, s1)) in enumerate(sorted(spans.items())):
        rec = file_records[fi]
        ext = ".flac" if fmt == "FLAC" else ".wav"
        out = folder / (Path(rec["original"]).stem + ext)
        subtype = export_dither.subtype(fmt, depth)
        with sf.SoundFile(out, "w", sr, audio.shape[1], subtype=subtype, format=fmt) as f:
            block = 1 << 20
            rng = np.random.default_rng(fi)
            pad = max(s0, 0)
            for i in range(0, pad, block):
                f.write(np.zeros((min(block, pad - i), audio.shape[1]), dtype=np.float32))
            for i in range(max(s0, 0), min(s1, audio.shape[0]), block):
                j = min(i + block, s1, audio.shape[0])
                x = _processed(audio, weight, i, j, match_fir) * gain
                f.write(export_dither.apply(x, depth, rng, fmt))
        tag_writer.write(out, dict(tags, title=Path(rec["original"]).stem,
                                   source=source.get("label") or source["type"], comment=f"Adjusted to the matrix clock, Source {source['id']}"))
        written.append(out)
        if progress:
            progress((n + 1) / len(spans))
    return written
