"""A room around a dry lead: another recording placed to the sides and behind instead of underneath.

For a lead with no room in it, such as a singer's in-ear feed or a dry desk recording. The second
recording's sides come up and its centre goes down, and two short late copies of its centre are sent to
the sides only, with opposite signs, so they add width and vanish in mono. The lead's own sides open up
a little, and a small synthetic hall runs under everything, so that talk and bars the room recording
does not cover do not fall back to a bare mono feed.

Two different nights mean two singers, and that sounds wrong. With a vocal stem (Demucs, in the AI
build) the second voice goes down in the centre; what a stem finds at the sides is the crowd singing,
and stays.
"""
import functools

import numpy as np
from scipy import signal
from scipy.ndimage import uniform_filter1d

from aud_2_sbd import constants
from aud_2_sbd.core import stretch_class

CONTEXT_S = 2.0         # audio needed before the part that is kept: the hall's length and some more


def describe(layer):
    level = layer.get("level_db", constants.ROOM_LEVEL_DB)
    return (f"{level:.1f} dB under it, to the sides, {constants.ROOM_DELAY_MS:g} ms behind, "
            f"high-pass {constants.ROOM_HIGHPASS_HZ:g} Hz")


def offered(correlation, is_iem):
    """The page suggests a room layer for an in-ear feed, or a lead that is close to mono."""
    return bool(is_iem) or (correlation is not None and correlation > constants.DRY_LEAD_CORRELATION)


def copies(mid, sr):
    """What the late copies of the centre add to the sides: +this on the left, -this on the right."""
    high = signal.sosfiltfilt(signal.butter(2, constants.ROOM_COPY_HIGHPASS_HZ, "highpass", fs=sr, output="sos"), mid)
    out = np.zeros_like(high)
    for ms, level in constants.ROOM_COPIES:
        d = int(ms * sr / 1000)
        out[d:] += high[:-d] * level
    return out


def treat(x, sr):
    """The room recording as it goes into the mix, before its level: (frames, 2) float32."""
    mid, side = (x[:, 0] + x[:, 1]) / 2, (x[:, 0] - x[:, 1]) / 2
    side = side * constants.ROOM_SIDE + copies(mid, sr)
    y = np.stack([constants.ROOM_MID * mid + side, constants.ROOM_MID * mid - side], axis=1)
    hp = signal.butter(4, constants.ROOM_HIGHPASS_HZ, "highpass", fs=sr, output="sos")
    y = signal.sosfiltfilt(hp, y, axis=0)
    # a little air back: a room far from the stage is dull up there
    points = [p for p in ((0, 0), (2500, 0), (5000, 2.2), (9000, 3.2), (14000, 1.5)) if p[0] < sr / 2] + [(sr / 2, 0)]
    air = signal.firwin2(511, [f for f, _ in points], [10 ** (db / 20) for _, db in points], fs=sr)
    return signal.oaconvolve(y, air[:, None], mode="same", axes=0).astype(np.float32)


@functools.lru_cache(maxsize=4)
def hall(sr):
    """The small hall's impulse response, one per side, at its level."""
    h = constants.ROOM_HALL
    n = int(1.5 * h["seconds"] * sr)
    t = np.arange(n) / sr
    ir = np.random.default_rng(626).standard_normal((n, 2)) * np.exp(-6.9 * t / h["seconds"])[:, None]
    ir *= np.clip(t / 0.012, 0, 1)[:, None]
    ir = signal.sosfiltfilt(signal.butter(2, h["band_hz"], "bandpass", fs=sr, output="sos"), ir, axis=0)
    ir /= np.sqrt((ir ** 2).sum(axis=0))
    late = np.zeros((int(h["predelay_ms"] * sr / 1000), 2))
    return (np.concatenate([late, ir]) * 10 ** (h["level_db"] / 20)).astype(np.float32)


def open_lead(x, sr):
    """The lead with its own sides raised above ROOM_LEAD_SIDE_HZ and the hall under it. Needs CONTEXT_S of
    audio before the part that is kept."""
    side = (x[:, 0] - x[:, 1]) / 2
    high = signal.sosfiltfilt(signal.butter(1, constants.ROOM_LEAD_SIDE_HZ, "highpass", fs=sr, output="sos"), side)
    add = (high * constants.ROOM_LEAD_SIDE).astype(np.float32)
    ir = hall(sr)
    mono = x.mean(axis=1)
    wet = np.stack([signal.oaconvolve(mono, ir[:, c])[:len(x)] for c in range(2)], axis=1)
    return np.stack([x[:, 0] + add, x[:, 1] - add], axis=1) + wet.astype(np.float32)


