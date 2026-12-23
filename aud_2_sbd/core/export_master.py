"""From the cleaned-up show to the finished master: output rate, one gain for the whole release, limiter.

Order matters: the rate comes first, so the limiter sees the peaks of the file people will play. Then
the whole release is measured at once and gets one gain toward the target; discs never get their own,
or the show would change level at the disc change. The limiter guard decides how far that gain may go
(core/limiter_guard.py). Everything stays in float until the files are written, and nothing over full
scale ever reaches them: with Loudness off, the limiter still catches what is above the ceiling.
"""
import numpy as np
import soxr

from aud_2_sbd import constants
from aud_2_sbd.core import (analyze_loudness, limiter_guard, peak_limiter, set_level, stage_loudness, working_file)

BLOCK = 1 << 18


def convert(src, sr, out_sr, out_path, progress=None):
    """The whole recording at another rate, streamed, so a long show never sits in memory."""
    frames = int(round(src.shape[0] * out_sr / sr))
    out, tmp = working_file.create(out_path, frames, 2)
    stream = soxr.ResampleStream(sr, out_sr, 2, dtype="float32", quality="VHQ")
    pos = 0
    for i in range(0, src.shape[0], BLOCK):
        last = i + BLOCK >= src.shape[0]
        y = stream.resample_chunk(np.ascontiguousarray(src[i:i + BLOCK], dtype=np.float32), last=last)
        n = min(len(y), frames - pos)
        out[pos:pos + n] = y[:n]
        pos += n
        if progress:
            progress(min((i + BLOCK) / src.shape[0], 1.0))
    if pos < frames:
        out[pos:] = 0.0
    return working_file.finish(out, tmp, out_path)


def plan(src, sr, target_lufs, ceiling_db, tracks, progress=None):
    """How loud the release goes. tracks: [(start s, end s, raise dB)]. target_lufs None: no gain, the
    limiter only catches overs. Returns the guard's answer plus 'measured' and 'env' (the peak envelope)."""
    measured = float(analyze_loudness.integrated_lufs(src, sr))
    env = peak_limiter.peak_envelope(src, sr, limiter_guard.FACTOR, progress=progress)
    env_sr = sr / limiter_guard.FACTOR
    if target_lufs is None or not np.isfinite(measured):
        out = {"gain_db": 0.0, "track_db": [0.0] * len(tracks), "held_by": None, "wanted_db": 0.0,
               "loads": [limiter_guard.load(env[int(a * env_sr):int(b * env_sr)], env_sr, 0.0, ceiling_db) for a, b, _ in tracks]}
    else:
        wanted = target_lufs - measured
        out = limiter_guard.brake(env, env_sr, tracks, wanted, ceiling_db)
        out["wanted_db"] = wanted
    return dict(out, measured=measured, env=env, env_sr=env_sr, ceiling_db=ceiling_db, spans=[(a, b) for a, b, _ in tracks])


def gain_at(plan_, times):
    """dB at each time: the release gain plus whatever a track had to give back, sliding at its edges."""
    if not any(plan_["track_db"]):
        return np.full(len(times), plan_["gain_db"], dtype=np.float32)
    return (plan_["gain_db"] + set_level.gain_curve(plan_["spans"], plan_["track_db"], times)).astype(np.float32)


def limiter_load(plan_, start_s, end_s):
    """The limiter's work over a stretch (a disc, a track) at the gain that was settled on."""
    env, rate = plan_["env"], plan_["env_sr"]
    a, b = int(start_s * rate), min(int(end_s * rate), len(env))
    return limiter_guard.load(env[a:b], rate, gain_at(plan_, np.arange(a, b) / rate), plan_["ceiling_db"])


def render(src, sr, plan_, out_path, progress=None):
    """(master, name of the limiter that ran)."""
    limiter, name = stage_loudness.limiter(sr, plan_["ceiling_db"])
    late = limiter.latency if hasattr(limiter, "latency") else _measured_latency(sr, plan_["ceiling_db"])
    frames = src.shape[0]
    out, tmp = working_file.create(out_path, frames, 2)
    for i in range(0, frames + late, BLOCK):
        x = np.zeros((min(BLOCK, frames + late - i), 2), dtype=np.float32)
        n = max(min(BLOCK, frames - i), 0)
        if n:
            g = 10 ** (gain_at(plan_, np.arange(i, i + n) / sr) / 20)
            x[:n] = np.asarray(src[i:i + n], dtype=np.float32) * g.astype(np.float32)[:, None]
        y = limiter.process(x)
        a = max(i - late, 0)
        skip = max(late - i, 0)
        n = min(len(y) - skip, frames - a)
        if n > 0:
            out[a:a + n] = y[skip:skip + n]
        if progress:
            progress(min((i + BLOCK) / frames, 1.0))
    ceiling = np.float32(10 ** (min(plan_["ceiling_db"] + 0.05, 0.0) / 20))
    for i in range(0, frames, BLOCK):               # a plugin's own rounding must not reach full scale
        out[i:i + BLOCK] = np.clip(out[i:i + BLOCK], -ceiling, ceiling)
    return working_file.finish(out, tmp, out_path), name


def _measured_latency(sr, ceiling_db):
    limiter, _ = stage_loudness.limiter(sr, ceiling_db)
    n = sr // 2
    x = np.zeros((n, 2), dtype=np.float32)
    x[n // 4] = 0.01
    y = np.concatenate([limiter.process(x[i:i + 2048]) for i in range(0, n, 2048)])
    return max(int(np.argmax(np.abs(y).sum(axis=1))) - n // 4, 0)


def settled(plan_, sr_unused=None):
    """True when the guard kept the release under its target."""
    return plan_["gain_db"] < plan_["wanted_db"] - 1e-6


def describe(plan_, target_lufs, final_lufs, titles, limiter_name):
    """The report's Leveling line."""
    c = plan_["ceiling_db"]
    if target_lufs is None:
        return f"Leveling: none, no gain change; {limiter_name} at {c:.1f} dBTP only for peaks over the ceiling"
    text = (f"Leveling: one gain of {plan_['gain_db']:+.1f} dB for the whole release (measured {plan_['measured']:.1f} "
            f"LUFS, target {target_lufs:.1f}), {limiter_name} at {c:.1f} dBTP, finished at {final_lufs:.1f} LUFS")
    if settled(plan_) and plan_["held_by"] is not None:
        text += f"; held under the target by {titles[plan_['held_by']]}, where the limiter would work too hard"
    lowered = [(titles[k], d) for k, d in enumerate(plan_["track_db"]) if d]
    if lowered:
        text += "; raised less than planned: " + ", ".join(f"{t} ({d:+.1f} dB)" for t, d in lowered)
    return text


def describe_load(label, load):
    return (f"{label}: limiter on {100 * load['touched']:.2f}% of the time, {100 * load['deep']:.2f}% over "
            f"{constants.GUARD_DEEP_DB:g} dB, {load['deepest_db']:.1f} dB at the deepest")
