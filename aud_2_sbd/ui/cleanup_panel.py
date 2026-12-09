"""Clean up inspector: the chain in stage order on top, the selected stage's fine controls below."""
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QLabel, QPushButton, QScrollArea, QSplitter, QVBoxLayout, QWidget

from aud_2_sbd.ui.chain_list import ChainList, Legend
from aud_2_sbd.ui.stage_panel import StagePanel


class CleanupPanel(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(QLabel("<b>Clean up</b>"))
        split = QSplitter(Qt.Orientation.Vertical)
        top = QWidget()
        tl = QVBoxLayout(top)
        tl.setContentsMargins(0, 0, 0, 0)
        self.chain_list = ChainList()
        tl.addWidget(self.chain_list, 1)
        tl.addWidget(Legend())
        self.analyze = QPushButton("Analyze and suggest settings")
        tl.addWidget(self.analyze)
        split.addWidget(top)
        self.stage = StagePanel()
        scroll = QScrollArea()
        scroll.setWidget(self.stage)
        scroll.setWidgetResizable(True)
        split.addWidget(scroll)
        split.setSizes([300, 500])
        lay.addWidget(split, 1)
