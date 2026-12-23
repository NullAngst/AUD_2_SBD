"""Clean up's EQ tab: the graphic EQ, the parametric EQ and the release EQ, one at a time."""
from PyQt6.QtWidgets import QButtonGroup, QHBoxLayout, QPushButton, QStackedWidget, QVBoxLayout, QWidget

from aud_2_sbd.ui.graphic_eq_panel import GraphicEqPanel
from aud_2_sbd.ui.parametric_eq_panel import ParametricEqPanel
from aud_2_sbd.ui.release_eq_panel import ReleaseEqPanel


class EqTab(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        top = QHBoxLayout()
        self.graphic_btn = QPushButton("Graphic, 32 bands")
        self.para_btn = QPushButton("Parametric")
        self.release_btn = QPushButton("Release EQ")
        self.release_btn.setToolTip("One gentle curve over the whole show, from its own spectrum")
        self.flat = QPushButton("Flat")
        self.flat.setToolTip("Every band of the EQ shown back to 0 dB (one Undo step)")
        group = QButtonGroup(self)
        for b in (self.graphic_btn, self.para_btn, self.release_btn):
            b.setCheckable(True)
            b.setMinimumHeight(34)
            group.addButton(b)
            top.addWidget(b)
        top.addStretch(1)
        top.addWidget(self.flat)
        lay.addLayout(top)
        self.stack = QStackedWidget()
        self.graphic = GraphicEqPanel()
        self.parametric = ParametricEqPanel()
        self.stack.addWidget(self.graphic)
        self.stack.addWidget(self.parametric)
        self.release = ReleaseEqPanel()
        self.stack.addWidget(self.release)
        lay.addWidget(self.stack, 1)
        self.graphic_btn.toggled.connect(lambda on: on and self.stack.setCurrentIndex(0))
        self.para_btn.toggled.connect(lambda on: on and self.stack.setCurrentIndex(1))
        self.release_btn.toggled.connect(lambda on: on and self.stack.setCurrentIndex(2))
        self.release_btn.toggled.connect(lambda on: self.flat.setEnabled(not on))
        self.graphic_btn.setChecked(True)

    def showing_graphic(self):
        return self.stack.currentIndex() == 0
