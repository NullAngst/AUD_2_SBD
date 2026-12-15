"""The listening strip on top of Clean up and Tracks: the waveform, play, where you are, Original
against Cleaned, and "Hear only what is removed". It stays put while the tabs below change, so you
can listen while you adjust."""
from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QButtonGroup, QCheckBox, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from aud_2_sbd.ui.meters import Meters
from aud_2_sbd.ui.time_text import clock
from aud_2_sbd.ui.timeline_view import TimelineView


class ListenBar(QWidget):
    play_pause = pyqtSignal()
    compare = pyqtSignal(bool)           # True: hear the original
    removed_toggled = pyqtSignal(bool)
    loop_toggled = pyqtSignal(bool)

    def __init__(self, parent=None, compare_controls=True):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.timeline = TimelineView()
        self.timeline.setMinimumHeight(110)
        lay.addWidget(self.timeline, 1)
        row = QHBoxLayout()
        self.play = QPushButton("Play")
        self.play.setMinimumSize(80, 40)
        self.play.setToolTip("Space")
        self.play.clicked.connect(self.play_pause)
        row.addWidget(self.play)
        self.time = QLabel("0:00.0 / 0:00.0")
        self.time.setMinimumWidth(150)
        row.addWidget(self.time)
        self.loop = QPushButton("Loop")
        self.loop.setCheckable(True)
        self.loop.setToolTip("Shift+drag on the waveform to set the loop. L toggles it.")
        self.loop.toggled.connect(self.loop_toggled)
        row.addWidget(self.loop)
        row.addStretch(1)
        self.original = QPushButton("Original")
        self.cleaned = QPushButton("Cleaned")
        self.group = QButtonGroup(self)
        for b in (self.original, self.cleaned):
            b.setCheckable(True)
            b.setMinimumHeight(36)
            self.group.addButton(b)
            row.addWidget(b)
        self.cleaned.setChecked(True)
        self.original.setToolTip("The original at the cleaned version's loudness, so louder never sounds better. B switches.")
        self.original.toggled.connect(lambda on: self.compare.emit(on))
        self.removed = QCheckBox("Hear only what is removed")
        self.removed.setToolTip("Plays the cleaned version minus the original, lined up sample for sample. "
                                "Music in here means something is set too hard.")
        self.removed.toggled.connect(self.removed_toggled)
        row.addWidget(self.removed)
        for w in (self.original, self.cleaned, self.removed):
            w.setVisible(compare_controls)
        self.meters = Meters()
        self.meters.setMinimumWidth(340)
        row.addWidget(self.meters)
        lay.addLayout(row)
        self.note = QLabel("")
        self.note.setWordWrap(True)
        self.note.setEnabled(False)
        lay.addWidget(self.note)

    def set_playing(self, playing):
        self.play.setText("Pause" if playing else "Play")

    def set_position(self, pos, total):
        self.time.setText(f"{clock(pos)} / {clock(total)}")
