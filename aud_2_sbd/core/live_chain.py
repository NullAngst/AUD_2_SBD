"""Build the live chain from the live stages' settings and run blocks through it.

Supports bypassing one stage or the whole chain, and delta listen: hearing only what one
stage changes (its output minus its input). If the delta has music in it, the stage is set too hard.
"""
import numpy as np

from aud_2_sbd.core import stage_registry


class Chain:
    def __init__(self, stages):
        self.stages = stages          # list of (stage_id, processor)
        self.errors = {}

    def update_stage(self, live_settings, stage_id, sr, ctx=None):
        """Apply new settings to one stage: in place when the stage supports it (no plugin reload),
        else rebuild just that stage. Keeps chain order."""
        module = stage_registry.by_id(stage_id)
        values = stage_registry.values(live_settings, module)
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
        if bypass:
            return x
        delta = None
        for sid, proc in self.stages:
            y = proc.process(x)
            if sid == delta_stage:
                n = min(len(x), len(y))
                delta = y[:n] - x[:n]
            x = y
        return delta if delta_stage is not None and delta is not None else x

    def reset(self):
        for _, proc in self.stages:
            proc.reset()

    def ids(self):
        return [sid for sid, _ in self.stages]


def build(live_settings, sr, ctx=None, skip=()):
    """Processors for every enabled live stage, in order. A stage whose build returns None
    (nothing to do with these settings) is left out."""
    stages = []
    errors = {}
    for module in stage_registry.LIVE:
        values = stage_registry.values(live_settings, module)
        if not values.get("enabled") or module.SPEC.id in skip:
            continue
        try:
            proc = module.build(values, sr, ctx or {})
        except (FileNotFoundError, KeyError, ValueError, RuntimeError) as e:
            errors[module.SPEC.id] = str(e)
            continue
        if proc is not None:
            stages.append((module.SPEC.id, proc))
    chain = Chain(stages)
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
