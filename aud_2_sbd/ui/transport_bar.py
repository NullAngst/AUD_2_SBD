"""Transport: play, back to start, loop, position to the millisecond, zoom, and the controls of the
current mode: Solo 1 / Solo 2 / Both in Line up; A/B (level matched) and bypass in Clean up."""
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QButtonGroup, QCheckBox, QHBoxLayout, QLabel, QPushButton, QSlider, QWidget


def clock(seconds, ms=False):
    s = max(seconds, 0)
    h, rem = divmod(int(s), 3600)
    m, sec = divmod(rem, 60)
    frac = f"{s - int(s):.3f}"[1:] if ms else f".{int((s - int(s)) * 10)}"
    return f"{h}:{m:02d}:{sec:02d}{frac}" if h else f"{m}:{sec:02d}{frac}"


class TransportBar(QWidget):
    play_pause = pyqtSignal()
    stop = pyqtSignal()
    to_start = pyqtSignal()
    loop_toggled = pyqtSignal(bool)
    ab_toggled = pyqtSignal(bool)
    bypass_toggled = pyqtSignal(bool)
    level_match_toggled = pyqtSignal(bool)
    solo_changed = pyqtSignal(str)           # "1", "2" or "both"
    zoom_changed = pyqtSignal(float)         # 0 whole show .. 1 single samples
    zoom_fit = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(4, 2, 4, 2)
        start = QPushButton("|<")
        start.setToolTip("Back to the start (Home)")
        start.clicked.connect(self.to_start)
        self.play_btn = QPushButton("Play")
        self.play_btn.setToolTip("Space")
        self.play_btn.clicked.connect(self.play_pause)
        stop = QPushButton("Stop")
        stop.clicked.connect(self.stop)
        self.loop_btn = QPushButton("Loop")
        self.loop_btn.setCheckable(True)
        self.loop_btn.setToolTip("L. Drag on the ruler to set the loop region.")
        self.loop_btn.toggled.connect(self.loop_toggled)
        self.pos_label = QLabel("0:00.000")
        self.pos_label.setMinimumWidth(170)
        for w in (start, self.play_btn, stop, self.loop_btn, self.pos_label):
            lay.addWidget(w)

        self.solo = QWidget()
        sl = QHBoxLayout(self.solo)
        sl.setContentsMargins(0, 0, 0, 0)
        self.solo_group = QButtonGroup(self)
        for key, label in (("1", "Solo 1"), ("2", "Solo 2"), ("both", "Both")):
            b = QPushButton(label)
            b.setCheckable(True)
            b.setChecked(key == "both")
            b.clicked.connect(lambda _=False, k=key: self.solo_changed.emit(k))
            self.solo_group.addButton(b)
            sl.addWidget(b)
        lay.addWidget(self.solo)

        self.clean = QWidget()
        cl = QHBoxLayout(self.clean)
        cl.setContentsMargins(0, 0, 0, 0)
        self.ab_btn = QPushButton("A/B: processed")
        self.ab_btn.setCheckable(True)
        self.ab_btn.setToolTip("B. Switch between the original and the processed sound.")
        self.ab_btn.toggled.connect(self._ab)
        self.match = QCheckBox("Level match")
        self.match.setChecked(True)
        self.match.setToolTip("A louder version always sounds better, so an unmatched A/B lies.")
        self.match.toggled.connect(self.level_match_toggled)
        self.bypass = QCheckBox("Bypass live chain")
        self.bypass.toggled.connect(self.bypass_toggled)
        for w in (self.ab_btn, self.match, self.bypass):
            cl.addWidget(w)
        lay.addWidget(self.clean)
        lay.addStretch(1)

        lay.addWidget(QLabel("Zoom"))
        self.zoom = QSlider(Qt.Orientation.Horizontal)
        self.zoom.setRange(0, 1000)
        self.zoom.setFixedWidth(180)
        self.zoom.setToolTip("Whole show on the left, single samples on the right. Ctrl+wheel zooms at the pointer.")
        self.zoom.valueChanged.connect(lambda v: self.zoom_changed.emit(v / 1000))
        fit = QPushButton("Fit")
        fit.setToolTip("Z")
        fit.clicked.connect(self.zoom_fit)
        lay.addWidget(self.zoom)
        lay.addWidget(fit)
        self.set_mode("cleanup")

    def set_mode(self, mode):
        self.solo.setVisible(mode == "lineup")
        self.clean.setVisible(mode in ("cleanup", "tracks"))

    def _ab(self, original):
        self.ab_btn.setText("A/B: original" if original else "A/B: processed")
        self.ab_toggled.emit(original)

    def set_playing(self, playing):
        self.play_btn.setText("Pause" if playing else "Play")

    def set_position(self, pos_s, total_s):
        self.pos_label.setText(f"{clock(pos_s, ms=True)} / {clock(total_s)}")

    def set_zoom(self, fraction):
        self.zoom.blockSignals(True)
        self.zoom.setValue(int(round(fraction * 1000)))
        self.zoom.blockSignals(False)
