"""The info .txt next to an export, laid out like the release info template.

70-character rule lines, a centered title, field labels dot-padded to the colon, notes wrapped
under the value column, and a tracklist per disc with a disc header line. Track lengths go in
parentheses after each title.
"""
import textwrap

from aud_2_sbd import constants

WIDTH = 70
LABEL_WIDTH = 21


def track_time(seconds):
    """3:53 style, as in the template's tracklist."""
    s = int(round(seconds))
    return f"{s // 60}:{s % 60:02d}"


def disc_time(seconds):
    """MM:SS with minutes past 60 allowed, as in the template's Runtime line."""
    s = int(round(seconds))
    return f"{s // 60:02d}:{s % 60:02d}"


def total_time(seconds):
    s = int(round(seconds))
    return f"{s // 3600:02d}:{(s % 3600) // 60:02d}:{s % 60:02d}"


def field(label, value):
    lead = label.ljust(LABEL_WIDTH, ".") + ": "
    lines = textwrap.wrap(str(value), WIDTH - len(lead)) or [""]
    return "\n".join([lead + lines[0]] + [" " * len(lead) + ln for ln in lines[1:]])


def disc_header(n, disc):
    parts = [p for p in (disc.get("venue"), disc.get("city"), disc.get("region"), disc.get("date")) if p]
    return f"Disc {n}: " + ", ".join(parts) if parts else f"Disc {n}"


def render(tags, discs, fmt_label, notes_extra=""):
    """tags: artist, album (event), notes. discs: [{venue, city, region, date, tracks: [(title, seconds)]}]."""
    artist = tags.get("artist") or "Unknown Artist"
    album = tags.get("album") or "Untitled"
    rule, thin = "=" * WIDTH, "-" * WIDTH
    n_tracks = sum(len(d["tracks"]) for d in discs)
    disc_times = [sum(t for _, t in d["tracks"]) for d in discs]
    runtime = ", ".join(f"Disc {i + 1} ({disc_time(t)})" for i, t in enumerate(disc_times))
    runtime += f", Total ({total_time(sum(disc_times))})"
    notes = " ".join(p for p in (tags.get("notes", "").strip(), notes_extra.strip()) if p)
    out = [rule, f"{artist} - {album}".center(WIDTH).rstrip(), rule, "",
           field("Artist", artist), field("Album", album), field("Format", fmt_label),
           field("Includes", f"{len(discs)} Disc{'s' if len(discs) != 1 else ''}, {n_tracks} "
                             f"Track{'s' if n_tracks != 1 else ''}"),
           field("Runtime", runtime), field("Notes", notes or "-"), "",
           rule, "Tracklisting".center(WIDTH).rstrip(), rule, ""]
    for i, d in enumerate(discs, start=1):
        out += [thin, disc_header(i, d), thin]
        for k, (title, secs) in enumerate(d["tracks"], start=1):
            out.append(f"{k:02d}. {title} ({track_time(secs)})")
        out.append("")
    return "\n".join(out).rstrip() + "\n"


def format_label(fmt, depth, sr):
    return f"Digital, {fmt} {depth}-bit / {sr / 1000:g} kHz"


def lineage_note(project):
    srcs = project["sources"]
    if project.get("matrix"):
        parts = [f"{s['type']} (Source {s['id']})" for s in srcs]
        return "Source: Matrix, " + " + ".join(parts) + "."
    return f"Source: {srcs[0]['type']}." if srcs else ""


def stages_note(stage_names):
    if not stage_names:
        return ""
    return f"Processed with {constants.APP_NAME} v{constants.APP_VERSION}: " + ", ".join(stage_names) + "."
