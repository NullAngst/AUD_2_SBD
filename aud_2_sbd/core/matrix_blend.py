"""Blend warped sources into one matrix: layer, crossover and gap fill.

Above about 250 Hz an audience recording and a desk feed share almost nothing in phase, so
sources are never summed as equals. The lead source (the first in slot order that has audio
at that moment) plays at full level; other sources sit under it as a layer at their own level;
where the master is missing, the next source takes the lead, matched in tone and loudness to
the master, with equal-power crossfades.

A layer can be widened (side gain), and it rises toward the lead's level wherever the lead goes
quiet, such as a soundboard between songs, where the crowd and the room are all there is to
hear. It rises over LAYER_RISE_ATTACK_S and drops back fast (LAYER_RISE_RELEASE_S) when the
lead comes back, so the lead always stays in front.

A layer in "room" mode goes around a dry lead instead of under it (core/room_layer.py): to the sides,
a little late, with a small hall under everything.
"""
import numpy as np
from scipy import signal
from scipy.ndimage import uniform_filter1d

from aud_2_sbd import constants
from aud_2_sbd.core import analyze_loudness, room_layer, stage_reference_match, working_file


def is_room(source):
    lay = source.get("layer") or {}
    return bool(lay.get("enabled")) and lay.get("mode") == "room"


def overlap_excerpt(a, wa, b, wb, sr, windows=16, win_s=20.0):
    """Up to `windows` stretches of win_s seconds where both sources have audio, concatenated."""
    n = int(win_s * sr)
    total = a.shape[0]
    both = []
    for start in np.linspace(0, max(total - n, 0), windows * 4).astype(int):
        ca, cb = np.asarray(wa[start:start + n, 0]), np.asarray(wb[start:start + n, 0])
        if len(ca) == n and ca.min() > 0.5 and cb.min() > 0.5:
            both.append(start)
        if len(both) >= windows:
            break
    if not both:
        return None, None
    xa = np.concatenate([np.asarray(a[s:s + n]) for s in both])
    xb = np.concatenate([np.asarray(b[s:s + n]) for s in both])
    return xa, xb


def prepare(sources, sr):
    """Work out each source's match FIR and gains against the master (sources[0]).

    sources: list of dicts with audio, weight (memmaps), layer settings, type. Adds keys
    match_fir, lead_gain, layer_gain, layer_sos."""
    master = sources[0]
    master["match_fir"] = None
    master["lead_gain"] = 1.0
    master["layer_gain"] = 0.0
    for s in sources[1:]:
        xa, xb = overlap_excerpt(master["audio"], master["weight"], s["audio"], s["weight"], sr)
        lay = s.get("layer", {})
        hp = float(lay.get("highpass_hz", constants.LAYER_HIGHPASS_HZ))
        s["layer_sos"] = signal.butter(4, hp, btype="high", fs=sr, output="sos") if hp > 0 else None
        if xa is None:
            s["match_fir"], s["lead_gain"] = None, 1.0
            s["layer_gain"] = 10 ** (float(lay.get("level_db", constants.LAYER_LEVEL_DB)) / 20)
            continue
        params = {"amount_pct": constants.MATCH_AMOUNT * 100}
        f, db = stage_reference_match.curve(xb, xa, sr, sr, params)
        taps = stage_reference_match.fir(f, db, sr)
        s["match_fir"] = taps
        matched = np.stack([signal.oaconvolve(xb[:, c], taps, mode="same") for c in range(xb.shape[1])], axis=1)
        la = analyze_loudness.integrated_lufs(xa, sr)
        s["lead_gain"] = 10 ** ((la - analyze_loudness.integrated_lufs(matched, sr)) / 20)
        if is_room(s):
            layered = room_layer.treat(xb, sr)
            level = float(lay.get("room_db", constants.ROOM_LEVEL_DB))
        else:
            layered = signal.sosfilt(s["layer_sos"], xb, axis=0) if s["layer_sos"] is not None else xb
            level = float(lay.get("level_db", constants.LAYER_LEVEL_DB))
        s["layer_gain"] = 10 ** ((la + level - analyze_loudness.integrated_lufs(layered, sr)) / 20)
    master["music_db"] = _music_level(master["audio"], master["weight"], sr)
    return sources


