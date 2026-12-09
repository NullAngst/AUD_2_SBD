"""Live spectrum (original, processed, target) with the parametric EQ drawn over it.

The EQ has its own dB scale on the right, with a 0 dB line. Every active band draws its real
curve (measured from LSP, see core/eq_response.py) with a light fill, and the sum of all bands
draws bold. The selected band is brighter, shows how wide it is (where it is half its gain), and
its type, frequency, gain and Q are written at the top.

Mouse, over the EQ:
- drag a band's point: frequency left and right, gain up and down (high- and low-pass and notch
  bands only move in frequency)
- wheel over a point, or anywhere while a band is selected: Q (Shift for fine steps)
- click a point: select that band (the stage panel opens it)
- double-click empty space: add a bell band there
- right-click a point: turn that band off
"""
import math

import numpy as np
from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QPainter, QPainterPath, QPen, QPolygonF
from PyQt6.QtWidgets import QWidget

from aud_2_sbd.core import eq_response, target_curve
from aud_2_sbd.ui import themes

F_LO, F_HI = 20.0, 20000.0
DB_LO, DB_HI = -90.0, 0.0
EQ_MIN_RANGE = 12.0              # EQ scale: plus and minus this many dB, wider when a band needs it
EQ_MAX_RANGE = 24.0
AXIS_W = 36                      # room on the right for the EQ dB labels
GRAB = 9
GAINLESS = ("Hi-pass", "Lo-pass", "Notch")
BAND_COLORS = ("#378ADD", "#1D9E75", "#D85A30", "#7F77DD", "#BA7517", "#D4537E", "#639922", "#E24B4A")


