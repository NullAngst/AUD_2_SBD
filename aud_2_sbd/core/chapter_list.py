"""A chapter list for a video description: a timestamp and a title per line, starting at 0:00."""


def stamp(seconds):
    s = int(seconds)
    return f"{s // 3600}:{(s % 3600) // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def lines(tracks):
    """tracks: [(title, seconds)] in order."""
    out, at = [], 0.0
    for title, seconds in tracks:
        out.append(f"{stamp(at)} {title}")
        at += seconds
    return out


def text(discs):
    """discs: [[(title, seconds)]]. One list for the whole release, then one per disc if there are more."""
    whole = [t for d in discs for t in d]
    out = lines(whole)
    if len(discs) > 1:
        for n, d in enumerate(discs, start=1):
            out += ["", f"CD{n}"] + lines(d)
    return "\n".join(out) + "\n"