def _music_level(audio, weight, sr, windows=40, win_s=10.0):
    """Median short-term level of the lead where it plays, in dBFS (the yardstick for 'gone quiet')."""
    n = int(win_s * sr)
    levels = []
    for start in np.linspace(0, max(audio.shape[0] - n, 0), windows).astype(int):
        if np.asarray(weight[start:start + n, 0]).min() > 0.5:
            x = np.asarray(audio[start:start + n], dtype=np.float32).mean(axis=1)
            levels.append(20 * np.log10(np.sqrt(np.mean(x ** 2)) + 1e-9))
    return float(np.median(levels)) if levels else -20.0


def rise_weight(front, sr, music_db):
    """0 where the lead plays at its usual level, 1 where it has gone quiet, with a slow rise and a
    fast drop back. front: mono lead signal."""
    hop = max(int(sr * constants.LAYER_RISE_HOP_S), 1)
    n = len(front) // hop + 1
    pad = np.zeros(n * hop, dtype=np.float32)
    pad[:len(front)] = front
    lev = 20 * np.log10(np.sqrt((pad.reshape(n, hop) ** 2).mean(axis=1)) + 1e-9) - music_db
    lo, hi = constants.LAYER_RISE_QUIET_DB
    target = np.clip((hi - lev) / (hi - lo), 0, 1)
    up = np.exp(-constants.LAYER_RISE_HOP_S / constants.LAYER_RISE_ATTACK_S)
    down = np.exp(-constants.LAYER_RISE_HOP_S / constants.LAYER_RISE_RELEASE_S)
    w, out = float(target[0]), np.empty(n, dtype=np.float32)
    for i, x in enumerate(target):
        c = up if x > w else down
        w = c * w + (1 - c) * x
        out[i] = w
    return np.repeat(out, hop)[:len(front)]


def widen(x, width):
    """Side gain on a stereo block."""
    if width == 1.0 or x.shape[1] != 2:
        return x
    m = (x[:, 0] + x[:, 1]) / 2
    d = (x[:, 0] - x[:, 1]) / 2 * width
    return np.stack([m + d, m - d], axis=1)


def _shifted(arr, a, b, d):
    """arr[a - d : b - d] with zeros where that runs off either end (d > 0 delays)."""
    out = np.zeros((b - a, arr.shape[1]), dtype=np.float32)
    s0, s1 = a - d, b - d
    c0, c1 = max(s0, 0), min(s1, arr.shape[0])
    if c1 > c0:
        out[c0 - s0:c1 - s0] = np.asarray(arr[c0:c1], dtype=np.float32)
    return out


def ramp(cov, fade):
    """0..1 that rises over `fade` samples just inside each covered stretch."""
    g = uniform_filter1d(cov.astype(np.float32), size=2 * fade + 1)
    g = np.clip((g - 0.5) * 2, 0, 1)
    return g * cov


def crossover_mix(blocks, points_hz, band_sources, sr):
    """Each band taken from the chosen source (index into blocks), zero-phase Linkwitz-Riley splits."""
    out = np.zeros_like(blocks[0])
    edges = [0.0] + list(points_hz) + [sr / 2]
    for k, src_index in enumerate(band_sources[:len(edges) - 1]):
        x = blocks[src_index]
        lo, hi = edges[k], edges[k + 1]
        y = x
        if lo > 0:
            y = signal.sosfiltfilt(signal.butter(2, lo, btype="high", fs=sr, output="sos"), y, axis=0)
        if hi < sr / 2:
            y = signal.sosfiltfilt(signal.butter(2, hi, btype="low", fs=sr, output="sos"), y, axis=0)
        out += y
    return out


