"""Meters: peak bar, short-term and integrated LUFS, stereo correlation."""
import math

from PyQt6.QtCore import QRectF
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QWidget


class PeakBar(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedSize(160, 14)
        self.db = -90.0

    def set_db(self, db):
        self.db = db if math.isfinite(db) else -90.0
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#2a2d33"))
        frac = max(0.0, min(1.0, (self.db + 60) / 60))
        color = QColor("#d62828") if self.db > -1 else (QColor("#e0a020") if self.db > -6 else QColor("#3aa76d"))
        p.fillRect(QRectF(0, 0, self.width() * frac, self.height()), color)
        p.end()


class Meters(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(4, 0, 4, 0)
        self.peak = PeakBar()
        self.peak_label = QLabel("Peak -inf")
        self.short = QLabel("Short-term -inf LUFS")
        self.integ = QLabel("Integrated -inf LUFS")
        self.corr = QLabel("Correlation 0.00")
        for w in (self.peak, self.peak_label, self.short, self.integ, self.corr):
            lay.addWidget(w)
        lay.addStretch(1)

    def update_from(self, meter):
        if meter is None:
            return
        self.peak.set_db(meter.peak_db)
        fmt = lambda v: f"{v:.1f}" if math.isfinite(v) else "-inf"  # noqa: E731
        self.peak_label.setText(f"Peak {fmt(meter.peak_db)} dB")
        self.short.setText(f"Short-term {fmt(meter.short_term)} LUFS")
        self.integ.setText(f"Integrated {fmt(meter.integrated)} LUFS")
        self.corr.setText(f"Correlation {meter.correlation:.2f}")
