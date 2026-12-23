"""The report .txt next to an export, laid out like the release info template.

70-character rule lines and a centered title, header fields dot-padded to the colon, then a
tracklist where each track carries its SHA-256, which recordings play in it, and its loudness
and true peak before and after the cleanup chain. A Notes section at the end says what was done
to the whole show: the matrix and lineup, the chain, leveling, output format, how the tracks
were cut, and how the files were verified.
"""
import textwrap

import numpy as np

from aud_2_sbd import constants

WIDTH = 70
LABEL_WIDTH = 21


def track_time(seconds):
    """3:53 style."""
    s = int(round(seconds))
    return f"{s // 60}:{s % 60:02d}"


def disc_time(seconds):
    """MM:SS with minutes past 60 allowed."""
    s = int(round(seconds))
    return f"{s // 60:02d}:{s % 60:02d}"


def total_time(seconds):
    s = int(round(seconds))
    return f"{s // 3600:02d}:{(s % 3600) // 60:02d}:{s % 60:02d}"


def field(label, value):
    lead = label.ljust(LABEL_WIDTH, ".") + ": "
    lines = textwrap.wrap(str(value), WIDTH - len(lead)) or [""]
    return "\n".join([lead + lines[0]] + [" " * len(lead) + ln for ln in lines[1:]])


def banner(text):
    rule = "=" * WIDTH
    return [rule, text.center(WIDTH).rstrip(), rule, ""]


def disc_header(n, disc):
    parts = [p for p in (disc.get("subtitle"), disc.get("venue"), disc.get("city"), disc.get("region"), disc.get("date")) if p]
    return f"Disc {n}: " + ", ".join(parts) if parts else f"Disc {n}"


def db(x, unit):
    return f"{x:.1f} {unit}" if _finite(x) else "-"


def _finite(x):
    return x is not None and np.isfinite(x)


def track_lines(t):
    """The indented lines under one track. t: dict with sha256, sources, lufs_in, lufs_out, lra,
    tp_in, tp_out (any may be missing)."""
    out = []
    if t.get("sha256"):
        out.append(f"  SHA256: {t['sha256']}")
    if t.get("sources"):
        out.append(f"  Sources: {t['sources']}")
    if _finite(t.get("lufs_out")):
        line = "  Loudness: "
        if _finite(t.get("lufs_in")):
            line += f"{db(t['lufs_in'], 'LUFS')} -> "
        line += db(t["lufs_out"], "LUFS")
        if _finite(t.get("lufs_in")) and _finite(t["lufs_out"]):
            gain = round(t["lufs_out"] - t["lufs_in"], 1) + 0.0     # + 0.0 turns -0.0 into 0.0
            line += f" (gain {gain:+.1f} dB)"
        if _finite(t.get("lra")):
            line += f", LRA {t['lra']:.1f} LU"
        out.append(line)
    if _finite(t.get("tp_out")):
        line = "  True peak: "
        if _finite(t.get("tp_in")):
            line += f"{t['tp_in']:.2f} dBTP -> "
        out.append(line + f"{t['tp_out']:.2f} dBTP")
    return out


def render(tags, discs, fmt_label, lineage="", notes_lines=(), whole=None):
    """tags: artist, album, notes. discs: [{venue, city, region, date, tracks: [dict(title,
    seconds, ...track_lines keys)]}]. whole: the same dict for the full-show file, listed when
    there are no split tracks. notes_lines: "Key: value" lines for the Notes section."""
    artist = tags.get("artist") or "Unknown Artist"
    album = tags.get("album") or "Untitled"
    n_tracks = sum(len(d["tracks"]) for d in discs)
    disc_times = [sum(t["seconds"] for t in d["tracks"]) for d in discs]
    total = sum(disc_times)
    if len(discs) > 1:
        runtime = ", ".join(f"Disc {i + 1} ({disc_time(t)})" for i, t in enumerate(disc_times))
        runtime += f", Total ({total_time(total)})"
    else:
        runtime = total_time(total)
    out = banner(f"{artist} - {album}")
    out += [field("Artist", artist), field("Album", album), field("Format", tags.get("format") or fmt_label)]
    out.append(field("Includes", f"{len(discs)} Disc{'s' if len(discs) != 1 else ''}, {n_tracks} "
                                 f"Track{'s' if n_tracks != 1 else ''}"))
    if lineage:
        out.append(field("Lineage", lineage))
    for label, key in (("Label", "label"), ("Catalogue number", "catalognumber"), ("Tour", "tour"), ("Support", "support"),
                       ("Occasion", "occasion"), ("Released", "releasedate")):
        if tags.get(key):
            out.append(field(label, tags[key]))
    out += [field("Runtime", runtime), ""]
    out += banner("Tracklisting")
    for i, d in enumerate(discs, start=1):
        if len(discs) > 1 or disc_header(i, d) != f"Disc {i}":
            out += ["-" * WIDTH, disc_header(i, d), "-" * WIDTH]
        for k, t in enumerate(d["tracks"], start=1):
            out.append(f"{k:02d}. {t['title']} - {track_time(t['seconds'])}")
            out += track_lines(t)
        out.append("")
    if whole:
        out += ["Full show: " + whole["title"] + " - " + total_time(whole["seconds"])]
        out += track_lines(whole)
        out.append("")
    out += banner("Notes")
    if tags.get("notes", "").strip():
        out += textwrap.wrap(tags["notes"].strip(), WIDTH) + [""]
    out += list(notes_lines)
    return "\n".join(out).rstrip() + "\n"


def format_label(fmt, depth, sr):
    return f"Digital, {fmt} {depth}-bit / {sr / 1000:g} kHz"


def lineage_line(project, fmt, depth, sr, user_lineage=""):
    """The user's lineage, then what this app did, ending at the output format."""
    srcs = project["sources"]
    if project.get("matrix"):
        what = "Matrix of " + " + ".join(f"Source {s['id']} {s.get('label') or s['type']}" for s in srcs)
    else:
        what = (srcs[0].get("label") or srcs[0]["type"]) if srcs else "Source"
    head = user_lineage.strip() or what
    native = project.get("sample_rate") or sr
    rate = f" -> {native / 1000:g} kHz to {sr / 1000:g} kHz (soxr VHQ)" if native != sr else ""
    return f"{head} -> {constants.APP_NAME}{rate} -> {fmt} {depth}-bit / {sr / 1000:g} kHz"


def describe_stage(spec, values):
    """'Name (label value unit, ...)' with only the settings that differ from the defaults."""
    changed = []
    for p in spec.params:
        if p.kind not in ("float", "int", "bool", "choice") or p.key not in values:
            continue
        v = values[p.key]
        if v == p.default:
            continue
        if p.kind == "bool":
            changed.append(f"{p.label.lower()} {'on' if v else 'off'}")
        elif p.kind == "choice":
            changed.append(f"{p.label.lower()} {v}")
        else:
            changed.append(f"{p.label.lower()} {float(v):g}{(' ' + p.unit) if p.unit else ''}")
    return spec.name + (f" ({', '.join(changed)})" if changed else " (defaults)")
