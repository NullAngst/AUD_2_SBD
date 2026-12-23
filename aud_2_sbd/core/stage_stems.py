"""Stem rebalance with Demucs (AI build only): split into stems, rebuild with a gain per stem.

Crowd noise mostly lands in "other", so pulling that stem down pulls the crowd down, along
with some guitar. Bundled Demucs runs on the CPU in 60 s chunks; an external Demucs (set in
Preferences) runs the whole stage input in one pass, on a GPU if the user's install has one.
"""
import os
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf
import soxr

from aud_2_sbd import constants
from aud_2_sbd.core import demucs_external, render_chunks, room_layer, working_file
from aud_2_sbd.core.stage_spec import Param, StageSpec

SPEC = StageSpec(
    id="stems", name="Stem rebalance (AI)", tier="repair", ai_only=True,
    help="htdemucs is faster; htdemucs_ft is better and about 4x slower.",
    params=(
        Param("model", "Model", "htdemucs", kind="choice", choices=constants.DEMUCS_MODELS),
        Param("vocals_db", "Vocals", 0.0, minimum=-24.0, maximum=6.0, step=0.5, unit="dB"),
        Param("drums_db", "Drums", 0.0, minimum=-24.0, maximum=6.0, step=0.5, unit="dB"),
        Param("bass_db", "Bass", 0.0, minimum=-24.0, maximum=6.0, step=0.5, unit="dB"),
        Param("other_db", "Other (crowd lands here)", -6.0, minimum=-24.0, maximum=6.0, step=0.5, unit="dB"),
    ),
)

_MODEL = {}


def available():
    try:
        import demucs  # noqa: F401
        import torch  # noqa: F401
    except ImportError:
        return False
    return True


def _bundled_models_dir():
    bundle = os.environ.get(constants.BUNDLE_ENV_VAR)
    return Path(bundle) / constants.DEMUCS_MODELS_RELATIVE if bundle else None


def _model(name):
    if name not in _MODEL:
        models = _bundled_models_dir()
        if models and models.exists():
            # Model weights ship inside the AppImage; point every cache Demucs might use at them
            os.environ.setdefault("TORCH_HOME", str(models / "torch"))
            os.environ.setdefault("HF_HOME", str(models / "hf"))
            os.environ.setdefault("HF_HUB_OFFLINE", "1")
        import torch
        from demucs.pretrained import get_model
        torch.set_num_threads(max(1, os.cpu_count() or 1))
        model = get_model(name)
        model.eval()
        _MODEL[name] = model
    return _MODEL[name]


def gains(params):
    return {s: 10 ** (float(params.get(f"{s}_db", 0.0)) / 20) for s in constants.DEMUCS_STEMS}


def _separate(block, sr, name):
    """(stems at the model's rate as {name: (channels, frames)}, that rate, frames in)."""
    import torch
    from demucs.apply import apply_model
    model = _model(name)
    x = np.asarray(block, dtype=np.float32)
    msr = model.samplerate
    y = soxr.resample(x, sr, msr, quality="HQ") if sr != msr else x
    with torch.no_grad():
        out = apply_model(model, torch.from_numpy(y.T.copy())[None], device="cpu", shifts=1, split=True,
                          overlap=0.25, progress=False)[0].numpy()
    return dict(zip(model.sources, out)), msr


def _back(y, msr, sr, frames):
    y = y.T
    if sr != msr:
        y = soxr.resample(y, msr, sr, quality="HQ")
    if len(y) < frames:
        y = np.pad(y, ((0, frames - len(y)), (0, 0)))
    return y[:frames].astype(np.float32)


def process(block, sr, params, ctx):
    stems, msr = _separate(block, sr, params.get("model", "htdemucs"))
    g = gains(params)
    return _back(sum(v * g.get(k, 1.0) for k, v in stems.items()), msr, sr, len(block))


