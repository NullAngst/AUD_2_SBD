"""Waveform overview of the whole show: click to seek, drag for a loop region, Shift+drag to select
(noise profile), with clip, dropout, split and join markers drawn on top."""
from PyQt6.QtCore import QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QPainter, QPen
from PyQt6.QtWidgets import QWidget

from aud_2_sbd.ui import themes


class WaveformView(QWidget):
    seek = pyqtSignal(float)              # seconds
    loop_changed = pyqtSignal(object)     # (start_s, end_s) or None
    selection_changed = pyqtSignal(object)
    marker_moved = pyqtSignal(int, float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(110)
        self.mins = self.maxs = None
        self.duration = 0.0
        self.position = 0.0
        self.loop = None
        self.selection = None
        self.markers = []        # [{"t", "number", "title"}]
        self.clips = []
        self.dropouts = []
        self.joins = []
        self.dark = False
        self._drag = None
        self._drag_marker = None
        self.setMouseTracking(True)

    def set_peaks(self, mins, maxs, duration):
        self.mins, self.maxs, self.duration = mins, maxs, duration
        self.update()

    def set_position(self, seconds):
        self.position = seconds
        self.update()

    def _x(self, t):
        return 0 if self.duration <= 0 else t / self.duration * self.width()

    def _t(self, x):
        return max(0.0, min(self.duration, x / max(self.width(), 1) * self.duration))

    def paintEvent(self, event):
        c = themes.colors(self.dark)
        p = QPainter(self)
        p.fillRect(self.rect(), c["bg"])
        h, w = self.height(), self.width()
        mid = h / 2
        if self.loop:
            p.fillRect(QRectF(self._x(self.loop[0]), 0, self._x(self.loop[1]) - self._x(self.loop[0]), h), c["loop"])
        if self.selection:
            p.fillRect(QRectF(self._x(self.selection[0]), 0, self._x(self.selection[1]) - self._x(self.selection[0]), h),
                       c["select"])
        if self.mins is not None and len(self.mins):
            p.setPen(QPen(c["wave"], 1))
            n = len(self.mins)
            for px in range(w):
                i = int(px / w * n)
                j = max(int((px + 1) / w * n), i + 1)
                lo, hi = float(self.mins[i:j].min()), float(self.maxs[i:j].max())
                p.drawLine(px, int(mid - hi * mid * 0.95), px, int(mid - lo * mid * 0.95))
        p.setPen(QPen(c["clip"], 1))
        for a, _ in self.clips[:3000]:
            x = self._x(a)
            p.drawLine(int(x), 0, int(x), 6)
        for a, b in self.dropouts:
            p.fillRect(QRectF(self._x(a), h - 6, max(self._x(b) - self._x(a), 2), 6), c["clip"])
        p.setPen(QPen(c["grid"], 1, Qt.PenStyle.DashLine))
        for t in self.joins:
            p.drawLine(int(self._x(t)), 0, int(self._x(t)), h)
        p.setPen(QPen(c["marker"], 1))
        for m in self.markers:
            x = int(self._x(m["t"]))
            p.drawLine(x, 0, x, h)
            p.drawText(x + 3, 12, f"{m.get('number') or ''} {m.get('title', '')}"[:30])
        p.setPen(QPen(c["playhead"], 2))
        x = int(self._x(self.position))
        p.drawLine(x, 0, x, h)
        p.end()

    def _marker_at(self, x):
        for i, m in enumerate(self.markers):
            if abs(self._x(m["t"]) - x) < 5:
                return i
        return None

    def mousePressEvent(self, e):
        x = e.position().x()
        mk = self._marker_at(x)
        if mk is not None and e.button() == Qt.MouseButton.LeftButton:
            self._drag_marker = mk
            return
        self._drag = (x, bool(e.modifiers() & Qt.KeyboardModifier.ShiftModifier))

    def mouseMoveEvent(self, e):
        x = e.position().x()
        if self._drag_marker is not None:
            self.markers[self._drag_marker]["t"] = self._t(x)
            self.update()
            return
        if self._drag and abs(x - self._drag[0]) > 3:
            a, b = sorted((self._t(self._drag[0]), self._t(x)))
            if self._drag[1]:
                self.selection = (a, b)
            else:
                self.loop = (a, b)
            self.update()

    def mouseReleaseEvent(self, e):
        x = e.position().x()
        if self._drag_marker is not None:
            self.marker_moved.emit(self._drag_marker, self._t(x))
            self._drag_marker = None
            return
        if self._drag is None:
            return
        if abs(x - self._drag[0]) <= 3:
            self.seek.emit(self._t(x))
        elif self._drag[1]:
            self.selection_changed.emit(self.selection)
        else:
            self.loop_changed.emit(self.loop)
        self._drag = None

    def clear_loop(self):
        self.loop = None
        self.loop_changed.emit(None)
        self.update()
