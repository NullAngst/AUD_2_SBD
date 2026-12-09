"""Live spectrum: original, processed and target overlaid on a log-frequency axis. Parametric EQ
bands draw as handles that can be dragged (frequency left-right, gain up-down)."""
import numpy as np
from PyQt6.QtCore import QPointF, Qt, pyqtSignal
from PyQt6.QtGui import QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QWidget

from aud_2_sbd.core import target_curve
from aud_2_sbd.ui import themes

F_LO, F_HI = 20.0, 20000.0
DB_LO, DB_HI = -90.0, 0.0


class SpectrumView(QWidget):
    band_dragged = pyqtSignal(int, float, float)    # band index, hz, gain dB

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(180)
        self.sr = 48000
        self.orig = None
        self.proc = None
        self.target_points = target_curve.DEFAULT_POINTS
        self.show_target = True
        self.eq_bands = []          # [(index, hz, gain_db, type)]
        self.markers = []           # resonance markers, Hz
        self.dark = False
        self._drag = None
        self._win = np.hanning(4096).astype(np.float32)

    def feed(self, orig_block, proc_block, sr):
        self.sr = sr
        self.orig = self._smooth(self.orig, self._spectrum(orig_block))
        self.proc = self._smooth(self.proc, self._spectrum(proc_block))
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

    def _x(self, f):
        return (np.log10(max(f, F_LO)) - np.log10(F_LO)) / (np.log10(F_HI) - np.log10(F_LO)) * self.width()

    def _f(self, x):
        return 10 ** (np.log10(F_LO) + x / max(self.width(), 1) * (np.log10(F_HI) - np.log10(F_LO)))

    def _y(self, db):
        return (DB_HI - db) / (DB_HI - DB_LO) * self.height()

    def _eq_y(self, gain):
        return self.height() / 2 - gain / 24 * (self.height() / 2)

    def paintEvent(self, e):
        c = themes.colors(self.dark)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), c["bg"])
        p.setPen(QPen(c["grid"], 1))
        for f in (50, 100, 200, 500, 1000, 2000, 5000, 10000):
            x = self._x(f)
            p.drawLine(int(x), 0, int(x), self.height())
            p.setPen(QPen(c["text"], 1))
            p.drawText(int(x) + 2, self.height() - 4, f"{f // 1000}k" if f >= 1000 else str(f))
            p.setPen(QPen(c["grid"], 1))
        freqs = np.fft.rfftfreq(4096, 1 / self.sr)
        for data, color in ((self.orig, c["orig"]), (self.proc, c["proc"])):
            if data is None:
                continue
            path = QPainterPath()
            first = True
            step = max(len(freqs) // 600, 1)
            for i in range(1, len(freqs), step):
                pt = QPointF(self._x(freqs[i]), self._y(float(data[i])))
                if first:
                    path.moveTo(pt)
                    first = False
                else:
                    path.lineTo(pt)
            p.setPen(QPen(color, 1.4))
            p.drawPath(path)
        if self.show_target:
            ref = float(np.median(self.proc[(freqs > 500) & (freqs < 2000)])) if self.proc is not None else -40.0
            path = QPainterPath()
            fs = np.logspace(np.log10(30), np.log10(16000), 80)
            ys = target_curve.curve_at(fs, self.target_points) + ref
            path.moveTo(QPointF(self._x(fs[0]), self._y(ys[0])))
            for f, y in zip(fs[1:], ys[1:]):
                path.lineTo(QPointF(self._x(f), self._y(y)))
            p.setPen(QPen(c["target"], 1.4, Qt.PenStyle.DashLine))
            p.drawPath(path)
        p.setPen(QPen(c["marker"], 1, Qt.PenStyle.DotLine))
        for hz in self.markers:
            p.drawLine(int(self._x(hz)), 0, int(self._x(hz)), self.height())
        for idx, hz, gain, typ in self.eq_bands:
            if typ == "Off":
                continue
            x, y = self._x(hz), self._eq_y(gain)
            p.setPen(QPen(c["marker"], 2))
            p.drawEllipse(QPointF(x, y), 6, 6)
            p.drawText(int(x) + 8, int(y) - 6, str(idx + 1))
        p.end()

    def mousePressEvent(self, e):
        pos = e.position()
        for k, (idx, hz, gain, typ) in enumerate(self.eq_bands):
            if typ != "Off" and abs(self._x(hz) - pos.x()) < 8 and abs(self._eq_y(gain) - pos.y()) < 8:
                self._drag = k
                return

    def mouseMoveEvent(self, e):
        if self._drag is None:
            return
        pos = e.position()
        idx, _, _, typ = self.eq_bands[self._drag]
        hz = float(np.clip(self._f(pos.x()), 20, 20000))
        gain = float(np.clip((self.height() / 2 - pos.y()) / (self.height() / 2) * 24, -24, 24))
        self.eq_bands[self._drag] = (idx, hz, gain, typ)
        self.band_dragged.emit(idx, hz, gain)
        self.update()

    def mouseReleaseEvent(self, e):
        self._drag = None
