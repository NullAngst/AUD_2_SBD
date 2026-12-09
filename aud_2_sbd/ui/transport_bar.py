"""Transport: play, stop, loop, A/B (level matched), bypass, position."""
from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QCheckBox, QHBoxLayout, QLabel, QPushButton, QWidget


def clock(seconds):
    s = max(seconds, 0)
    h, rem = divmod(int(s), 3600)
    m, sec = divmod(rem, 60)
    tenths = int((s - int(s)) * 10)
    return f"{h}:{m:02d}:{sec:02d}.{tenths}" if h else f"{m}:{sec:02d}.{tenths}"


class TransportBar(QWidget):
    play_pause = pyqtSignal()
    stop = pyqtSignal()
    loop_toggled = pyqtSignal(bool)
    ab_toggled = pyqtSignal(bool)
    bypass_toggled = pyqtSignal(bool)
    level_match_toggled = pyqtSignal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(4, 2, 4, 2)
        self.play_btn = QPushButton("Play")
        self.play_btn.setToolTip("Space")
        self.play_btn.clicked.connect(self.play_pause)
        stop = QPushButton("Stop")
        stop.clicked.connect(self.stop)
        self.loop_btn = QPushButton("Loop")
        self.loop_btn.setCheckable(True)
        self.loop_btn.setToolTip("L. Drag on the waveform to set the loop region.")
        self.loop_btn.toggled.connect(self.loop_toggled)
        self.ab_btn = QPushButton("A/B: processed")
        self.ab_btn.setCheckable(True)
        self.ab_btn.setToolTip("B. Switch between the original and the processed sound.")
        self.ab_btn.toggled.connect(self._ab)
        self.match = QCheckBox("Level match A/B")
        self.match.setChecked(True)
        self.match.setToolTip("A louder version always sounds better, so an unmatched A/B lies.")
        self.match.toggled.connect(self.level_match_toggled)
        self.bypass = QCheckBox("Bypass live chain")
        self.bypass.toggled.connect(self.bypass_toggled)
        self.pos_label = QLabel("0:00.0 / 0:00.0")
        for w in (self.play_btn, stop, self.loop_btn, self.ab_btn, self.match, self.bypass):
            lay.addWidget(w)
        lay.addStretch(1)
        lay.addWidget(self.pos_label)

    def _ab(self, original):
        self.ab_btn.setText("A/B: original" if original else "A/B: processed")
        self.ab_toggled.emit(original)

    def set_playing(self, playing):
        self.play_btn.setText("Pause" if playing else "Play")

    def set_position(self, pos_s, total_s):
        self.pos_label.setText(f"{clock(pos_s)} / {clock(total_s)}")
