"""Noise reduction from a learned profile: tape hiss, or the crowd floor between songs."""
import numpy as np
import noisereduce as nr
from scipy import signal

from aud_2_sbd.core.stage_spec import Param, StageSpec

SPEC = StageSpec(
    id="noise", name="Noise reduction", tier="repair",
    help="Mark a stretch that is only noise (tape hiss before the music, crowd between songs) "
         "and Learn profile. Without a profile the quietest 2 seconds are used.",
    params=(
        Param("amount_pct", "Reduction amount", 50.0, minimum=0.0, maximum=100.0, step=1.0, unit="%"),
        Param("sensitivity", "Sensitivity (std. dev.)", 1.5, minimum=0.5, maximum=4.0, step=0.1,
              help="Lower treats more of the signal as noise."),
        Param("above_hz", "Only above", 4000.0, minimum=0.0, maximum=12000.0, step=100.0, unit="Hz",
              help="4000 to 6000 targets tape hiss and leaves the music body alone. 0 works on the full range, "
                   "which on an audience recording also eats into the music (bass and body thin out)."),
        Param("freq_smooth_hz", "Frequency smoothing", 500.0, minimum=0.0, maximum=2000.0, step=50.0, unit="Hz"),
        Param("time_smooth_ms", "Time smoothing", 50.0, minimum=0.0, maximum=500.0, step=10.0, unit="ms"),
        Param("stationary", "Steady noise (hiss)", True, kind="bool",
              help="Off adapts to changing noise like crowd, at the cost of more artifacts."),
        Param("profile_start_s", "Profile start", -1.0, minimum=-1.0, maximum=1e6, step=0.1, unit="s"),
        Param("profile_end_s", "Profile end", -1.0, minimum=-1.0, maximum=1e6, step=0.1, unit="s"),
    ),
    actions=(("learn_profile", "Learn profile from selection"),),
)


def quietest_clip(audio, sr, seconds=2.0, hop_s=0.5):
    """Fallback profile: the quietest non-silent stretch."""
    x = np.asarray(audio)
    n, hop = int(seconds * sr), int(hop_s * sr)
    best, best_rms = 0, np.inf
    for s in range(0, max(x.shape[0] - n, 1), hop):
        r = float(np.sqrt(np.mean(np.asarray(x[s:s + n], dtype=np.float64) ** 2)))
        if 1e-6 < r < best_rms:
            best, best_rms = s, r
    return np.asarray(x[best:best + n], dtype=np.float32)


def _reduce(x, sr, clip, params):
    amount = float(params.get("amount_pct", 50.0)) / 100
    out = np.empty_like(x)
    for c in range(x.shape[1]):
        out[:, c] = nr.reduce_noise(
            y=x[:, c], sr=sr, y_noise=clip[:, min(c, clip.shape[1] - 1)],
            stationary=bool(params.get("stationary", True)), prop_decrease=amount,
            n_std_thresh_stationary=float(params.get("sensitivity", 1.5)),
            freq_mask_smooth_hz=int(params.get("freq_smooth_hz", 500)) or 1,
            time_mask_smooth_ms=int(params.get("time_smooth_ms", 50)) or 1, n_jobs=1)
    return out


def process(block, sr, params, ctx):
    x = np.asarray(block, dtype=np.float32)
    clip = np.asarray(ctx.get("noise_clip"), dtype=np.float32) if ctx.get("noise_clip") is not None else None
    if clip is None or len(clip) < sr // 4:
        clip = quietest_clip(x, sr)
    above = float(params.get("above_hz", 4000.0))
    if above <= 0:
        return _reduce(x, sr, clip, params).astype(np.float32)
    # Linkwitz-Riley split (zero phase): only the top band is cleaned
    lo_sos = signal.butter(4, above, btype="low", fs=sr, output="sos")
    hi_sos = signal.butter(4, above, btype="high", fs=sr, output="sos")
    lo = signal.sosfiltfilt(lo_sos, x, axis=0).astype(np.float32)
    hi = signal.sosfiltfilt(hi_sos, x, axis=0).astype(np.float32)
    clip_hi = signal.sosfiltfilt(hi_sos, clip, axis=0).astype(np.float32)
    return (lo + _reduce(hi, sr, clip_hi, params)).astype(np.float32)
