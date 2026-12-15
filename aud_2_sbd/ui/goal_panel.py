"""Fix problems: a slider and number box per problem, each named for what it fixes."""
from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QGridLayout, QLabel, QVBoxLayout, QWidget

from aud_2_sbd.core import goal_controls
from aud_2_sbd.ui.value_slider import ValueSlider


class GoalPanel(QWidget):
    changed = pyqtSignal(str, float, bool)       # goal key, value, final

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        intro = QLabel("Every slider starts at 0, which leaves the sound untouched. Each one is capped so it can't "
                       "hollow out the music. Click a number to type a value.")
        intro.setWordWrap(True)
        intro.setEnabled(False)
        lay.addWidget(intro)
        grid = QGridLayout()
        grid.setHorizontalSpacing(28)
        grid.setVerticalSpacing(16)
        self.sliders = {}
        for i, (key, label, lo, hi, left, right) in enumerate(goal_controls.GOALS):
            s = ValueSlider(label, lo, hi, 0.5, 0.0, left=left, right=right)
            s.changed.connect(lambda v, final, k=key: self.changed.emit(k, v, final))
            grid.addWidget(s, i // 2, i % 2)
            self.sliders[key] = s
        lay.addLayout(grid)
        lay.addStretch(1)

    def set_values(self, goals, custom=()):
        for key, s in self.sliders.items():
            s.set_value(float((goals or {}).get(key, 0.0)))
            s.set_custom(key in custom)
