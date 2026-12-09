"""Run a Demucs the user installed (with GPU PyTorch) as a subprocess and read its stems back."""
import os
import shlex
import subprocess
import tempfile
import time
from pathlib import Path

import numpy as np
import soundfile as sf

from aud_2_sbd import constants


def parse_env(text):
    """KEY=VALUE pairs, one per line or space separated."""
    env = {}
    for token in shlex.split(text or ""):
        if "=" in token:
            k, v = token.split("=", 1)
            env[k.strip()] = v
    return env


def separate(command, env_text, model, wav_path, out_dir):
    """demucs -n MODEL -o OUT --float32 file.wav; returns {stem: path}."""
    cmd = shlex.split(command) + ["-n", model, "-o", str(out_dir), "--float32", str(wav_path)]
    env = dict(os.environ)
    env.update(parse_env(env_text))
    result = subprocess.run(cmd, capture_output=True, text=True, env=env)
    if result.returncode != 0:
        raise RuntimeError(f"External Demucs failed:\n{result.stderr[-2000:]}")
    stem_dir = Path(out_dir) / model / Path(wav_path).stem
    stems = {s: stem_dir / f"{s}.wav" for s in constants.DEMUCS_STEMS}
    missing = [s for s, p in stems.items() if not p.exists()]
    if missing:
        raise RuntimeError(f"External Demucs did not write: {', '.join(missing)}")
    return stems


def test(command, env_text, model):
    """Separate 10 seconds of noise and report how long it took against real time, plus the device
    line Demucs prints, so the user can see whether the GPU was used."""
    with tempfile.TemporaryDirectory() as tmp:
        wav = Path(tmp) / "test.wav"
        rng = np.random.default_rng(0)
        sf.write(wav, (rng.standard_normal((441000, 2)) * 0.05).astype(np.float32), 44100)
        env = dict(os.environ)
        env.update(parse_env(env_text))
        t0 = time.time()
        result = subprocess.run(shlex.split(command) + ["-n", model, "-o", tmp, str(wav)],
                                capture_output=True, text=True, env=env)
        took = time.time() - t0
        device = ""
        for line in (result.stdout + result.stderr).splitlines():
            if "cuda" in line.lower() or "rocm" in line.lower() or "device" in line.lower():
                device = line.strip()
        return {"ok": result.returncode == 0, "seconds": took, "speed_x": 10.0 / took if took else 0.0,
                "device": device or "not reported", "log": (result.stdout + result.stderr)[-1500:]}
