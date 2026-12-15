"""Playback: a sounddevice output stream fed by a render thread running the live chain.

The audio callback only copies blocks out of a short queue. A separate render thread reads the
processed audio, runs the live chain and fills that queue about PLAYBACK_AHEAD_S ahead. Keeping
the chain out of the callback matters: the callback has a hard deadline (46 ms at 2048 frames),
and Python threads share one interpreter lock with the repair render, the preview and the UI.
When the chain ran inside the callback, a busy moment meant missed deadlines over and over,
which sounds like silence, and any exception inside the callback stopped the stream for good.

Also: seek, loop region, A/B against the original (level matched by default, since louder always
sounds better), bypass, delta listen for one stage, meters, and a watchdog that restarts a stream
that stopped calling back. While a full repair render runs, a preview buffer covering the loop
region can stand in for the processed audio.
"""
import collections
import ctypes.util
import os
import sys
import threading
import time
import traceback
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


def _log(message):
    """Playback problems go to a log file as well as the status bar, so a report can include them."""
    try:
        constants.PLAYBACK_LOG.parent.mkdir(parents=True, exist_ok=True)
        with open(constants.PLAYBACK_LOG, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + message.rstrip() + "\n")
    except OSError:
        pass


class PlaybackEngine:
    def __init__(self):
        # self.lock guards sources, chain and settings; the render thread holds it for one block
        # at a time. Change the live chain only through update_stage() or under this lock.
        self.lock = threading.RLock()
        self.stream = None
        self.sr = 48000
        self.processed = None        # repair or matrix output, (frames, ch)
        self.original = None         # working file of source 1, for A/B
        self.preview = None          # (start_frame, array) standing in for processed audio
        self.chain = None
        self.loop = None             # (start_frame, end_frame)
        self.level_match = True
        self.ab_gain = 1.0
        self.device = None
        self.meter_out = None
        self.spectrum_in = np.zeros(4096, dtype=np.float32)
        self.spectrum_out = np.zeros(4096, dtype=np.float32)
        self.on_position = None
        self.last_error = None       # newest playback problem, for the status bar
        self.underruns = 0           # callbacks that found the queue empty while playing
        self._ab_original = False
        self._ab_offset = 0
        self._bypass = False
        self._delta_stage = None
        self._playing = False
        self._pos = 0                # frame at the speakers
        self._read_pos = 0           # next frame the render thread reads
        self._generation = 0         # bumped on any jump, so stale queued audio is dropped
        self._queue = collections.deque()    # (generation, start_frame, block_out)
        self._queued = 0
        self._head = None            # block being played: [generation, start_frame, block, offset]
        self._wake = threading.Condition(threading.Lock())
        self._thread = None
        self._quit = False
        self._last_callback = 0.0
        self._recent = collections.deque()   # (start_frame, block_out) of the last seconds played, for A/B
        self._recent_frames = 0
        # hand the interpreter lock over sooner, so neither thread waits long for the other
        if sys.getswitchinterval() > 0.001:
            sys.setswitchinterval(0.001)

    # setup
    def set_sources(self, processed, original, sr):
        with self.lock:
            self.processed, self.original, self.sr = processed, original, sr
            self.meter_out = level_meter.LevelMeter(sr)
            self.preview = None
            self._jump(min(self._pos, self.length - 1) if self.length else 0)

    def set_chain(self, chain):
        with self.lock:
            self.chain = chain
            self._jump(self._pos)

    def update_stage(self, live_settings, stage_id, sr, ctx=None):
        """Change one live stage while playing. Waits for the block being rendered, so the plugin
        is never changed in the middle of processing."""
        with self.lock:
            if self.chain is not None:
                # no flush: the queued PLAYBACK_AHEAD_S plays out and the change follows it, which
                # is smoother than a gap on every knob turn
                self.chain.update_stage(live_settings, stage_id, sr, ctx)

    def set_preview(self, start_frame, array):
        with self.lock:
            self.preview = (int(start_frame), np.asarray(array, dtype=np.float32)) if array is not None else None
            self._flush_queue()

    @property
    def length(self):
        return 0 if self.processed is None else self.processed.shape[0]

    @property
    def pos(self):
        return self._pos

    @property
    def playing(self):
        return self._playing

    # settings that change what is heard: drop queued audio so the change is immediate
    @property
    def ab_original(self):
        return self._ab_original

    @ab_original.setter
    def ab_original(self, value):
        # the original is held back by the chain's own delay, so switching never jumps in time
        offset = self.chain.latency() if (value and self.chain is not None) else 0
        with self.lock:
            self._ab_original = bool(value)
            self._ab_offset = offset
            self._flush_queue()

    @property
    def bypass(self):
        return self._bypass

    @bypass.setter
    def bypass(self, value):
        with self.lock:
            self._bypass = bool(value)
            self._flush_queue()

    @property
    def delta_stage(self):
        return self._delta_stage

    @delta_stage.setter
    def delta_stage(self, value):
        with self.lock:
            self._delta_stage = value
            self._flush_queue()

    # transport
    def play(self):
        if self.processed is None:
            return
        with self.lock:
            if self.length and self._pos >= self.length - 1 and not self.loop:
                self._jump(0)
            self._start_thread()
            if self.stream is None:
                self._open_stream()
            self._playing = True
            self._last_callback = time.monotonic()
        with self._wake:
            self._wake.notify()

    def pause(self):
        with self.lock:
            self._playing = False
            self._flush_queue()

    def stop(self):
        with self.lock:
            self._playing = False
            self._close_stream()
            self._flush_queue()
            if self.chain:
                self.chain.reset()

    def shutdown(self):
        """Stop everything, the render thread included. Call when the window closes."""
        self.stop()
        self._quit = True
        with self._wake:
            self._wake.notify()

    def seek(self, frame):
        with self.lock:
            self._jump(int(max(0, min(frame, max(self.length - 1, 0)))))

    def set_loop(self, start, end):
        with self.lock:
            self.loop = (int(start), int(end)) if start is not None and end is not None and end > start else None
            if self.loop and not self.loop[0] <= self._pos < self.loop[1]:
                self._jump(self.loop[0])
            else:
                self._flush_queue()

    def watchdog(self):
        """Call from the UI timer. Restarts a stream that stopped calling back while playing and
        returns a message for the status bar when it did, else None."""
        if not self._playing or self.stream is None:
            return None
        if time.monotonic() - self._last_callback < constants.PLAYBACK_STALL_S:
            return None
        message = "Audio output stopped responding; restarted it."
        _log(message + f" device={self.device!r} sr={self.sr}")
        with self.lock:
            self._close_stream()
            try:
                self._open_stream()
            except Exception as e:  # noqa: BLE001 - report it, the user can pick another device
                self._playing = False
                self.last_error = f"Could not reopen the audio device: {e}"
                _log(self.last_error)
                return self.last_error
            self._last_callback = time.monotonic()
            self._flush_queue()
        return message

    def update_ab_gain(self):
        """Level-match A to B: loudness of the last seconds heard through the chain against the
        original over the same span. Uses what was already rendered, so it costs nothing in the
        audio path. Before anything has played, the processed audio without the live chain stands in."""
        if self.processed is None or self.original is None:
            return
        with self.lock:
            recent = list(self._recent)
            pos = self._pos
        if recent:
            first = recent[0][0]
            proc = np.concatenate([blk for _, blk in recent])
        else:
            first = pos
            proc = np.asarray(self.processed[pos:pos + int(constants.AB_MATCH_SECONDS * self.sr)], dtype=np.float32)
        oa = self._orig_index(first)
        orig = np.asarray(self.original[oa:oa + len(proc)], dtype=np.float32)
        lp, lo = analyze_loudness.integrated_lufs(proc, self.sr), analyze_loudness.integrated_lufs(orig, self.sr)
        self.ab_gain = 10 ** ((lp - lo) / 20) if np.isfinite(lp) and np.isfinite(lo) else 1.0

    # internals: stream
    def _open_stream(self):
        sd = import_sounddevice()
        self.stream = sd.OutputStream(samplerate=self.sr, channels=2, dtype="float32",
                                      blocksize=constants.PLAYBACK_BLOCK, device=self.device,
                                      latency=constants.PLAYBACK_LATENCY, callback=self._callback)
        self.stream.start()

    def _close_stream(self):
        if self.stream is None:
            return
        stream, self.stream = self.stream, None
        try:
            stream.stop()
            stream.close()
        except Exception as e:  # noqa: BLE001 - a dead stream may refuse to stop; it is gone either way
            _log(f"closing the stream: {e}")

    def _callback(self, outdata, frames, time_info, status):
        """Real-time: copy queued audio out, nothing else. Never raises, since an exception here
        makes sounddevice stop the stream."""
        self._last_callback = time.monotonic()
        try:
            outdata[:] = 0
            if status is not None and status.output_underflow:
                self.underruns += 1
            if not self._playing:
                return
            filled = 0
            gen = self._generation
            head = self._head
            while filled < frames:
                if head is None or head[0] != gen:
                    try:
                        g, start, block = self._queue.popleft()
                    except IndexError:          # empty, or a flush cleared it just now
                        head = None
                        break
                    self._queued -= len(block)
                    head = [g, start, block, 0] if g == gen else None
                    continue
                g, start, block, off = head
                take = min(frames - filled, len(block) - off)
                outdata[filled:filled + take] = block[off:off + take]
                filled += take
                off += take
                self._pos = start + off
                head = None if off >= len(block) else [g, start, block, off]
            self._head = head
            if filled < frames and self._playing:
                if self._read_pos >= self._end() and not self.loop and not self._queue and self._head is None:
                    self._playing = False          # reached the end
                else:
                    self.underruns += 1
            if filled and self.meter_out is not None:
                self.meter_out.feed(outdata[:filled])
                self.spectrum_out = outdata[:filled].mean(axis=1)[-4096:].copy()
        except Exception:  # noqa: BLE001 - see docstring
            self.last_error = "Playback callback error, see " + str(constants.PLAYBACK_LOG)
            _log(traceback.format_exc())
        finally:
            with self._wake:
                self._wake.notify()

    # internals: render thread
    def _start_thread(self):
        if self._thread is None or not self._thread.is_alive():
            self._quit = False
            self._thread = threading.Thread(target=self._render_loop, name="playback-render", daemon=True)
            self._thread.start()

    def _render_loop(self):
        ahead = int(constants.PLAYBACK_AHEAD_S * self.sr)
        while not self._quit:
            with self._wake:
                while not self._quit and (not self._playing or self._queued >= ahead):
                    self._wake.wait(0.05)
                    ahead = int(constants.PLAYBACK_AHEAD_S * self.sr)
            if self._quit:
                return
            try:
                if not self._render_one():
                    with self._wake:
                        self._wake.wait(0.05)
            except Exception:  # noqa: BLE001 - keep the thread alive; report and pause
                self.last_error = "Playback render error, see " + str(constants.PLAYBACK_LOG)
                _log(traceback.format_exc())
                with self.lock:
                    self._playing = False
                    self._flush_queue()

    def _render_one(self):
        """Render one block into the queue. False when there was nothing to render."""
        with self.lock:
            if self.processed is None or not self._playing:
                return False
            gen = self._generation
            end = self._end()
            frame = self._read_pos
            if frame >= end:
                if not self.loop:
                    return False                 # the callback notices the end once the queue drains
                frame = self.loop[0]
                if self.chain:
                    self.chain.reset()
            n = min(constants.PLAYBACK_BLOCK, end - frame)
            if self._ab_original and self.original is not None:
                oi = self._orig_index(frame) - self._ab_offset
                block = np.asarray(self.original[max(oi, 0):max(oi + n, 0)], dtype=np.float32)
                if oi < 0 and len(block) < n:
                    block = np.concatenate([np.zeros((n - len(block), block.shape[1] if block.ndim == 2 else 2),
                                                     dtype=np.float32), block.reshape(-1, 2)])
                if self.level_match:
                    block = block * self.ab_gain
                if len(block):
                    self.spectrum_in = block.mean(axis=1)[-4096:].copy()
            elif self._delta_stage == live_chain.ALL and self.original is not None:
                # what the whole cleanup takes out: repairs and live stages (not Loudness) against
                # the original, held back by the same delay so the two line up
                block = self._read(frame, n)
                if self.chain is not None:
                    block = self.chain.process(block, delta_stage=live_chain.ALL)
                    lag = self.chain.latency_before_loudness()
                else:
                    lag = 0
                oi = self._orig_index(frame) - lag
                orig = np.asarray(self.original[max(oi, 0):max(oi + len(block), 0)], dtype=np.float32).reshape(-1, 2)
                if len(orig) < len(block):
                    pad = np.zeros((len(block) - len(orig), 2), dtype=np.float32)
                    orig = np.concatenate([pad, orig]) if oi < 0 else np.concatenate([orig, pad])
                block = np.asarray(block, dtype=np.float32).reshape(-1, 2) - orig
            else:
                block = self._read(frame, n)
                if len(block):
                    self.spectrum_in = block.mean(axis=1)[-4096:].copy()
                if self.chain is not None:
                    block = self.chain.process(block, delta_stage=self._delta_stage, bypass=self._bypass)
            block = np.asarray(block, dtype=np.float32)
            if block.ndim == 1:
                block = block[:, None]
            if block.shape[1] == 1:
                block = np.repeat(block, 2, axis=1)
            if len(block) < n:
                block = np.concatenate([block, np.zeros((n - len(block), 2), dtype=np.float32)])
            block = np.nan_to_num(block[:n, :2], nan=0.0, posinf=0.0, neginf=0.0)
            self._read_pos = frame + n
            block = np.ascontiguousarray(block)
            self._queue.append((gen, frame, block))
            self._queued += n
            if not self._ab_original:
                self._recent.append((frame, block))
                self._recent_frames += n
                while self._recent_frames > constants.AB_MATCH_SECONDS * self.sr and len(self._recent) > 1:
                    self._recent_frames -= len(self._recent.popleft()[1])
            return True

    def _jump(self, frame):
        """Move the play position: drop queued audio and restart the chain's memory."""
        self._pos = frame
        self._recent.clear()
        self._recent_frames = 0
        self._flush_queue()
        if self.chain:
            self.chain.reset()

    def _flush_queue(self):
        self._generation += 1
        self._queue.clear()
        self._queued = 0
        self._head = None
        self._read_pos = self._pos
        with self._wake:
            self._wake.notify()

    def _end(self):
        return self.loop[1] if self.loop else self.length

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
