"""Step 3, Clean up: the listening strip on top, and three tabs under it. Fix problems has the goal
sliders, EQ has the graphic and parametric EQs, Full chain has every stage and every knob."""
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QButtonGroup, QHBoxLayout, QLabel, QPushButton, QSplitter, QStackedWidget,
                             QVBoxLayout, QWidget)

from aud_2_sbd.ui.cleanup_panel import CleanupPanel
from aud_2_sbd.ui.eq_tab import EqTab
from aud_2_sbd.ui.goal_panel import GoalPanel
from aud_2_sbd.ui.listen_bar import ListenBar

TABS = ("Fix problems", "EQ", "Full chain")


class CleanupPage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        head = QHBoxLayout()
        title = QLabel("Clean up")
        title.setStyleSheet("font-size: 20px; font-weight: 700;")
        head.addWidget(title)
        self.tab_buttons = []
        group = QButtonGroup(self)
        for i, name in enumerate(TABS):
            b = QPushButton(name)
            b.setCheckable(True)
            b.setMinimumHeight(36)
            b.clicked.connect(lambda _=False, i=i: self.show_tab(i))
            group.addButton(b)
            head.addWidget(b)
            self.tab_buttons.append(b)
        head.addStretch(1)
        self.suggest = QPushButton("Suggest settings")
        self.suggest.setMinimumHeight(36)
        self.suggest.setToolTip("Analyzes the recording and sets the sliders. One Undo takes it all back.")
        head.addWidget(self.suggest)
        lay.addLayout(head)
        split = QSplitter(Qt.Orientation.Vertical)
        self.listen = ListenBar()
        split.addWidget(self.listen)
        self.stack = QStackedWidget()
        self.goals = GoalPanel()
        self.eq = EqTab()
        self.chain = CleanupPanel()
        for w in (self.goals, self.eq, self.chain):
            self.stack.addWidget(w)
        split.addWidget(self.stack)
        split.setSizes([260, 560])
        lay.addWidget(split, 1)
        self.show_tab(0)

    def show_tab(self, i):
        self.tab_buttons[i].setChecked(True)
        self.stack.setCurrentIndex(i)
