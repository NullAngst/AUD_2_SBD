"""Frequency response of the parametric EQ bands, for drawing them on the spectrum.

What is drawn is measured from LSP's own equalizer: one band at a time goes into a private
instance of the plugin, an impulse goes through, and its spectrum is the band's curve. So the
drawing is what you hear. The standard biquad formulas (RBJ audio EQ cookbook) come within
0.2 dB for a mid-range bell but were up to 1.7 dB off for low bells, shelves and high- and
low-pass bands, since LSP builds its filters differently; they are only the fallback when LSP
is not installed.

About 3 ms per band; curves are cached, so dragging one band re-measures only that band.
"""
from collections import OrderedDict

import numpy as np
from scipy import signal

from aud_2_sbd import constants

IMPULSE = 1 << 15


class Measurer:
    """A private LSP equalizer instance for measuring band curves. Use from one thread only."""

    def __init__(self):
        self.plugin = None
        self.failed = False
        self.cache = OrderedDict()

    def band_db(self, typ, hz, gain_db, q, freqs, sr):
        if typ == "Off":
            return np.zeros(len(freqs))
        key = (typ, round(float(hz), 2), round(float(gain_db), 2), round(float(q), 3), sr, len(freqs),
               float(freqs[0]), float(freqs[-1]))
        if key in self.cache:
            self.cache.move_to_end(key)
            return self.cache[key]
        curve = self._measure(typ, hz, gain_db, q, freqs, sr)
        if curve is None:
            curve = band_db(typ, hz, gain_db, q, freqs, sr)
        self.cache[key] = curve
        while len(self.cache) > 400:
            self.cache.popitem(last=False)
        return curve

    def _measure(self, typ, hz, gain_db, q, freqs, sr):
        if self.failed:
            return None
        try:
            from aud_2_sbd.core import lsp_plugin_loader
            if self.plugin is None:
                self.plugin = lsp_plugin_loader.load(constants.LSP_PARAMETRIC_EQ)
            lsp_plugin_loader.set_params(self.plugin, {"filter_type_0": typ, "frequency_0_hz": float(hz),
                                                       "gain_0_db": float(gain_db), "quality_factor_0": float(q)})
            # a change reaches the filter on the next block, and the last impulse's tail must die
            self.plugin.process(np.zeros((2, IMPULSE), np.float32), sr, reset=False)
            x = np.zeros((2, IMPULSE), np.float32)
            x[:, 0] = 1.0
            y = self.plugin.process(x, sr, reset=False)[0]
        except Exception:  # noqa: BLE001 - no LSP: the formulas stand in
            self.failed = True
            return None
        f = np.fft.rfftfreq(IMPULSE, 1 / sr)
        return np.interp(freqs, f, 20 * np.log10(np.abs(np.fft.rfft(y)) + 1e-12))


def band_db(typ, hz, gain_db, q, freqs, sr):
    """Response in dB of one band at freqs (Hz). Off gives zeros."""
    freqs = np.asarray(freqs, dtype=np.float64)
    if typ == "Off":
        return np.zeros_like(freqs)
    b, a = coefficients(typ, hz, gain_db, q, sr)
    _, h = signal.freqz(b, a, worN=freqs, fs=sr)
    return 20 * np.log10(np.abs(h) + 1e-12)


def total_db(bands, freqs, sr):
    """Sum of every band's response: bands is [(type, hz, gain_db, q)]."""
    out = np.zeros(len(freqs))
    for typ, hz, gain, q in bands:
        out += band_db(typ, hz, gain, q, freqs, sr)
    return out


