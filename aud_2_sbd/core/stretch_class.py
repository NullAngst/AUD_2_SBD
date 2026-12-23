"""Music or crowd: a label for every stretch of the timeline, from Source 1's own audio.

Two people in different spots record different crowd, so between songs nothing matches, and that is
no lineup problem. A stretch counts as music when Source 1 plays within MUSIC_WITHIN_DB of its usual
level and its spectrum has partials standing out; applause and talk do not have them. The lineup
check then counts music only, and reports how much crowd it left out.

Audio is mono at spectral_match.SR, the rate the lineup already works at.
"""
import numpy as np
from scipy import signal
from scipy.ndimage import uniform_filter1d

from aud_2_sbd import constants
from aud_2_sbd.core import spectral_match

SR = spectral_match.SR
HOP_S = 1.0
WINDOW_S = 4.0
LEVEL_WINDOW_S = 10.0


def level_db(x):
    return 20 * np.log10(np.sqrt(np.mean(np.asarray(x, dtype=np.float64) ** 2)) + 1e-9)


def music_level(x):
    """The usual level where the recording plays: the median of 10 s stretches, silence left out."""
    n = int(LEVEL_WINDOW_S * SR)
    lv = np.array([level_db(x[i:i + n]) for i in range(0, max(len(x) - n, 0) + 1, n)])
    lv = lv[lv > -80]
    return float(np.median(lv)) if len(lv) else -20.0


def peakiness(x):
    """How far partials stand out of the spectrum of a short stretch, in dB."""
    f, p = signal.welch(x, SR, nperseg=2048, noverlap=1024)
    band = (f >= constants.SPECTRAL_BAND_HZ[0]) & (f <= constants.SPECTRAL_BAND_HZ[1])
    db = 10 * np.log10(p[band] + 1e-14)
    return float(np.std(db - uniform_filter1d(db, 41)))


class StretchMap:
    """Which seconds of the timeline are music. is_music(u, length) asks about a window."""

    def __init__(self, music, played):
        self.music = music          # one bool per HOP_S
        self.played = played        # Source 1 has audio there at all

    def is_music(self, u, length=WINDOW_S):
        a = int(np.clip(np.floor(u / HOP_S), 0, max(len(self.music) - 1, 0)))
        b = max(int(np.ceil((u + length) / HOP_S)), a + 1)
        return bool(np.mean(self.music[a:b]) >= 0.5) if len(self.music) else True

    def crowd_stretches(self, min_s=3.0):
        """[(start, end)] in timeline seconds of the crowd stretches."""
        crowd = np.concatenate([[False], self.played & ~self.music, [False]]).astype(int)
        d = np.diff(crowd)
        return [(float(a * HOP_S), float(b * HOP_S)) for a, b in zip(np.where(d == 1)[0], np.where(d == -1)[0])
                if (b - a) * HOP_S >= min_s]

    def crowd_minutes(self):
        return sum(b - a for a, b in self.crowd_stretches()) / 60


def classify(ref):
    """StretchMap of the timeline audio (mono at SR)."""
    usual = music_level(ref)
    n, hop = int(WINDOW_S * SR), int(HOP_S * SR)
    count = int(np.ceil(len(ref) / hop))
    music, played = np.zeros(count, dtype=bool), np.zeros(count, dtype=bool)
    for i in range(count):
        a = max(0, min(i * hop - (n - hop) // 2, len(ref) - n))
        w = np.asarray(ref[a:a + n])
        lv = level_db(w)
        played[i] = lv > -80
        music[i] = lv > usual - constants.MUSIC_WITHIN_DB and peakiness(w) >= constants.MUSIC_MIN_PEAKINESS
    # a couple of odd seconds inside a song or inside applause do not make a stretch of their own
    return StretchMap(uniform_filter1d(music.astype(float), 7) >= 0.5, played)