def process_centre_vocal(block, sr, params, ctx):
    """The block with its lead vocal turned down in the centre only (core/room_layer.py)."""
    stems, msr = _separate(block, sr, params.get("model", "htdemucs"))
    vocal = _back(stems["vocals"], msr, sr, len(block))
    return room_layer.lower_centre(np.asarray(block, dtype=np.float32), vocal, params.get("db", constants.ROOM_VOCAL_DB))


def lower_centre_vocal(in_path, out_path, sr, demucs_cfg=None, progress=None):
    """A whole recording with the singer in the centre turned down, for a room layer from another night.
    Slow: it separates the vocal from all of it."""
    model = (demucs_cfg or {}).get("model", "htdemucs")
    if (demucs_cfg or {}).get("mode") == "external" and demucs_cfg.get("command"):
        src = working_file.open_read(in_path)
        with tempfile.TemporaryDirectory() as tmp:
            stems = _external_stems(src, sr, model, demucs_cfg, tmp, progress)
            out, tmp_path = working_file.create(out_path, src.shape[0], 2)
            with sf.SoundFile(stems["vocals"]) as f:
                resampler = soxr.ResampleStream(f.samplerate, sr, 2, dtype="float32", quality="HQ") if f.samplerate != sr else None
                pos = 0
                while pos < src.shape[0]:
                    v = f.read(1 << 20, dtype="float32", always_2d=True)
                    last = len(v) < (1 << 20)
                    v = resampler.resample_chunk(v, last=last) if resampler else v
                    n = min(len(v), src.shape[0] - pos)
                    out[pos:pos + n] = room_layer.lower_centre(np.asarray(src[pos:pos + n]), v[:n])
                    pos += n
                    if last:
                        break
                out[pos:] = src[pos:]
            return working_file.finish(out, tmp_path, out_path)
    return render_chunks.render(__name__, "process_centre_vocal", in_path, out_path, sr, {"model": model}, {}, progress,
                                None, chunk_s=60.0, margin_s=5.0, workers=1)


def render(in_path, out_path, sr, params, ctx=None, progress=None, first=None):
    demucs_cfg = (ctx or {}).get("demucs", {})
    if demucs_cfg.get("mode") == "external" and demucs_cfg.get("command"):
        return _render_external(in_path, out_path, sr, params, demucs_cfg, progress)
    # One process, all cores to torch, model loaded once
    return render_chunks.render(__name__, "process", in_path, out_path, sr, params, ctx, progress, first,
                                chunk_s=60.0, margin_s=5.0, workers=1)


def _external_stems(src, sr, model, cfg, tmp, progress):
    """{stem: wav path} from the user's own Demucs."""
    wav = Path(tmp) / "stage_input.wav"
    with sf.SoundFile(wav, "w", sr, src.shape[1], subtype="FLOAT") as f:
        for _, block in working_file.iter_blocks(src, 1 << 20):
            f.write(block)
    if progress:
        progress(0.1)
    stems = demucs_external.separate(cfg["command"], cfg.get("env", ""), model, wav, Path(tmp) / "out")
    if progress:
        progress(0.8)
    return stems


def _render_external(in_path, out_path, sr, params, cfg, progress):
    src = working_file.open_read(in_path)
    with tempfile.TemporaryDirectory() as tmp:
        stems = _external_stems(src, sr, params.get("model", "htdemucs"), cfg, tmp, progress)
        g = gains(params)
        arr, tmp_path = working_file.create(out_path, src.shape[0], src.shape[1])
        arr[:] = 0.0
        for name, p in stems.items():
            data, ssr = sf.read(p, dtype="float32", always_2d=True)
            if ssr != sr:
                data = soxr.resample(data, ssr, sr, quality="HQ")
            n = min(len(data), src.shape[0])
            arr[:n] += data[:n] * g[name]
        if progress:
            progress(1.0)
        return working_file.finish(arr, tmp_path, out_path)