def blend(sources, sr, out_path, settings, progress=None, chunk_s=30.0):
    """Write the blended matrix to out_path. settings: blend_modes, crossover, gap_ranges."""
    total = sources[0]["audio"].shape[0]
    channels = sources[0]["audio"].shape[1]
    out, tmp = working_file.create(out_path, total, channels)
    modes = set(settings.get("blend_modes", ["layer", "gap_fill"]))
    fade = int(constants.GAP_FILL_FADE_S * sr)
    fir_len = max((len(s["match_fir"]) for s in sources if s.get("match_fir") is not None), default=1)
    margin = fade + fir_len
    room = any(is_room(s) for s in sources[1:])
    if room:
        margin = max(margin, int(room_layer.CONTEXT_S * sr))
    chunk = int(chunk_s * sr)
    gap_ranges = settings.get("gap_ranges", [])
    xo = settings.get("crossover", {})
    for i in range(0, total, chunk):
        a, b = max(0, i - margin), min(total, i + chunk + margin)
        lo, hi = i - a, i - a + min(chunk, total - i)
        covs, leads, layers = [], [], []
        for k, s in enumerate(sources):
            cov = np.asarray(s["weight"][a:b, 0]) > 0.5
            if k == 0 and gap_ranges:
                t = (np.arange(a, b) / sr)
                for g0, g1 in gap_ranges:
                    cov &= ~((t >= g0) & (t < g1))
            covs.append(cov)
            x = np.asarray(s["audio"][a:b], dtype=np.float32)
            if s.get("match_fir") is not None and k > 0:
                lead_x = np.stack([signal.oaconvolve(x[:, c], s["match_fir"], mode="same")
                                   for c in range(channels)], axis=1) * s["lead_gain"]
            else:
                lead_x = x * s.get("lead_gain", 1.0)
            leads.append(room_layer.open_lead(lead_x, sr) if room and k == 0 else lead_x)
            if k > 0 and s.get("layer", {}).get("enabled", False):
                # the layer's delay nudge happens here, so warped sources (and Adjusted outputs) stay
                # exactly on the master's clock
                late = constants.ROOM_DELAY_MS if is_room(s) else float(s["layer"].get("delay_ms", constants.LAYER_DELAY_MS))
                d = int(round(late / 1000 * sr))
                lx = _shifted(s["audio"], a, b, d)
                lw = _shifted(s["weight"], a, b, d)[:, 0]
                if is_room(s):
                    layers.append((room_layer.treat(lx, sr) * s["layer_gain"], lw > 0.5))
                    continue
                lx = signal.sosfilt(s["layer_sos"], lx, axis=0) if s.get("layer_sos") is not None else lx
                lx = widen(lx, float(s["layer"].get("width", constants.LAYER_WIDTH)))
                layers.append((lx * s["layer_gain"], lw > 0.5))
            else:
                layers.append(None)
        # lead shares by priority: master first, then each next source fills what is left
        remaining = np.ones(b - a, dtype=np.float32)
        mix = np.zeros((b - a, channels), dtype=np.float32)
        lead_share = []
        for k, cov in enumerate(covs):
            m = ramp(cov, fade) if (k == 0 or "gap_fill" in modes) else np.zeros(b - a, dtype=np.float32)
            share = remaining * m
            lead_share.append(share)
            remaining = remaining - share
        for k in range(len(sources)):
            mix += leads[k] * np.sqrt(np.clip(lead_share[k], 0, 1))[:, None]
        if "layer" in modes:
            front = mix.mean(axis=1)
            music_db = sources[0].get("music_db", -20.0)
            for k in range(1, len(sources)):
                if layers[k] is None:
                    continue
                lx, lcov = layers[k]
                under = sum(lead_share[j] for j in range(len(sources)) if j != k)
                rise_db = constants.ROOM_SWELL_DB if is_room(sources[k]) else \
                    float(sources[k]["layer"].get("rise_db", constants.LAYER_RISE_DB))
                g = ramp(lcov, fade) * np.clip(under, 0, 1)
                if rise_db > 0:
                    g = g * 10 ** (rise_weight(front, sr, music_db) * rise_db / 20)
                mix += lx * g[:, None]
        if "crossover" in modes and xo.get("band_sources"):
            ids = [int(v) - 1 for v in xo["band_sources"]]
            if all(0 <= v < len(sources) for v in ids):
                both = np.all([covs[v] for v in set(ids)], axis=0)
                w = ramp(both, fade)
                xmix = crossover_mix([leads[v] for v in range(len(sources))], xo.get("points_hz", [250.0]), ids, sr)
                mix = mix * (1 - w)[:, None] + xmix * w[:, None]
        out[i:i + (hi - lo)] = mix[lo:hi]
        if progress:
            progress(min((i + chunk) / total, 1.0))
    return working_file.finish(out, tmp, out_path)
