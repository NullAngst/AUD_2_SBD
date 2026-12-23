"""The EQ tab's Release EQ: one gentle curve over the whole show, drawn before it is switched on."""
import numpy as np
from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QCheckBox, QComboBox, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from aud_2_sbd import constants
from aud_2_sbd.core import long_term_spectrum as lts, stage_release_eq
from aud_2_sbd.ui.eq_curve import FREQS, CurveView
from aud_2_sbd.ui.value_slider import ValueSlider


class ReleaseEqPanel(QWidget):
    changed = pyqtSignal(str, object, bool)      # key, value, final
    measure = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        self.on = QCheckBox("Use this curve")
        self.on.toggled.connect(lambda v: self.changed.emit("enabled", v, True))
        row.addWidget(self.on)
        self.target = QComboBox()
        self.target.addItems(constants.RELEASE_EQ_TARGETS)
        self.target.currentTextChanged.connect(lambda t: self.changed.emit("target", t, True))
        row.addWidget(QLabel("Toward"))
        row.addWidget(self.target)
        self.button = QPushButton("Measure the show")
        self.button.clicked.connect(self.measure)
        row.addWidget(self.button)
        row.addStretch(1)
        lay.addLayout(row)
        self.curve = CurveView()
        lay.addWidget(self.curve, 1)
        self.note = QLabel("")
        self.note.setWordWrap(True)
        self.note.setEnabled(False)
        lay.addWidget(self.note)
        sliders = QHBoxLayout()
        self.sliders = {}
        for key, label, hi, step, unit in (("strength_pct", "Strength", 100, 5, "%"), ("max_cut_db", "Deepest cut", 6, 0.5, "dB"),
                                           ("max_boost_db", "Highest boost", 6, 0.5, "dB")):
            s = ValueSlider(label, 0, hi, step, 0, unit=unit)
            s.changed.connect(lambda v, final, k=key: self.changed.emit(k, v, final))
            sliders.addWidget(s)
            self.sliders[key] = s
        lay.addLayout(sliders)

    def set_values(self, values, finished=False):
        for w in (self.on, self.target):
            w.blockSignals(True)
        self.on.setChecked(bool(values.get("enabled")))
        self.target.setCurrentText(values["target"])
        for w in (self.on, self.target):
            w.blockSignals(False)
        for k, s in self.sliders.items():
            s.set_value(values[k])
        db = stage_release_eq.curve(values)
        self.on.setEnabled(db is not None and not finished)
        if db is None:
            self.curve.set_curve(None, "Measure the show to see the curve.")
            self.note.setText("")
        else:
            self.curve.set_curve(np.interp(np.log2(FREQS), np.log2(lts.GRID_HZ), db))
            self.note.setText(stage_release_eq.describe(values))
        if finished:
            self.note.setText("Every recording here is already a finished release, so this stays off: the same EQ would go on twice.")
