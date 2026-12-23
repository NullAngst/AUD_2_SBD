"""Repairs to a recording's files before anything else sees them: split, join, cut a stretch, trim.

Files arrive badly cut: two songs in one file, one song in two, minutes of dead air before an
encore, a last file that runs on while the hall empties. A repair is a line in the project, never a
change to a file, so every one can be taken back:

- {"kind": "split", "at": t}: a new file starts at t
- {"kind": "join", "at": t}: the file edge nearest t goes away; the audio is untouched
- {"kind": "cut", "start": a, "end": b, "fade_s": f}: fade out over the last f seconds before a, drop
  everything up to b. A cut to the end of a file trims it; "in_s" fades in over the first seconds after
  b, for a recording that is made to start later

Times are seconds in the recording as it was imported (its files end to end), so repairs do not
depend on each other's order. pieces() is what the lineup and everything after it uses as the files.
"""
import numpy as np

from aud_2_sbd import constants
from aud_2_sbd.core import working_file


def edits(src):
    return src.get("edits") or []


def _cuts(src, sr, total):
    """[(start frame, end frame, fade-out frames, fade-in frames)], in order, overlaps merged."""
    out = []
    for e in sorted((e for e in edits(src) if e["kind"] == "cut"), key=lambda e: e["start"]):
        a, b = int(round(e["start"] * sr)), min(int(round(e["end"] * sr)), total)
        fade = int(round(e.get("fade_s", constants.EDIT_FADE_S) * sr))
        rise = int(round(e.get("in_s", 0.0) * sr))
        if b <= a:
            continue
        if out and a <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], b), out[-1][2], max(out[-1][3], rise))
        else:
            out.append((max(a, 0), b, fade, rise))
    return out


def _edges(src, sr):
    """Frames where a file starts, after splits and joins, in imported time."""
    files = src.get("files") or []
    edges = [int(n) for n in np.concatenate([[0], np.cumsum([f["frames"] for f in files])])]
    total = edges[-1]
    inner = set(edges[1:-1])
    for e in edits(src):
        if e["kind"] == "split" and 0 < round(e["at"] * sr) < total:
            inner.add(int(round(e["at"] * sr)))
    for e in edits(src):
        if e["kind"] == "join" and inner:
            inner.discard(min(inner, key=lambda f: abs(f - e["at"] * sr)))
    return [0] + sorted(inner) + [total]


def _kept(a, b, cuts):
    """Frames left of a..b."""
    return (b - a) - sum(max(0, min(b, c1) - max(a, c0)) for c0, c1, *_ in cuts)


def pieces(src, sr=None):
    """The recording's files as repaired: copies of the import records with the new lengths. Files a cut
    leaves empty are gone. sr is only needed when there are repairs (kept in src by apply_times)."""
    files = src.get("files") or []
    if not edits(src):
        return files
    sr = sr or src["edit_rate"]
    edges = _edges(src, sr)
    cuts = _cuts(src, sr, edges[-1])
    starts = np.concatenate([[0], np.cumsum([f["frames"] for f in files])])
    out, pos = [], 0
    for a, b in zip(edges, edges[1:]):
        n = _kept(a, b, cuts)
        if n <= 0:
            continue
        rec = files[int(np.clip(np.searchsorted(starts, a, side="right") - 1, 0, len(files) - 1))]
        out.append(dict(rec, frames=int(n), start_frame=int(pos), imported_at=a / sr, imported_to=b / sr))
        pos += n
    return out


def add(src, edit, sr):
    src["edit_rate"] = int(sr)
    src.setdefault("edits", []).append(dict(edit))
    return pieces(src)


def remove(src, index):
    src["edits"].pop(index)


def map_time(src, t, sr, total=None):
    """Imported time to repaired time; a time inside a cut lands where the cut is."""
    total = total if total is not None else _edges(src, sr)[-1]
    f = int(round(t * sr))
    return _kept(0, min(f, total), _cuts(src, sr, total)) / sr


def to_imported(src, t, sr):
    """Repaired time back to imported time (what the user points at on the repaired waveform)."""
    f = int(round(t * sr))
    for a, b, *_ in _cuts(src, sr, _edges(src, sr)[-1]):
        if f >= a:
            f += b - a
    return f / sr


def apply(audio, out_path, src, sr, progress=None):
    """The repaired audio as a new working file."""
    total = audio.shape[0]
    cuts = _cuts(src, sr, total)
    out, tmp = working_file.create(out_path, _kept(0, total, cuts), audio.shape[1])
    pos, at, rise = 0, 0, 0
    for a, b, fade, after in cuts + [(total, total, 0, 0)]:
        for i in range(at, a, 1 << 20):
            j = min(i + (1 << 20), a)
            block = np.array(audio[i:j], dtype=np.float32)
            if fade and j > a - fade:
                g = np.clip((a - np.arange(i, j)) / fade, 0, 1)
                block *= np.sin(g * np.pi / 2).astype(np.float32)[:, None]
            if rise and i < at + rise:
                g = np.clip((np.arange(i, j) - at) / rise, 0, 1)
                block *= np.sin(g * np.pi / 2).astype(np.float32)[:, None]
            out[pos:pos + (j - i)] = block
            pos += j - i
            if progress:
                progress(j / max(total, 1))
        at, rise = b, after
    return working_file.finish(out, tmp, out_path)


def quietest(audio, sr, start_s, end_s):
    """Middle of the quietest EDIT_QUIET_WINDOW_S between two times: where to split a file holding two songs."""
    a, b = max(int(start_s * sr), 0), min(int(end_s * sr), audio.shape[0])
    hop = max(int(0.05 * sr), 1)
    n = (b - a) // hop
    width = max(int(constants.EDIT_QUIET_WINDOW_S / 0.05), 1)
    if n < 2:
        return (start_s + end_s) / 2
    power = np.array([np.mean(np.asarray(audio[a + i * hop:a + (i + 1) * hop], dtype=np.float32) ** 2) for i in range(n)])
    width = min(width, n)
    k = int(np.argmin(np.convolve(power, np.ones(width), "valid")))
    return (a + (k + width / 2) * hop) / sr


def report_lines(src, sr):
    """One plain line per repair, for the report."""
    out = []
    for e in edits(src):
        if e["kind"] == "cut":
            gone = _clock(e["end"] - e["start"])
            if e["start"] <= 0 and e.get("in_s"):
                out.append(f"{gone} left off the start, with a {e['in_s']:g} s fade in")
            else:
                out.append(f"{gone} cut at {_clock(e['start'])}, with a {e.get('fade_s', constants.EDIT_FADE_S):g} s fade")
        elif e["kind"] == "split":
            out.append(f"split at {_clock(e['at'])}")
        else:
            out.append(f"two parts joined at {_clock(e['at'])}")
    return out


def _clock(s):
    s = int(round(s))
    return f"{s // 3600}:{(s % 3600) // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"
