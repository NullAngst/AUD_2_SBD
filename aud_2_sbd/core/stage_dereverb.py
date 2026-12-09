"""Dereverb with weighted prediction error (nara_wpe). Experimental: results vary a lot by venue."""
import numpy as np

from aud_2_sbd.core.stage_spec import Param, StageSpec

SPEC = StageSpec(
    id="dereverb", name="Dereverb", tier="repair",
    help="Experimental. Cuts room tails, can thin out the music. Start with a low mix.",
    params=(
        Param("mix_pct", "Mix", 40.0, minimum=0.0, maximum=100.0, step=1.0, unit="%"),
        Param("taps", "Prediction taps", 10, kind="int", minimum=2, maximum=30, step=1),
        Param("delay", "Prediction delay", 3, kind="int", minimum=1, maximum=10, step=1),
        Param("iterations", "Iterations", 3, kind="int", minimum=1, maximum=6, step=1),
    ),
)

FFT_SIZE = 512
FFT_SHIFT = 128


def process(block, sr, params, ctx):
    from nara_wpe.utils import istft, stft
    from nara_wpe.wpe import wpe
    x = np.asarray(block, dtype=np.float64)
    spec = stft(x.T, size=FFT_SIZE, shift=FFT_SHIFT).transpose(2, 0, 1)
    z = wpe(spec, taps=int(params.get("taps", 10)), delay=int(params.get("delay", 3)),
            iterations=int(params.get("iterations", 3)), statistics_mode="full").transpose(1, 2, 0)
    y = istft(z, size=FFT_SIZE, shift=FFT_SHIFT).T[:len(x)]
    if len(y) < len(x):
        y = np.pad(y, ((0, len(x) - len(y)), (0, 0)))
    mix = float(params.get("mix_pct", 40.0)) / 100
    return (x * (1 - mix) + y * mix).astype(np.float32)
