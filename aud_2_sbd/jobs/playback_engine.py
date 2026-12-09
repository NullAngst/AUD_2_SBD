"""Playback: a sounddevice output stream running the live chain on the processed audio.

Plays the repair (or matrix) output through the live chain, with seek, loop region, A/B
against the original (level matched by default, since louder always sounds better), bypass,
delta listen for one stage, and meters. While a full repair render is running, a preview
buffer covering the loop region can stand in for the processed audio.
"""
import ctypes.util
import os
import threading
from pathlib import Path

import numpy as np

from aud_2_sbd import constants
from aud_2_sbd.core import analyze_loudness, level_meter, live_chain


def import_sounddevice():
    """sounddevice finds PortAudio through the system library search; inside the AppImage, point it
    at the bundled copy first so playback works on systems without PortAudio installed."""
    bundle = os.environ.get(constants.BUNDLE_ENV_VAR)
    lib = Path(bundle) / constants.BUNDLED_LIB_DIR / "libportaudio.so.2" if bundle else None
    if lib is not None and lib.exists():
        original = ctypes.util.find_library
        ctypes.util.find_library = lambda name: str(lib) if name == "portaudio" else original(name)
        try:
            import sounddevice
        finally:
            ctypes.util.find_library = original
        return sounddevice
    import sounddevice
    return sounddevice


class PlaybackEngine:
    def __init__(self):
        self.lock = threading.RLock()
        self.stream = None
        self.sr = 48000
        self.processed = None        # repair or matrix output, (frames, ch)
        self.original = None         # working file of source 1, for A/B
        self.preview = None          # (start_frame, array) standing in for processed audio
        self.chain = None
        self.pos = 0
        self.playing = False
        self.loop = None             # (start_frame, end_frame)
        self.ab_original = False
        self.level_match = True
        self.ab_gain = 1.0
        self.bypass = False
        self.delta_stage = None
        self.device = None
        self.meter_out = None
        self.spectrum_in = np.zeros(4096, dtype=np.float32)
        self.spectrum_out = np.zeros(4096, dtype=np.float32)
        self.on_position = None

    # setup
    def set_sources(self, processed, original, sr):
        with self.lock:
            self.processed, self.original, self.sr = processed, original, sr
            self.pos = min(self.pos, self.length - 1) if self.length else 0
            self.meter_out = level_meter.LevelMeter(sr)
            self.preview = None

    def set_chain(self, chain):
        with self.lock:
            self.chain = chain

    def set_preview(self, start_frame, array):
        with self.lock:
            self.preview = (int(start_frame), np.asarray(array, dtype=np.float32)) if array is not None else None

    @property
    def length(self):
        return 0 if self.processed is None else self.processed.shape[0]

    # transport
    def play(self):
        sd = import_sounddevice()
        if self.processed is None:
            return
        with self.lock:
            if self.stream is None:
                self.stream = sd.OutputStream(samplerate=self.sr, channels=2, dtype="float32",
                                              blocksize=constants.PLAYBACK_BLOCK, device=self.device,
                                              callback=self._callback)
                self.stream.start()
            self.playing = True

    def pause(self):
        with self.lock:
            self.playing = False

    def stop(self):
        with self.lock:
            self.playing = False
            if self.stream is not None:
                self.stream.stop()
                self.stream.close()
                self.stream = None
            if self.chain:
                self.chain.reset()

    def seek(self, frame):
        with self.lock:
            self.pos = int(max(0, min(frame, max(self.length - 1, 0))))
            if self.chain:
                self.chain.reset()

    def set_loop(self, start, end):
        with self.lock:
            self.loop = (int(start), int(end)) if start is not None and end is not None and end > start else None

    def update_ab_gain(self, seconds=30.0):
        """Level-match A to B: loudness of the original and the processed audio around the playhead."""
        if self.processed is None or self.original is None:
            return
        n = int(seconds * self.sr)
        a = self.pos
        proc = np.asarray(self.processed[a:a + n], dtype=np.float32)
        if self.chain:
            c = live_chain.Chain([(s, p) for s, p in self.chain.stages])
            proc = np.concatenate([c.process(proc[i:i + 4096]) for i in range(0, len(proc), 4096)]) if len(proc) else proc
        oa = self._orig_index(a)
        orig = np.asarray(self.original[oa:oa + n], dtype=np.float32)
        lp, lo = analyze_loudness.integrated_lufs(proc, self.sr), analyze_loudness.integrated_lufs(orig, self.sr)
        self.ab_gain = 10 ** ((lp - lo) / 20) if np.isfinite(lp) and np.isfinite(lo) else 1.0
        if self.chain:
            self.chain.reset()

    def _orig_index(self, frame):
        if self.original is None or not self.length:
            return frame
        return int(frame * self.original.shape[0] / self.length)

    def _read(self, frame, n):
        if self.preview is not None:
            p0, arr = self.preview
            if p0 <= frame and frame + n <= p0 + len(arr):
                return arr[frame - p0:frame - p0 + n]
        return np.asarray(self.processed[frame:frame + n], dtype=np.float32)

    def _callback(self, outdata, frames, time_info, status):
        with self.lock:
            if not self.playing or self.processed is None:
                outdata[:] = 0
                return
            end = self.loop[1] if self.loop else self.length
            if self.pos >= end:
                if self.loop:
                    self.pos = self.loop[0]
                    if self.chain:
                        self.chain.reset()
                else:
                    self.playing = False
                    outdata[:] = 0
                    return
            n = min(frames, end - self.pos)
            if self.ab_original and self.original is not None:
                oi = self._orig_index(self.pos)
                block = np.asarray(self.original[oi:oi + n], dtype=np.float32)
                if self.level_match:
                    block = block * self.ab_gain
                self.spectrum_in = block.mean(axis=1)[-4096:] if len(block) else self.spectrum_in
            else:
                block = self._read(self.pos, n)
                self.spectrum_in = block.mean(axis=1)[-4096:] if len(block) else self.spectrum_in
                if self.chain is not None:
                    block = self.chain.process(block, delta_stage=self.delta_stage, bypass=self.bypass)
            if block.shape[1] == 1:
                block = np.repeat(block, 2, axis=1)
            out = np.zeros((frames, 2), dtype=np.float32)
            m = min(len(block), frames)
            out[:m] = block[:m]
            outdata[:] = out
            if self.meter_out:
                self.meter_out.feed(out[:m] if m else out)
            self.spectrum_out = out[:m].mean(axis=1)[-4096:] if m else self.spectrum_out
            self.pos += n


class DiffArray:
    """Read-only view of a - b, for delta listening to a repair stage (same length in and out)."""

    def __init__(self, a, b):
        self.a, self.b = a, b
        self.shape = (min(a.shape[0], b.shape[0]), a.shape[1])

    def __getitem__(self, key):
        return np.asarray(self.a[key], dtype=np.float32) - np.asarray(self.b[key], dtype=np.float32)


def list_devices():
    """Output devices as (index, name) pairs."""
    try:
        sd = import_sounddevice()
        return [(i, d["name"]) for i, d in enumerate(sd.query_devices()) if d.get("max_output_channels", 0) >= 2]
    except Exception:  # noqa: BLE001 - no audio backend means no devices to list, not a crash
        return []
