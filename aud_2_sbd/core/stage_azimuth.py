"""Azimuth: measure the delay between channels and line them back up (hollow, phasey cassettes)."""
import numpy as np
from scipy import signal

from aud_2_sbd.core.stage_spec import Param, StageSpec

SPEC = StageSpec(
    id="azimuth", name="Azimuth", tier="repair",
    help="Positive delay means the right channel arrives late and is pulled earlier.",
    params=(
        Param("delay_samples", "Right channel late by", 0.0, minimum=-40.0, maximum=40.0, step=0.01,
              unit="samples"),
    ),
    actions=(("detect", "Detect"),),
)


def detect(audio, sr, excerpt_s=20.0, excerpts=6):
    """Median inter-channel delay over a few excerpts, from band-passed cross-correlation."""
    x = np.asarray(audio)
    if x.shape[1] < 2:
        return 0.0
    sos = signal.butter(4, [1000, min(8000, sr / 2 - 100)], btype="band", fs=sr, output="sos")
    n = int(excerpt_s * sr)
    starts = np.linspace(0, max(x.shape[0] - n, 0), excerpts).astype(int)
    found = []
    max_lag = 64
    for s in starts:
        seg = signal.sosfiltfilt(sos, np.asarray(x[s:s + n], dtype=np.float64), axis=0)
        left, right = seg[:, 0], seg[:, 1]
        if np.std(left) < 1e-6 or np.std(right) < 1e-6:
            continue
        c = signal.correlate(right, left, mode="full")
        lags = signal.correlation_lags(len(right), len(left), mode="full")
        m = np.abs(lags) <= max_lag
        c, lags = c[m], lags[m]
        j = int(np.argmax(c))
        d = 0.0
        if 0 < j < len(c) - 1:
            den = c[j - 1] - 2 * c[j] + c[j + 1]
            d = 0.5 * (c[j - 1] - c[j + 1]) / den if den else 0.0
        found.append(lags[j] + d)
    return float(np.median(found)) if found else 0.0


def fractional_delay_fir(delay, taps=63):
    """Windowed-sinc filter that delays by a fractional number of samples (centered at taps//2)."""
    n = np.arange(taps) - (taps - 1) / 2
    h = np.sinc(n - delay) * np.blackman(taps)
    return h / h.sum()


def process(block, sr, params, ctx):
    x = np.array(block, dtype=np.float32, copy=True)
    d = float(params.get("delay_samples", 0.0))
    if abs(d) < 1e-3 or x.shape[1] < 2:
        return x
    taps = 63 + 2 * int(np.ceil(abs(d)))
    center = (taps - 1) // 2
    # Pull the late channel earlier by d samples, keep the other aligned through the same latency
    h_right = fractional_delay_fir(-d, taps)
    h_left = fractional_delay_fir(0.0, taps)
    x[:, 0] = np.convolve(x[:, 0], h_left)[center:center + len(x)]
    x[:, 1] = np.convolve(x[:, 1], h_right)[center:center + len(x)]
    return x
