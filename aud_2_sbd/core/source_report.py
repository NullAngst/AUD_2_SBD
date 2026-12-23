"""What the report says about each recording: what it is, what was found wrong with it on import, and
what was done about it."""
from aud_2_sbd import constants
from aud_2_sbd.core import stage_registry, track_edit


def lossy_text(files):
    """'MP3 at 320 kbit/s' for a recording whose files are lossy, '' for a lossless one."""
    bad = [f for f in files if f.get("codec") in constants.LOSSY_CODECS]
    if not bad:
        return ""
    kinds = sorted({f["codec"].upper() for f in bad})
    rates = sorted({int(round(f.get("bit_rate") or 0)) for f in bad} - {0})
    rate = f" at {rates[0]} kbit/s" if len(rates) == 1 else (f" at {rates[0]} to {rates[-1]} kbit/s" if rates else "")
    return ", ".join(kinds) + rate + ("" if len(bad) == len(files) else f" ({len(bad)} of {len(files)} files)")


def lines(project):
    """One line per recording, 'Recording 1: ...'."""
    out = []
    sr = project["sample_rate"]
    for s in project["sources"]:
        parts = [s.get("label") or s.get("type") or "recording"]
        if s.get("show_date"):
            parts.append(f"recorded {s['show_date']}")
        if s.get("note"):
            parts.append(s["note"].strip().rstrip("."))
        lossy = lossy_text(s.get("files") or [])
        if lossy:
            parts.append(f"source is lossy: {lossy}")
        if s.get("healed"):
            parts.append(f"{s['healed']} small step{'s' if s['healed'] > 1 else ''} smoothed where its files join")
        if (s.get("pilot") or {}).get("found") and stage_registry.values(s.get("repair"), stage_registry.by_id("pilot")).get("enabled"):
            parts.append(f"19 kHz pilot tone ({s['pilot']['db']:.0f} dB over its surroundings) removed with a low-pass at "
                         f"{constants.PILOT_LOWPASS_HZ / 1000:g} kHz")
        clips = s.get("clips") or {}
        declip = stage_registry.values(s.get("repair"), stage_registry.by_id("declip"))
        if declip.get("enabled") and clips.get("runs"):
            parts.append(f"{clips['samples']} clipped samples in {clips['runs']} flat tops redrawn (longest "
                         f"{clips['longest']}); redrawn peaks are estimates, not recoveries")
        elif clips.get("samples", 0) > constants.CLIP_WARN_SAMPLES:
            parts.append(f"{clips['samples']} samples are clipped (longest flat top {clips['longest']})")
        parts += track_edit.report_lines(s, sr)
        cents = [c for c in (stage_registry.values(s.get("repair"), stage_registry.by_id("speed")).get("file_cents") or []) if c]
        if cents:
            parts.append("pitch corrected per file by " + ", ".join(f"{-c:+.0f}" for c in cents) + " cents")
        out.append(f"Recording {s['id']}: " + "; ".join(str(p) for p in parts))
    return out