def coefficients(typ, hz, gain_db, q, sr):
    hz = min(max(float(hz), 1.0), sr * 0.49)
    q = max(float(q), 0.05)
    big_a = 10 ** (gain_db / 40)
    w0 = 2 * np.pi * hz / sr
    cos, alpha = np.cos(w0), np.sin(w0) / (2 * q)
    if typ == "Bell":
        b = [1 + alpha * big_a, -2 * cos, 1 - alpha * big_a]
        a = [1 + alpha / big_a, -2 * cos, 1 - alpha / big_a]
    elif typ == "Notch":
        b = [1, -2 * cos, 1]
        a = [1 + alpha, -2 * cos, 1 - alpha]
    elif typ == "Lo-shelf":
        s = 2 * np.sqrt(big_a) * alpha
        b = [big_a * ((big_a + 1) - (big_a - 1) * cos + s), 2 * big_a * ((big_a - 1) - (big_a + 1) * cos),
             big_a * ((big_a + 1) - (big_a - 1) * cos - s)]
        a = [(big_a + 1) + (big_a - 1) * cos + s, -2 * ((big_a - 1) + (big_a + 1) * cos),
             (big_a + 1) + (big_a - 1) * cos - s]
    elif typ == "Hi-shelf":
        s = 2 * np.sqrt(big_a) * alpha
        b = [big_a * ((big_a + 1) + (big_a - 1) * cos + s), -2 * big_a * ((big_a - 1) + (big_a + 1) * cos),
             big_a * ((big_a + 1) + (big_a - 1) * cos - s)]
        a = [(big_a + 1) - (big_a - 1) * cos + s, 2 * ((big_a - 1) - (big_a + 1) * cos),
             (big_a + 1) - (big_a - 1) * cos - s]
    elif typ == "Hi-pass":
        b = [(1 + cos) / 2, -(1 + cos), (1 + cos) / 2]
        a = [1 + alpha, -2 * cos, 1 - alpha]
    elif typ == "Lo-pass":
        b = [(1 - cos) / 2, 1 - cos, (1 - cos) / 2]
        a = [1 + alpha, -2 * cos, 1 - alpha]
    else:
        raise ValueError(f"unknown band type {typ!r}")
    return np.array(b) / a[0], np.array(a) / a[0]


class GraphicMeasurer:
    """The graphic EQ's real curve, from a private LSP Graphic Equalizer x32. LSP's bands overlap so
    neighbours sum flat, which means one fader alone peaks under its own setting: the curve drawn
    has to be the plugin's, not the fader positions. Use from one thread only."""

    def __init__(self):
        self.plugin = None
        self.failed = False
        self.last = None

    def curve(self, values, freqs, sr):
        """dB at freqs for graphic EQ settings (the stage's values); None if LSP is not there."""
        from aud_2_sbd.core import stage_graphic_eq
        key = (tuple(round(float(values[f"g_{stage_graphic_eq.key(h)}"]), 2) for h in stage_graphic_eq.BANDS),
               sr, len(freqs))
        if self.last and self.last[0] == key:
            return self.last[1]
        if all(v == 0 for v in key[0]):
            out = np.zeros(len(freqs))
        else:
            out = self._measure(values, freqs, sr)
        self.last = (key, out)
        return out

    def _measure(self, values, freqs, sr):
        if self.failed:
            return None
        try:
            from aud_2_sbd.core import lsp_plugin_loader, stage_graphic_eq
            if self.plugin is None:
                self.plugin = lsp_plugin_loader.load(constants.LSP_GRAPHIC_EQ)
            lsp_plugin_loader.set_params(self.plugin, stage_graphic_eq.lsp_values(values, self.plugin.parameters))
            self.plugin.process(np.zeros((2, IMPULSE), np.float32), sr, reset=False)
            x = np.zeros((2, IMPULSE), np.float32)
            x[:, 0] = 1.0
            y = self.plugin.process(x, sr, reset=False)[0]
        except Exception:  # noqa: BLE001 - no LSP: no curve, the faders still work
            self.failed = True
            return None
        f = np.fft.rfftfreq(IMPULSE, 1 / sr)
        return np.interp(freqs, f, 20 * np.log10(np.abs(np.fft.rfft(y)) + 1e-12))
