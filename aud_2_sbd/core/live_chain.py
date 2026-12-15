"""Build the live chain from the live stages' settings and run blocks through it.

Supports bypassing one stage or the whole chain, and delta listen: hearing only what one
stage changes (its output minus its input). If the delta has music in it, the stage is set too hard.

Delta listen delays the stage's input by the stage's own latency before subtracting. Without that,
any stage with lookahead or a linear-phase filter (the limiter in Loudness, Reference match) gives
a "delta" that is mostly the music against a slightly late copy of itself: it sounds awful, and
louder than the music, whether or not the stage removes anything.
"""
import numpy as np
from scipy import signal

from aud_2_sbd.core import stage_registry

ALL = "all"         # delta_stage for the whole chain: the cleanup before Loudness, for "what is removed"
FRAC_HALF = 16      # fractional-delay filter: 2 * FRAC_HALF + 1 taps, FRAC_HALF samples of its own delay


def _group_delay(h, sr):
    """Delay of an impulse response in samples, with fractions: the slope of its phase where it has
    energy, 200 Hz to 4 kHz. Oversampling stages (the true-peak limiter) delay by half samples."""
    n = len(h)
    k0 = int(np.argmax(np.abs(h)))
    H = np.fft.rfft(np.roll(h, -k0))
    f = np.fft.rfftfreq(n, 1 / sr)
    m = (f >= 200) & (f <= 4000) & (np.abs(H) > np.abs(H).max() * 0.1)
    if m.sum() < 8:
        return float(k0)
    ph = np.unwrap(np.angle(H[m]))
    slope = np.polyfit(2 * np.pi * f[m] / sr, ph, 1)[0]
    return float(k0 - slope)


def stage_latency(module, values, sr, ctx=None, block=2048):
    """Samples of delay through one stage (fractions included), from a quiet impulse through a fresh build."""
    try:
        proc = module.build(values, sr, ctx or {})
    except (FileNotFoundError, KeyError, ValueError, RuntimeError):
        return 0
    if proc is None:
        return 0
    n = sr // 2
    x = np.zeros((n, 2), dtype=np.float32)
    pos = n // 4
    x[pos] = 0.01
    out = np.concatenate([proc.process(x[i:i + block]) for i in range(0, n, block)])
    d = _group_delay(out[pos:, 0] / 0.01, sr)
    return max(d, 0.0)


class _Delay:
    """Streaming delay by a fractional number of samples: whole samples through a buffer, the rest
    through a short windowed-sinc filter."""

    def __init__(self, samples, channels):
        whole = int(np.floor(samples))
        frac = samples - whole
        self.fir = None
        if frac > 0.02 and frac < 0.98 and whole >= FRAC_HALF:
            k = np.arange(2 * FRAC_HALF + 1)
            h = np.sinc(k - FRAC_HALF - frac) * np.kaiser(len(k), 8.0)
            self.fir = (h / h.sum()).astype(np.float64)
            self.zi = np.zeros((len(self.fir) - 1, channels))
            whole -= FRAC_HALF
        else:
            whole = int(round(samples))
        self.buf = np.zeros((whole, channels), dtype=np.float32)

    def process(self, x):
        if len(self.buf):
            ext = np.concatenate([self.buf, x])
            self.buf, x = ext[len(x):], ext[:len(x)]
        if self.fir is not None:
            x, self.zi = signal.lfilter(self.fir, [1.0], x, axis=0, zi=self.zi)
        return np.asarray(x, dtype=np.float32)


