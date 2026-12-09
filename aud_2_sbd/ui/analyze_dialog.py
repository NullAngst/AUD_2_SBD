"""Analyze report: the measurements, and suggestions with an Apply button each. Nothing applies by itself."""
import math

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import (QDialog, QDialogButtonBox, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QPushButton,
                             QScrollArea, QVBoxLayout, QWidget)


def _f(v, unit="", digits=1):
    return f"{v:.{digits}f}{unit}" if isinstance(v, (int, float)) and math.isfinite(v) else "-"


class AnalyzeDialog(QDialog):
    apply_suggestion = pyqtSignal(dict)

    def __init__(self, report, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Analysis")
        lay = QVBoxLayout(self)
        box = QGroupBox("Measurements")
        form = QFormLayout(box)
        form.addRow("Integrated loudness", QLabel(_f(report.get("integrated_lufs"), " LUFS")))
        form.addRow("True peak", QLabel(_f(report.get("true_peak_db"), " dBTP")))
        form.addRow("Clipped samples", QLabel(str(report.get("clipped_samples", 0))))
        form.addRow("DC offset", QLabel(", ".join(f"{d:.4f}" for d in report.get("dc", []))))
        form.addRow("Noise floor", QLabel(_f(report.get("noise_floor_db"), " dBFS")))
        form.addRow("Stereo correlation", QLabel(_f(report.get("correlation"), "", 2)))
        form.addRow("Channel balance (+ right louder)", QLabel(_f(report.get("balance_db"), " dB")))
        form.addRow("Dropouts", QLabel(f"{len(report.get('dropouts_short', []))} short (fillable), "
                                       f"{len(report.get('dropouts_long', []))} long (flagged)"))
        lay.addWidget(box)
        sbox = QGroupBox("Suggestions")
        slay = QVBoxLayout(sbox)
        if not report.get("suggestions"):
            slay.addWidget(QLabel("Nothing stands out against the target curve."))
        for s in report.get("suggestions", []):
            row = QWidget()
            r = QHBoxLayout(row)
            text = QLabel(f"<b>{s['title']}</b><br>{s['reason']}")
            text.setWordWrap(True)
            r.addWidget(text, 1)
            b = QPushButton("Apply")
            b.clicked.connect(lambda _=False, sug=s, btn=None: self._apply(sug))
            r.addWidget(b)
            slay.addWidget(row)
        scroll = QScrollArea()
        scroll.setWidget(sbox)
        scroll.setWidgetResizable(True)
        lay.addWidget(scroll, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        buttons.accepted.connect(self.accept)
        lay.addWidget(buttons)
        self.resize(560, 600)

    def _apply(self, suggestion):
        self.apply_suggestion.emit(suggestion)
