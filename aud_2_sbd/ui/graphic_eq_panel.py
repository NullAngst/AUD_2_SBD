"""Graphic EQ: a fader and a number box for each third of an octave, 16 Hz to 20 kHz, over the
curve the plugin really makes."""
from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

from aud_2_sbd.core import stage_graphic_eq as geq
from aud_2_sbd.ui.eq_curve import CurveView
from aud_2_sbd.ui.value_slider import ValueSlider


class GraphicEqPanel(QWidget):
    changed = pyqtSignal(str, float, bool)       # setting key, value, final

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.curve = CurveView()
        lay.addWidget(self.curve)
        hint = QLabel("Neighbouring bands blend, so one fader alone peaks a little under its number. The curve "
                      "is what you hear.")
        hint.setWordWrap(True)
        hint.setEnabled(False)
        lay.addWidget(hint)
        strip = QWidget()
        row = QHBoxLayout(strip)
        row.setSpacing(2)
        self.faders = {}
        for hz in geq.BANDS:
            key = f"g_{geq.key(hz)}"
            f = ValueSlider(geq.label(hz), -12.0, 12.0, 0.1, 0.0, vertical=True)
            f.setMinimumWidth(38)
            f.box.setMaximumWidth(42)
            f.changed.connect(lambda v, final, k=key: self.changed.emit(k, v, final))
            row.addWidget(f)
            self.faders[key] = f
        scroll = QScrollArea()
        scroll.setWidget(strip)
        scroll.setWidgetResizable(True)
        scroll.setMinimumHeight(250)
        lay.addWidget(scroll, 1)

    def set_values(self, values):
        for key, f in self.faders.items():
            f.set_value(float(values.get(key, 0.0)))
