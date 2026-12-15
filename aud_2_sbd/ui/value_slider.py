"""A slider with a number box beside it. Drag for feel, click the number and type for an exact value.

changed(value, final) fires while dragging with final False, and once with final True when the
drag ends or a typed value is entered, so a whole drag can be one undo step.
"""
import math

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QDoubleSpinBox, QGridLayout, QHBoxLayout, QLabel, QSlider, QVBoxLayout, QWidget


class ValueSlider(QWidget):
    changed = pyqtSignal(float, bool)

    def __init__(self, label, minimum, maximum, step=0.1, value=0.0, unit="", left="", right="",
                 vertical=False, decimals=None, log=False, parent=None):
        super().__init__(parent)
        self.minimum, self.maximum, self.step, self.log = float(minimum), float(maximum), float(step), log
        self._ticks = 1000 if log else max(1, int(round((self.maximum - self.minimum) / self.step)))
        self.slider = QSlider(Qt.Orientation.Vertical if vertical else Qt.Orientation.Horizontal)
        self.slider.setRange(0, self._ticks)
        self.slider.setMinimumHeight(150 if vertical else 28)
        self.box = QDoubleSpinBox()
        self.box.setRange(self.minimum, self.maximum)
        self.box.setSingleStep(self.step)
        self.box.setDecimals(decimals if decimals is not None else (0 if self.step >= 1 else 1 if self.step >= 0.1 else 2))
        self.box.setMinimumWidth(36)
        self.box.setKeyboardTracking(False)
        self.box.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.box.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.NoButtons)
        if unit:
            self.box.setSuffix(f" {unit}")
        self.box.setAccessibleName(f"{label} value")
        self.slider.setAccessibleName(label)
        self.title = QLabel(label)
        if vertical:
            lay = QVBoxLayout(self)
            lay.setContentsMargins(0, 0, 0, 0)
            lay.setSpacing(4)
            self.box.setMaximumWidth(58)
            lay.addWidget(self.box, 0, Qt.AlignmentFlag.AlignHCenter)
            lay.addWidget(self.slider, 1, Qt.AlignmentFlag.AlignHCenter)
            self.title.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            lay.addWidget(self.title)
        else:
            grid = QGridLayout(self)
            grid.setContentsMargins(0, 0, 0, 0)
            grid.setVerticalSpacing(2)
            head = QHBoxLayout()
            self.title.setStyleSheet("font-weight: 600;")
            head.addWidget(self.title)
            head.addStretch(1)
            self.custom = QLabel("")
            head.addWidget(self.custom)
            self.box.setFixedWidth(84)
            head.addWidget(self.box)
            grid.addLayout(head, 0, 0, 1, 2)
            grid.addWidget(self.slider, 1, 0, 1, 2)
            if left or right:
                lt, rt = QLabel(left), QLabel(right)
                for w in (lt, rt):
                    w.setStyleSheet("font-size: 11px;")
                    w.setEnabled(False)
                rt.setAlignment(Qt.AlignmentFlag.AlignRight)
                grid.addWidget(lt, 2, 0)
                grid.addWidget(rt, 2, 1)
        self._dragging = False
        self.slider.sliderPressed.connect(lambda: setattr(self, "_dragging", True))
        self.slider.sliderReleased.connect(self._released)
        self.slider.valueChanged.connect(self._slid)
        self.box.valueChanged.connect(self._typed)
        self.set_value(value)

    # value <-> slider position
    def _to_pos(self, v):
        if self.log:
            lo, hi = math.log(self.minimum), math.log(self.maximum)
            return int(round((math.log(max(v, self.minimum)) - lo) / (hi - lo) * self._ticks))
        return int(round((v - self.minimum) / self.step))

    def _from_pos(self, p):
        if self.log:
            lo, hi = math.log(self.minimum), math.log(self.maximum)
            return float(round(math.exp(lo + (hi - lo) * p / self._ticks)))
        return round(self.minimum + p * self.step, 6)

    def value(self):
        return float(self.box.value())

    def set_value(self, v):
        for w in (self.slider, self.box):
            w.blockSignals(True)
        self.box.setValue(float(v))
        self.slider.setValue(self._to_pos(float(v)))
        for w in (self.slider, self.box):
            w.blockSignals(False)

    def set_custom(self, on):
        if hasattr(self, "custom"):
            self.custom.setText("custom" if on else "")
            self.custom.setToolTip("Changed in Full chain. Moving the slider takes over again." if on else "")

    def _slid(self, p):
        v = self._from_pos(p)
        self.box.blockSignals(True)
        self.box.setValue(v)
        self.box.blockSignals(False)
        self.changed.emit(v, not self._dragging)

    def _released(self):
        self._dragging = False
        self.changed.emit(self.value(), True)

    def _typed(self, v):
        self.slider.blockSignals(True)
        self.slider.setValue(self._to_pos(v))
        self.slider.blockSignals(False)
        self.changed.emit(float(v), True)