class SpectrumView(QWidget):
    band_dragged = pyqtSignal(int, float, float)    # band index, hz, gain dB
    band_q = pyqtSignal(int, float)                 # band index, new Q
    band_selected = pyqtSignal(int)
    band_added = pyqtSignal(float, float)           # hz, gain dB
    band_off = pyqtSignal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(200)
        self.setMouseTracking(True)
        self.sr = 48000
        self.orig = None
        self.proc = None
        self.target_points = target_curve.DEFAULT_POINTS
        self.show_target = True
        self.eq_bands = []          # [{"index", "type", "hz", "gain", "q"}]
        self.eq_on = True
        self.selected = None        # band index
        self.markers = []           # resonance markers, Hz
        self.dark = False
        self.measurer = eq_response.Measurer()
        self.freqs = np.geomspace(F_LO, F_HI, 360)
        self._drag = None
        self._drag_range = None      # the scale is held still during a drag, so the point stays under the mouse
        self._win = np.hanning(4096).astype(np.float32)

    # data
    def feed(self, orig_block, proc_block, sr):
        self.sr = sr
        self.orig = self._smooth(self.orig, self._spectrum(orig_block))
        self.proc = self._smooth(self.proc, self._spectrum(proc_block))
        self.update()

    def set_bands(self, bands, on=True):
        self.eq_bands = bands
        self.eq_on = on
        self.update()

    def _spectrum(self, x):
        x = np.asarray(x, dtype=np.float32)
        if len(x) < 4096:
            x = np.pad(x, (0, 4096 - len(x)))
        mag = np.abs(np.fft.rfft(x[-4096:] * self._win)) / 1024
        return 20 * np.log10(mag + 1e-9)

    @staticmethod
    def _smooth(prev, new):
        return new if prev is None or len(prev) != len(new) else prev * 0.7 + new * 0.3

    # geometry
    def _w(self):
        return max(self.width() - AXIS_W, 10)

    def _x(self, f):
        return (np.log10(np.maximum(f, F_LO)) - np.log10(F_LO)) / (np.log10(F_HI) - np.log10(F_LO)) * self._w()

    def _f(self, x):
        return 10 ** (np.log10(F_LO) + x / self._w() * (np.log10(F_HI) - np.log10(F_LO)))

    def _y(self, db):
        return (DB_HI - db) / (DB_HI - DB_LO) * (self.height() - 16)

    def _range(self):
        """The EQ scale: 12 dB each way, in 6 dB steps up to 24 when a band's gain goes past it."""
        most = max((abs(b["gain"]) for b in self.eq_bands if b["type"] not in ("Off",) + GAINLESS), default=0.0)
        return float(min(max(EQ_MIN_RANGE, math.ceil((most + 1.5) / 6) * 6), EQ_MAX_RANGE))

    def _eq_y(self, gain):
        h = self.height() - 16
        return h / 2 - np.asarray(gain) / (self._drag_range or self._range()) * (h / 2 - 8)

    def _eq_gain(self, y):
        h = self.height() - 16
        r = self._drag_range or self._range()
        return float(np.clip((h / 2 - y) / (h / 2 - 8) * r, -EQ_MAX_RANGE, EQ_MAX_RANGE))

    def _curve(self, b):
        return self.measurer.band_db(b["type"], b["hz"], b["gain"], b["q"], self.freqs, self.sr)

    def _handle(self, b):
        """Where a band's point sits: at its gain for bells and shelves, on its curve otherwise."""
        x = float(self._x(b["hz"]))
        if b["type"] in GAINLESS:
            db = float(np.interp(b["hz"], self.freqs, self._curve(b)))
            return x, float(self._eq_y(max(db, -self._range())))
        return x, float(self._eq_y(b["gain"]))

    # drawing
    def paintEvent(self, _):
        c = themes.colors(self.dark)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), c["bg"])
        self._paint_grid(p, c)
        self._paint_spectrum(p, c)
        if self.eq_bands:
            self._paint_eq(p, c)
        p.end()

    def _paint_grid(self, p, c):
        h = self.height()
        for f in (50, 100, 200, 500, 1000, 2000, 5000, 10000):
            x = float(self._x(f))
            p.setPen(QPen(c["grid"], 1))
            p.drawLine(QPointF(x, 0), QPointF(x, h - 16))
            p.setPen(QPen(c["text"], 1))
            p.drawText(QPointF(x + 2, h - 3), f"{f // 1000}k" if f >= 1000 else str(f))
        if not self.eq_bands:
            return
        rng = int(self._range())
        for db in range(-rng, rng + 1, 3 if rng <= 12 else 6):
            y = float(self._eq_y(db))
            pen = QPen(c["grid"], 1.4 if db == 0 else 1, Qt.PenStyle.SolidLine if db == 0 else Qt.PenStyle.DotLine)
            p.setPen(pen)
            p.drawLine(QPointF(0, y), QPointF(self._w(), y))
            p.setPen(QPen(c["text"], 1))
            p.drawText(QRectF(self._w() + 2, y - 8, AXIS_W - 4, 16), Qt.AlignmentFlag.AlignVCenter,
                       f"{db:+d}" if db else "0 dB")

    def _paint_spectrum(self, p, c):
        freqs = np.fft.rfftfreq(4096, 1 / self.sr)
        for data, color in ((self.orig, c["orig"]), (self.proc, c["proc"])):
            if data is None:
                continue
            path = QPainterPath()
            step = max(len(freqs) // 600, 1)
            xs, ys = self._x(freqs[1::step]), self._y(data[1::step])
            path.moveTo(QPointF(float(xs[0]), float(ys[0])))
            for x, y in zip(xs[1:], ys[1:]):
                path.lineTo(QPointF(float(x), float(y)))
            faded = QColor(color)
            faded.setAlpha(150 if self.eq_bands else 255)
            p.setPen(QPen(faded, 1.2))
            p.drawPath(path)
        if self.show_target:
            ref = float(np.median(self.proc[(freqs > 500) & (freqs < 2000)])) if self.proc is not None else -40.0
            fs = np.logspace(np.log10(30), np.log10(16000), 80)
            ys = target_curve.curve_at(fs, self.target_points) + ref
            path = QPainterPath()
            path.moveTo(QPointF(float(self._x(fs[0])), float(self._y(ys[0]))))
            for f, y in zip(fs[1:], ys[1:]):
                path.lineTo(QPointF(float(self._x(f)), float(self._y(y))))
            p.setPen(QPen(c["target"], 1.2, Qt.PenStyle.DashLine))
            p.drawPath(path)
        p.setPen(QPen(c["marker"], 1, Qt.PenStyle.DotLine))
        for hz in self.markers:
            x = float(self._x(hz))
            p.drawLine(QPointF(x, 0), QPointF(x, self.height() - 16))

    def _paint_eq(self, p, c):
        xs = self._x(self.freqs)
        zero = float(self._eq_y(0))
        active = [b for b in self.eq_bands if b["type"] != "Off"]
        total = np.zeros(len(self.freqs))
        for b in active:
            curve = self._curve(b)
            total += curve
            color = QColor(BAND_COLORS[b["index"] % len(BAND_COLORS)])
            sel = b["index"] == self.selected
            ys = self._eq_y(np.clip(curve, -self._range() - 6, self._range() + 6))
            poly = QPolygonF([QPointF(float(xs[0]), zero)] + [QPointF(float(x), float(y)) for x, y in zip(xs, ys)]
                             + [QPointF(float(xs[-1]), zero)])
            fill = QColor(color)
            fill.setAlpha(70 if sel else 28)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(fill))
            p.drawPolygon(poly)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(color, 2.0 if sel else 1.0))
            # only where the band does something, so flat stretches do not pile up on the 0 dB line
            path = QPainterPath()
            drawing = False
            for x, y, d in zip(xs, ys, curve):
                if abs(d) < 0.1:
                    drawing = False
                    continue
                if drawing:
                    path.lineTo(QPointF(float(x), float(y)))
                else:
                    path.moveTo(QPointF(float(x), float(y)))
                    drawing = True
            p.drawPath(path)
            if sel:
                self._paint_width(p, b, curve, color)
        if active:
            ys = self._eq_y(np.clip(total, -self._range() - 6, self._range() + 6))
            path = QPainterPath()
            path.moveTo(QPointF(float(xs[0]), float(ys[0])))
            for x, y in zip(xs[1:], ys[1:]):
                path.lineTo(QPointF(float(x), float(y)))
            pen = QPen(c["text"], 2.4)
            if not self.eq_on:
                pen.setStyle(Qt.PenStyle.DashLine)
            p.setPen(pen)
            p.drawPath(path)
        for b in active:
            color = QColor(BAND_COLORS[b["index"] % len(BAND_COLORS)])
            hx, hy = self._handle(b)
            sel = b["index"] == self.selected
            p.setPen(QPen(c["text"] if sel else color, 2))
            p.setBrush(QBrush(color) if sel else QBrush(c["bg"]))
            p.drawEllipse(QPointF(hx, hy), 7 if sel else 6, 7 if sel else 6)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(c["text"], 1))
            p.drawText(QPointF(hx + 9, hy - 7), str(b["index"] + 1))
        self._paint_readout(p, c)

    def _paint_width(self, p, b, curve, color):
        """For the selected band: a bracket across the part where it reaches half its gain."""
        if b["type"] not in ("Bell", "Notch"):
            return
        peak = float(np.interp(b["hz"], self.freqs, curve))
        if abs(peak) < 0.3:
            return
        half = peak / 2
        inside = (curve >= half) if peak > 0 else (curve <= half)
        i = int(np.argmin(np.abs(self.freqs - b["hz"])))
        lo, hi = i, i
        while lo > 0 and inside[lo - 1]:
            lo -= 1
        while hi < len(inside) - 1 and inside[hi + 1]:
            hi += 1
        y = float(self._eq_y(max(min(half, self._range()), -self._range())))
        x0, x1 = float(self._x(self.freqs[lo])), float(self._x(self.freqs[hi]))
        pen = QPen(color, 1.5)
        p.setPen(pen)
        p.drawLine(QPointF(x0, y), QPointF(x1, y))
        p.drawLine(QPointF(x0, y - 5), QPointF(x0, y + 5))
        p.drawLine(QPointF(x1, y - 5), QPointF(x1, y + 5))
        octaves = math.log2(self.freqs[hi] / self.freqs[lo]) if hi > lo else 0.0
        p.drawText(QPointF(x1 + 5, y + 4), f"{octaves:.2f} oct")

    def _paint_readout(self, p, c):
        b = next((x for x in self.eq_bands if x["index"] == self.selected), None)
        if b is None or b["type"] == "Off":
            text = "EQ: drag a point; wheel over it for Q; double-click to add a band; right-click to turn one off"
        else:
            gain = "" if b["type"] in GAINLESS else f"  {b['gain']:+.1f} dB"
            text = (f"Band {b['index'] + 1}: {b['type']}  {_hz(b['hz'])}{gain}  Q {b['q']:.2f}"
                    "    (wheel: Q, Shift+wheel: fine)")
        if not self.eq_on:
            text += "    EQ is off: dashed curve is what it would do"
        p.setPen(QPen(c["text"], 1))
        p.drawText(QPointF(8, 16), text)

    # mouse
    def _band_at(self, pos):
        best, bd = None, GRAB + 1
        for b in self.eq_bands:
            if b["type"] == "Off":
                continue
            hx, hy = self._handle(b)
            d = math.hypot(hx - pos.x(), hy - pos.y())
            if d < bd:
                best, bd = b, d
        return best

    def mousePressEvent(self, e):
        b = self._band_at(e.position())
        if b is None:
            return
        if e.button() == Qt.MouseButton.RightButton:
            self.band_off.emit(b["index"])
            return
        self.selected = b["index"]
        self.band_selected.emit(b["index"])
        self._drag = b["index"]
        self._drag_range = self._range()
        self.update()

    def mouseMoveEvent(self, e):
        if self._drag is None:
            over = self._band_at(e.position())
            self.setCursor(Qt.CursorShape.SizeAllCursor if over else Qt.CursorShape.ArrowCursor)
            return
        b = next(x for x in self.eq_bands if x["index"] == self._drag)
        pos = e.position()
        b["hz"] = float(np.clip(self._f(pos.x()), 20, 20000))
        if b["type"] not in GAINLESS:
            b["gain"] = self._eq_gain(pos.y())
        self.band_dragged.emit(b["index"], b["hz"], b["gain"])
        self.update()

    def mouseReleaseEvent(self, e):
        self._drag = None
        self._drag_range = None
        self.update()

    def mouseDoubleClickEvent(self, e):
        if self._band_at(e.position()) is None and e.position().x() < self._w():
            self.band_added.emit(float(np.clip(self._f(e.position().x()), 20, 20000)), self._eq_gain(e.position().y()))

    def wheelEvent(self, e):
        b = self._band_at(e.position())
        if b is None and self.selected is not None:
            b = next((x for x in self.eq_bands if x["index"] == self.selected and x["type"] != "Off"), None)
        if b is None:
            e.ignore()
            return
        step = 1.02 if e.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1.12
        up = (e.angleDelta().y() or e.angleDelta().x()) > 0
        b["q"] = float(np.clip(b["q"] * (step if up else 1 / step), 0.1, 30.0))
        self.selected = b["index"]
        self.band_q.emit(b["index"], round(b["q"], 3))
        self.update()
        e.accept()


def _hz(hz):
    return f"{hz / 1000:.2f} kHz" if hz >= 1000 else f"{hz:.0f} Hz"
