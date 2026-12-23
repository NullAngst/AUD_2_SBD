"""Everything that is set per track, applied to the finished recording or blend in one pass: gain
(core/set_level.py), tone curve (tone_match.py or set_level.py), width, and pseudo-stereo.

A plan is a list with one entry per track: {"start", "end" (seconds), "gain_db", "curve" (dB on
long_term_spectrum.GRID_HZ, or None), "side" (side gain above TONE_WIDTH_HZ), "pseudo" (bool)}. Where
two tracks meet, both versions of the same audio cross over TONE_JOIN_FADE_S, so a change of tone never
steps, and a plan with nothing in it writes the audio back bit for bit.
"""
import numpy as np
from scipy import signal

from aud_2_sbd import constants
from aud_2_sbd.core import chunk_stream, long_term_spectrum as lts, pseudo_stereo, set_level


def is_flat(entry):
    return entry.get("curve") is None and entry.get("side", 1.0) == 1.0 and not entry.get("pseudo")


def nothing_to_do(plan):
    return all(is_flat(e) and abs(e.get("gain_db", 0.0)) < 1e-6 for e in plan)


def _widen(x, sr, gain):
    """Side gain above TONE_WIDTH_HZ, zero phase."""
    side = (x[:, 0] - x[:, 1]) / 2
    high = signal.sosfiltfilt(signal.butter(1, constants.TONE_WIDTH_HZ, "highpass", fs=sr, output="sos"), side)
    add = (high * (gain - 1.0)).astype(np.float32)
    return np.stack([x[:, 0] + add, x[:, 1] - add], axis=1)


def _track_version(x, sr, entry, taps):
    y = x
    if taps is not None:
        y = np.stack([signal.oaconvolve(y[:, c], taps, mode="same") for c in range(2)], axis=1).astype(np.float32)
    if entry.get("side", 1.0) != 1.0:
        y = _widen(y, sr, entry["side"])
    if entry.get("pseudo"):
        y = pseudo_stereo.process(y, sr)
    return y


def weights(plan, t):
    """Per entry, how much of its version plays at each time: 1 inside, linear crossings of
    TONE_JOIN_FADE_S centred on each edge. They always add up to 1."""
    half = constants.TONE_JOIN_FADE_S / 2
    out = []
    for i, e in enumerate(plan):
        w = np.ones(len(t), dtype=np.float32)
        if i > 0:
            h = min(half, (e["end"] - e["start"]) / 2, (plan[i - 1]["end"] - plan[i - 1]["start"]) / 2)
            w *= np.clip((t - (e["start"] - h)) / (2 * h), 0, 1)
        if i < len(plan) - 1:
            h = min(half, (e["end"] - e["start"]) / 2, (plan[i + 1]["end"] - plan[i + 1]["start"]) / 2)
            w *= np.clip(((e["end"] + h) - t) / (2 * h), 0, 1)
        out.append(w.astype(np.float32))
    return out


def render(src, out_path, sr, plan, progress=None):
    taps = [lts.fir(e["curve"], sr) if e.get("curve") is not None else None for e in plan]
    spans = [(e["start"], e["end"]) for e in plan]
    gains = [e.get("gain_db", 0.0) for e in plan]
    margin = constants.SHAPE_FIR_TAPS / sr + 0.1

    def work(x, start):
        t = (start + np.arange(len(x))) / sr
        ws = weights(plan, t)
        if all(is_flat(e) for e, w in zip(plan, ws) if w.any()):
            y = x
        else:
            y = np.zeros_like(x)
            for e, h, w in zip(plan, taps, ws):
                if w.any():
                    y += _track_version(x, sr, e, h) * w[:, None]
        if any(abs(g) > 1e-6 for g in gains):
            y = y * (10 ** (set_level.gain_curve(spans, gains, t) / 20)).astype(np.float32)[:, None]
        return y
    return chunk_stream.process(src, out_path, sr, work, margin, progress=progress)
