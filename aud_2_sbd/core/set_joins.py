"""Put songs from different recordings end to end.

Two songs that follow each other on the same recording butt together, bit for bit, no fade. Everything
else gets an equal-power crossfade of SET_CROSSFADE_S with the track boundary in its middle.
"""
import numpy as np

from aud_2_sbd import constants
from aud_2_sbd.core import working_file


def is_native(before, after, sr):
    """The next song starts on the sample where this one ended, on the same recording."""
    return (before["lead"] == after["lead"] and before.get("next_index") == after.get("index")
            and abs(int(round(before["to"] * sr)) - int(round(after["from"] * sr))) <= 1)


def layout(songs, sr):
    """Adds to each song {"at" (first frame on the set's timeline), "frames", "fade" (frames of crossfade into
    it, 0 for a native join), "boundary" (frame where its track starts)}. songs: [{"lead", "from", "to"
    (seconds in the lead), "index", "next_index"}]. Returns (songs, total frames)."""
    fade = int(constants.SET_CROSSFADE_S * sr)
    out, end = [], 0
    for i, s in enumerate(songs):
        a = int(round(s["from"] * sr))
        n = int(round(s["to"] * sr)) - a
        f = 0
        if i and not is_native(songs[i - 1], s, sr):
            f = min(fade, n // 3, out[-1]["frames"] // 3)
        at = end - f
        out.append(dict(s, at=at, frames=n, fade=f, boundary=at + f // 2, source_frame=a))
        end = at + n
    return out, end


class SetWriter:
    """Writes songs into the set in order."""

    def __init__(self, path, songs, total):
        self.path, self.songs = path, songs
        self.out, self.tmp = working_file.create(path, total, 2)

    def add(self, i, audio):
        s = self.songs[i]
        f = s["fade"]
        nxt = self.songs[i + 1]["fade"] if i + 1 < len(self.songs) else 0
        audio = np.asarray(audio, dtype=np.float32)
        at, n = s["at"], s["frames"]
        if f:
            g = np.linspace(0, np.pi / 2, f, dtype=np.float32)
            self.out[at:at + f] += audio[:f] * np.sin(g)[:, None]
        self.out[at + f:at + n - nxt] = audio[f:n - nxt]
        if nxt:
            g = np.linspace(0, np.pi / 2, nxt, dtype=np.float32)
            self.out[at + n - nxt:at + n] = audio[n - nxt:n] * np.cos(g)[:, None]

    def finish(self):
        return working_file.finish(self.out, self.tmp, self.path)
