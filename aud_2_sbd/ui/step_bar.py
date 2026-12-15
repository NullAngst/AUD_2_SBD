"""The five steps across the top: Add audio, Line up, Clean up, Tracks, Export. Each shows a line
of where it stands; Line up dims when there is only one recording."""
from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QPushButton, QWidget

STEPS = ("Add audio", "Line up", "Clean up", "Tracks", "Export")


class StepBar(QWidget):
    step_clicked = pyqtSignal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.buttons = []
        for i, name in enumerate(STEPS):
            b = QPushButton()
            b.setCheckable(True)
            b.setMinimumHeight(52)
            b.clicked.connect(lambda _=False, i=i: self.step_clicked.emit(i))
            lay.addWidget(b, 1)
            self.buttons.append(b)
        self.set_state(0, [""] * len(STEPS), set())

    def set_state(self, current, notes, skipped):
        for i, b in enumerate(self.buttons):
            b.setChecked(i == current)
            mark = "✓ " if i < current and i not in skipped else ""
            b.setText(f"{i + 1}  {mark}{STEPS[i]}\n{notes[i]}")
            b.setStyleSheet("text-align: left; padding: 4px 12px;" + ("font-weight: 600;" if i == current else "")
                            + ("color: palette(placeholder-text);" if i in skipped else ""))
            b.setAccessibleName(f"Step {i + 1}: {STEPS[i]}. {notes[i]}")
