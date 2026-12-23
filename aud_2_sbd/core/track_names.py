"""Name a recording's tracks by matching them with one that has titles.

For recordings that arrive as Track01 and up, or as one long file. Every untitled piece is compared
with every titled song (core/song_locator.py measures how well they match), and the pairs are settled
best first, so no title is used twice. Anything over LOCATE_MAX_COST is left unnamed. The names stay
suggestions until somebody confirms them.
"""
import numpy as np

from aud_2_sbd import constants
from aud_2_sbd.core import song_locator

LEAD_S = 1.0            # a track starts this much before its song does
LONG_GAP_S = 60.0

def match_cost(a, b):
    """How badly two songs' features match, the shorter one looked for inside the longer."""
    short, long_ = (a, b) if a.shape[1] <= b.shape[1] else (b, a)
    hit = song_locator.find(short, long_)
    return hit[2] if hit else 1.0


def name_pieces(pieces, songs, progress=None):
    """pieces: features per untitled piece. songs: [(title, features)]. Returns [{'title', 'cost', 'sure'}]
    per piece, title '' where nothing matched well enough."""
    costs = np.ones((len(pieces), len(songs)))
    for i, p in enumerate(pieces):
        for j, (_, s) in enumerate(songs):
            if 0.4 <= p.shape[1] / max(s.shape[1], 1) <= 2.5:       # nothing like the same length: another song
                costs[i, j] = match_cost(p, s)
        if progress:
            progress((i + 1) / len(pieces))
    out = [{"title": "", "cost": round(float(row.min()), 4) if len(row) else 1.0, "sure": False} for row in costs]
    taken_p, taken_s = set(), set()
    for flat in np.argsort(costs, axis=None):
        i, j = np.unravel_index(flat, costs.shape)
        if costs[i, j] > constants.LOCATE_MAX_COST:
            break
        if i in taken_p or j in taken_s:
            continue
        taken_p.add(i)
        taken_s.add(j)
        out[i] = {"title": songs[j][0], "cost": round(float(costs[i, j]), 4), "sure": True}
    return out


def split_long(show, songs, total_s, progress=None):
    """Track points and names for one long file: [{'title', 'start', 'end', 'cost'}]. A track runs to the
    start of the next one, so the crowd after a song stays with it, unless there is so much in between
    that a song nobody named may be hiding there."""
    found = sorted((f for f in song_locator.locate(songs, show, progress) if f["sure"]), key=lambda f: f["start"])
    out = []
    for i, f in enumerate(found):
        start = max(f["start"] - LEAD_S, found[i - 1]["end"] if i else 0.0)
        after = max(found[i + 1]["start"] - LEAD_S, f["end"]) if i + 1 < len(found) else total_s
        if after - f["end"] > LONG_GAP_S:
            after = f["end"] + constants.LOCATE_PAD_S
        out.append(dict(f, start=round(start, 3), end=round(after, 3)))
    return out
