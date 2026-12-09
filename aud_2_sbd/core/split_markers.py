"""Split markers: the user places every one. No guessed split points, no snapping."""


def add(markers, t, title=""):
    markers.append({"t": float(t), "title": title, "number": None})
    return renumber(markers)


def move(markers, index, t):
    markers[index]["t"] = max(0.0, float(t))
    return renumber(markers)


def remove(markers, index):
    markers.pop(index)
    return renumber(markers)


def renumber(markers):
    markers.sort(key=lambda m: m["t"])
    for i, m in enumerate(markers, start=1):
        if not m.get("manual_number"):
            m["number"] = i
    return markers


def segments(markers, total_s):
    """[(start, end, number, title)] covering 0..total_s. A marker starts a track; the stretch
    before the first marker becomes track 1 only if it is longer than a second."""
    ms = sorted(markers, key=lambda m: m["t"])
    bounds = [m["t"] for m in ms]
    out = []
    if not ms or ms[0]["t"] > 1.0:
        bounds = [0.0] + bounds
        ms = [{"t": 0.0, "title": "", "number": None}] + ms
    bounds.append(total_s)
    for i, m in enumerate(ms):
        if bounds[i + 1] - bounds[i] <= 0:
            continue
        out.append((bounds[i], bounds[i + 1], i + 1, m.get("title") or f"Track {i + 1:02d}"))
    return out