class Chain:
    def __init__(self, stages, sr=None, values=None, ctx=None):
        self.stages = stages          # list of (stage_id, processor)
        self.errors = {}
        self.sr = sr
        self.values = dict(values or {})   # stage_id -> the values each processor was built from
        self.ctx = ctx or {}
        self._latency = {}                 # stage_id -> samples, measured when first needed
        self._delay = None                 # (stage_id, buffer) for delta listen

    def latency_of(self, stage_id):
        if stage_id not in self._latency:
            module = stage_registry.by_id(stage_id)
            v = self.values.get(stage_id)
            self._latency[stage_id] = stage_latency(module, v, self.sr, self.ctx) if v and self.sr else 0
        return self._latency[stage_id]

    def latency(self):
        """Whole samples of delay through the whole chain."""
        return int(round(sum(self.latency_of(sid) for sid, _ in self.stages)))

    def latency_before_loudness(self):
        return int(round(sum(self.latency_of(sid) for sid, _ in self.stages if sid != "loudness")))

    def _delayed(self, stage_id, x):
        n = self.latency_of(stage_id)
        if n < 0.02:
            return x
        if self._delay is None or self._delay[0] != stage_id:
            self._delay = (stage_id, _Delay(n, x.shape[1]))
        return self._delay[1].process(x)

    def update_stage(self, live_settings, stage_id, sr, ctx=None):
        """Apply new settings to one stage: in place when the stage supports it (no plugin reload),
        else rebuild just that stage. Keeps chain order."""
        module = stage_registry.by_id(stage_id)
        values = stage_registry.values(live_settings, module)
        self.values[stage_id] = values
        self._latency.pop(stage_id, None)
        self.sr = self.sr or sr
        current = dict(self.stages).get(stage_id)
        if not values.get("enabled"):
            self.stages = [(s, p) for s, p in self.stages if s != stage_id]
            return
        if current is not None and hasattr(module, "update"):
            try:
                if module.update(current, values, sr):
                    return
            except (KeyError, ValueError) as e:
                self.errors[stage_id] = str(e)
                return
        try:
            proc = module.build(values, sr, ctx or {})
        except (FileNotFoundError, KeyError, ValueError, RuntimeError) as e:
            self.errors[stage_id] = str(e)
            return
        self.errors.pop(stage_id, None)
        order = [m.SPEC.id for m in stage_registry.LIVE]
        rest = [(s, p) for s, p in self.stages if s != stage_id]
        if proc is not None:
            rest.append((stage_id, proc))
        self.stages = sorted(rest, key=lambda sp: order.index(sp[0]))

    def process(self, block, delta_stage=None, bypass=False):
        x = np.asarray(block, dtype=np.float32)
        if delta_stage == ALL:
            # everything but Loudness: a level change is not something taken out
            for sid, proc in self.stages:
                if sid != "loudness":
                    x = proc.process(x)
            return x
        if bypass:
            return x
        delta = None
        for sid, proc in self.stages:
            y = proc.process(x)
            if sid == delta_stage:
                n = min(len(x), len(y))
                # a stage that knows its own phase-matched dry signal (crossover splits) gives it here
                ref = getattr(proc, "dry_reference", None)
                dry = ref if ref is not None and len(ref) >= n else self._delayed(sid, x)
                delta = y[:n] - dry[:n]
            x = y
        return delta if delta_stage is not None and delta is not None else x

    def reset(self):
        for _, proc in self.stages:
            proc.reset()
        self._delay = None

    def ids(self):
        return [sid for sid, _ in self.stages]


def build(live_settings, sr, ctx=None, skip=()):
    """Processors for every enabled live stage, in order. A stage whose build returns None
    (nothing to do with these settings) is left out."""
    stages = []
    errors = {}
    built = {}
    for module in stage_registry.LIVE:
        values = stage_registry.values(live_settings, module)
        built[module.SPEC.id] = values
        if not values.get("enabled") or module.SPEC.id in skip:
            continue
        try:
            proc = module.build(values, sr, ctx or {})
        except (FileNotFoundError, KeyError, ValueError, RuntimeError) as e:
            errors[module.SPEC.id] = str(e)
            continue
        if proc is not None:
            stages.append((module.SPEC.id, proc))
    chain = Chain(stages, sr, built, ctx)
    chain.errors = errors
    return chain


def measure_latency(live_settings, sr, ctx=None, probe_s=1.0, block=2048):
    """Samples of delay through the whole chain, from a quiet impulse through a fresh build."""
    chain = build(live_settings, sr, ctx)
    if not chain.stages:
        return 0
    n = int(probe_s * sr)
    x = np.zeros((n, 2), dtype=np.float32)
    pos = n // 4
    x[pos] = 0.01
    out = np.concatenate([chain.process(x[i:i + block]) for i in range(0, n, block)])
    peak = int(np.argmax(np.abs(out).sum(axis=1)))
    return max(peak - pos, 0)
