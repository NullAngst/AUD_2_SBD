"""A frequency response drawn on a log axis, 20 Hz to 20 kHz, with a dB scale: the graphic EQ's curve."""
import numpy as np
from PyQt6.QtCore import QPointF
from PyQt6.QtGui import QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QWidget

from aud_2_sbd.ui import themes

FREQS = np.geomspace(20, 20000, 360)
TICKS = (31.5, 63, 125, 250, 500, 1000, 2000, 4000, 8000, 16000)


class CurveView(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(170)
        self.db = np.zeros(len(FREQS))
        self.range_db = 12.0
        self.dark = False
        self.note = ""

    def set_curve(self, db, note=""):
        self.db = np.zeros(len(FREQS)) if db is None else np.asarray(db)
        self.note = note
        peak = float(np.max(np.abs(self.db))) if len(self.db) else 0.0
        self.range_db = 6.0 if peak <= 5 else 12.0 if peak <= 11 else 18.0
        self.update()

    def paintEvent(self, _):
        c = themes.colors(self.dark)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        p.fillRect(self.rect(), c["bg"])
        lo, hi = np.log10(20), np.log10(20000)

        def X(f):
            return 40 + (np.log10(f) - lo) / (hi - lo) * (w - 50)

        def Y(db):
            return h / 2 - db / self.range_db * (h / 2 - 14)

        p.setPen(QPen(c["grid"], 1))
        step = 3 if self.range_db <= 6 else 6
        for db in np.arange(-self.range_db, self.range_db + 0.1, step):
            p.drawLine(40, int(Y(db)), w - 10, int(Y(db)))
        for f in TICKS:
            p.drawLine(int(X(f)), 8, int(X(f)), h - 18)
        p.setPen(QPen(c["text"]))
        for db in np.arange(-self.range_db, self.range_db + 0.1, step):
            p.drawText(4, int(Y(db)) + 4, f"{db:+.0f}")
        for f in TICKS:
            p.drawText(int(X(f)) - 12, h - 4, f"{f / 1000:g}k" if f >= 1000 else f"{f:g}")
        path = QPainterPath()
        for i, (f, d) in enumerate(zip(FREQS, self.db)):
            pt = QPointF(X(f), Y(max(-self.range_db, min(self.range_db, d))))
            path.moveTo(pt) if i == 0 else path.lineTo(pt)
        p.setPen(QPen(c["wave"], 3))
        p.drawPath(path)
        if self.note:
            p.setPen(QPen(c["text"]))
            p.drawText(48, 18, self.note)
        p.end()
