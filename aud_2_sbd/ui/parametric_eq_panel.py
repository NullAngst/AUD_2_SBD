"""Parametric EQ: the graph (drag points, wheel for Q) and a row per band with its type and a
slider and number box each for frequency, gain and Q."""
from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import (QComboBox, QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout,
                             QWidget)

from aud_2_sbd.core import stage_param_eq
from aud_2_sbd.ui.spectrum_view import SpectrumView
from aud_2_sbd.ui.value_slider import ValueSlider

GAINLESS = ("Hi-pass", "Lo-pass", "Notch")


class BandRow(QFrame):
    changed = pyqtSignal(int, dict, bool)       # band index, fields, final

    def __init__(self, index, types, parent=None):
        super().__init__(parent)
        self.index = index
        self.setFrameShape(QFrame.Shape.StyledPanel)
        row = QHBoxLayout(self)
        self.num = QLabel(f"{index + 1}")
        self.num.setMinimumWidth(22)
        row.addWidget(self.num)
        self.type = QComboBox()
        self.type.addItems(types)
        self.type.setAccessibleName(f"Band {index + 1} type")
        self.type.currentTextChanged.connect(lambda t: self.changed.emit(self.index, {"type": t}, True))
        row.addWidget(self.type)
        self.hz = ValueSlider("Freq", 20, 20000, 1, 1000, unit="Hz", log=True)
        self.gain = ValueSlider("Gain", -18, 18, 0.1, 0, unit="dB")
        self.q = ValueSlider("Q", 0.1, 20, 0.01, 1.0)
        for w, k in ((self.hz, "hz"), (self.gain, "gain"), (self.q, "q")):
            w.changed.connect(lambda v, final, k=k: self.changed.emit(self.index, {k: v}, final))
            row.addWidget(w, 1)

    def show_band(self, b):
        self.type.blockSignals(True)
        self.type.setCurrentText(b["type"])
        self.type.blockSignals(False)
        self.hz.set_value(b["hz"])
        self.gain.set_value(b["gain"])
        self.q.set_value(b["q"])
        self.gain.setEnabled(b["type"] not in GAINLESS)


class ParametricEqPanel(QWidget):
    band_changed = pyqtSignal(int, dict, bool)
    add_band = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.graph = SpectrumView()
        self.graph.setMinimumHeight(220)
        lay.addWidget(self.graph, 1)
        hint = QLabel("Drag a point for frequency and gain, use the wheel over it for Q, double-click to add a "
                      "band, right-click to turn one off.")
        hint.setEnabled(False)
        hint.setWordWrap(True)
        lay.addWidget(hint)
        body = QWidget()
        self.rows_lay = QVBoxLayout(body)
        self.rows_lay.setContentsMargins(0, 0, 0, 0)
        types = list(stage_param_eq.SPEC.param("band0_type").choices)
        self.rows = []
        for i in range(stage_param_eq.BAND_COUNT):
            r = BandRow(i, types)
            r.changed.connect(self.band_changed)
            self.rows_lay.addWidget(r)
            self.rows.append(r)
        self.rows_lay.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidget(body)
        scroll.setWidgetResizable(True)
        scroll.setMinimumHeight(220)
        lay.addWidget(scroll, 1)
        self.add = QPushButton("Add a band")
        self.add.clicked.connect(self.add_band)
        lay.addWidget(self.add)

    def set_bands(self, bands, on):
        """bands: [{index, type, hz, gain, q}]; a row shows for each band that is not Off."""
        self.graph.set_bands(bands, on)
        for b, row in zip(bands, self.rows):
            row.setVisible(b["type"] != "Off")
            if b["type"] != "Off":
                row.show_band(b)
        self.add.setEnabled(any(b["type"] == "Off" for b in bands))