def lower_centre(x, vocal, db=constants.ROOM_VOCAL_DB):
    """x with the centre of its vocal stem turned down; the stem's sides are left alone."""
    centre = vocal.mean(axis=1) * (1 - 10 ** (db / 20))
    return (x - centre[:, None]).astype(np.float32)


def steady_levels(song_levels):
    """One level for the whole night, dB per song: the median, with each song within ROOM_SONG_RANGE_DB of
    it. That keeps the room's own rise and fall."""
    known = [v for v in song_levels if v is not None]
    if not known:
        return [0.0] * len(song_levels)
    mid = float(np.median(known))
    return [mid if v is None else float(np.clip(v, mid - constants.ROOM_SONG_RANGE_DB, mid + constants.ROOM_SONG_RANGE_DB))
            for v in song_levels]


def _level_curve(x, sr, window_s=0.4):
    """Short-term level in dB, one value per sample, in the band where speech sits."""
    hop = max(int(0.02 * sr), 1)
    y = signal.sosfilt(signal.butter(2, (300, 4000), "bandpass", fs=sr, output="sos"), x.mean(axis=1))
    n = len(y) // hop + 1
    p = np.pad(y, (0, n * hop - len(y))).reshape(n, hop)
    w = max(int(window_s / 0.02), 1)
    e = np.convolve((p ** 2).mean(axis=1), np.ones(w) / w, mode="same")
    return np.interp(np.arange(len(y)), (np.arange(n) + 0.5) * hop, 10 * np.log10(e + 1e-14))


def after_song_gain(lead, sr, lead_lufs):
    """dB on the room after a song: up by ROOM_SWELL_DB, down by as much as ROOM_DUCK_DB while somebody
    talks on the lead."""
    t = np.arange(len(lead)) / sr
    talk = np.clip((_level_curve(lead, sr) - (lead_lufs - 17)) / 6, 0, 1)
    smooth = uniform_filter1d(talk, 2 * int(0.5 * sr) + 1, mode="nearest")
    return np.clip(t / constants.ROOM_SWELL_S, 0, 1) * constants.ROOM_SWELL_DB - constants.ROOM_DUCK_DB * smooth


def crowd_until(x, sr, limit_s):
    """Seconds from the start of x until its next song begins (or limit_s): how long the crowd after a song
    can be used."""
    from aud_2_sbd.core import spectral_match
    mono = spectral_match.to_rate(np.asarray(x[:int((limit_s + 4) * sr)], dtype=np.float32), sr)
    step, n = spectral_match.SR, int(stretch_class.WINDOW_S * spectral_match.SR)
    quiet_seen = False
    for i in range(0, max(len(mono) - n, 0), step):
        w = mono[i:i + n]
        music = stretch_class.peakiness(w) >= constants.MUSIC_MIN_PEAKINESS + 0.6
        if quiet_seen and music:
            return max(min(i / step, limit_s) - 1.0, 0.0)
        quiet_seen = quiet_seen or not music
    return min(limit_s, len(x) / sr)


def width(x):
    """(side over mid, left/right correlation) of a stereo stretch."""
    x = np.asarray(x, dtype=np.float64)
    mid, side = (x[:, 0] + x[:, 1]) / 2, (x[:, 0] - x[:, 1]) / 2
    if mid.std() < 1e-9:
        return 0.0, 1.0
    c = np.corrcoef(x[:, 0], x[:, 1])[0, 1] if x[:, 0].std() > 1e-9 and x[:, 1].std() > 1e-9 else 1.0
    return float(side.std() / mid.std()), float(c)


def holes(covered, start_s, end_s, longer_than=constants.ROOM_HOLE_S):
    """[(from, to)] inside a song with no room recording, longer than longer_than."""
    out, at = [], start_s
    for a, b in sorted(covered):
        if a - at > longer_than:
            out.append((at, a))
        at = max(at, b)
    if end_s - at > longer_than:
        out.append((at, end_s))
    return out
