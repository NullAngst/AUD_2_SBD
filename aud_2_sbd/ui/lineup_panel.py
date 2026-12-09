"""Line up inspector: line up one source against track 1 with sync pins, mark song ends, trim.

Emits requests; the main window does the work. Track 1 is the timeline (Source 1, or the matrix
so far); track 2 is the source picked here.
"""
from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import (QCheckBox, QComboBox, QGridLayout, QGroupBox, QHBoxLayout, QLabel, QPushButton,
                             QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from aud_2_sbd.core import sync_pins


class LineupPanel(QWidget):
    request = pyqtSignal(str, dict)

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        self.title = QLabel("<b>Line up</b>")
        lay.addWidget(self.title)
        row = QHBoxLayout()
        row.addWidget(QLabel("Track 2 is"))
        self.source = QComboBox()
        self.source.currentIndexChanged.connect(lambda: self.request.emit("pick", {"source_id": self.source.currentData()}))
        row.addWidget(self.source, 1)
        lay.addLayout(row)

        pins = QGroupBox("Sync pins")
        g = QGridLayout(pins)
        buttons = (("Sync pin track 1  (1)", "pin", 1), ("Sync pin track 2  (2)", "pin", 2),
                   ("Mark end track 1  (Shift+1)", "end", 1), ("Mark end track 2  (Shift+2)", "end", 2))
        for k, (label, action, lane) in enumerate(buttons):
            b = QPushButton(label)
            b.clicked.connect(lambda _=False, a=action, n=lane: self.request.emit(a, {"lane": n}))
            g.addWidget(b, k // 2, k % 2)
        self.match = QCheckBox("Fine-tune track 2's pin by matching the music")
        self.match.setChecked(True)
        self.match.setToolTip("When a pair is complete, track 2's side moves (at most 30 ms) to where the music\n"
                              "around it best matches track 1. Turn off to keep pins exactly where you click.")
        self.match.toggled.connect(lambda on: self.request.emit("match", {"on": on}))
        g.addWidget(self.match, 2, 0, 1, 2)
        nudge = QHBoxLayout()
        nudge.addWidget(QLabel("Nudge cursor"))
        for label, ms in (("-1 ms", -1.0), ("+1 ms", 1.0), ("-1 smp", "-s"), ("+1 smp", "+s")):
            b = QPushButton(label)
            b.clicked.connect(lambda _=False, v=ms: self.request.emit("nudge", {"amount": v}))
            nudge.addWidget(b)
        g.addLayout(nudge, 3, 0, 1, 2)
        lay.addWidget(pins)

        self.numbers = QLabel("")
        self.numbers.setWordWrap(True)
        lay.addWidget(self.numbers)
        self.problems = QLabel("")
        self.problems.setWordWrap(True)
        self.problems.setStyleSheet("color: #A32D2D;")
        lay.addWidget(self.problems)

        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Pin", "Track 1", "Track 2"])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.verticalHeader().setVisible(False)
        self.table.setMaximumHeight(170)
        lay.addWidget(self.table)
        pin_row = QHBoxLayout()
        for label, action in (("Go to pin", "goto_pin"), ("Move to cursors", "move_pin"), ("Delete pin", "delete_pin")):
            b = QPushButton(label)
            b.clicked.connect(lambda _=False, a=action: self._pin_action(a))
            pin_row.addWidget(b)
        lay.addLayout(pin_row)

        trim = QGroupBox("Trim track 2")
        t = QHBoxLayout(trim)
        for label, which in (("Start at cursor", "start"), ("End at cursor", "end"), ("Clear", "clear")):
            b = QPushButton(label)
            b.clicked.connect(lambda _=False, w=which: self.request.emit("trim", {"which": w}))
            t.addWidget(b)
        lay.addWidget(trim)

        helpers = QGroupBox("Helpers")
        h = QGridLayout(helpers)
        for k, (label, action, tip) in enumerate((
                ("Auto place", "auto_place", "A first guess from the audio, before any pins"),
                ("Auto drift", "auto_drift", "Follow drift between your pins, holding them where they are"),
                ("Lock this source", "lock", "Done: use it in the matrix"),
                ("Reopen", "reopen", "Unlock to change the lineup"))):
            b = QPushButton(label)
            b.setToolTip(tip)
            b.clicked.connect(lambda _=False, a=action: self.request.emit(a, {}))
            h.addWidget(b, k // 2, k % 2)
        lay.addWidget(helpers)
        self.state_label = QLabel("")
        self.state_label.setWordWrap(True)
        lay.addWidget(self.state_label)
        lay.addStretch(1)
        self._rows = []

    def set_sources(self, sources, current):
        self.source.blockSignals(True)
        self.source.clear()
        for s in sources[1:]:
            state = "locked" if s.get("confirmed") else ("pinned" if sync_pins.complete_pairs(s.get("lineup") or
                                                                                              sync_pins.new_state())
                                                         else "not lined up")
            self.source.addItem(f"Source {s['id']} ({s['type']}, {state})", s["id"])
        i = self.source.findData(current)
        if i >= 0:
            self.source.setCurrentIndex(i)
        self.source.blockSignals(False)

    def show_result(self, src, result, fmt):
        """Fill the numbers, problems and pin list for the source. fmt formats seconds."""
        state = src.get("lineup") or sync_pins.new_state()
        segs = result.get("segments") or []
        drift_segs = [s for s in segs if not s["cut"]]
        if result.get("pairs", 0) >= 2 and drift_segs:
            speeds = [s["speed"] for s in drift_segs]
            lo, hi = (min(speeds) - 1) * 100, (max(speeds) - 1) * 100
            speed = f"{lo:+.4f}%" if abs(hi - lo) < 0.00005 else f"{lo:+.4f}% to {hi:+.4f}%"
            self.numbers.setText(f"Speed of track 2: {speed}\nPins: {result['pairs']}")
        elif result.get("pairs") == 1:
            self.numbers.setText("Lined up at one point. Add a pin further along to get the speed.")
        else:
            self.numbers.setText("Click a hit on lane 1, press 1. Click the same hit on lane 2, press 2.")
        self.problems.setText("\n".join(result.get("problems") or []))
        self._rows = list(range(len(state["pairs"])))
        self.table.setRowCount(len(state["pairs"]))
        for r, pair in enumerate(state["pairs"]):
            cells = (str(r + 1), "--" if pair["t1"] is None else fmt(pair["t1"]),
                     "--" if pair["t2"] is None else fmt(pair["t2"]))
            for c, text in enumerate(cells):
                self.table.setItem(r, c, QTableWidgetItem(text))
        locked = src.get("confirmed")
        drift = src.get("drift") or {}
        extra = f" Drift followed: spread {drift.get('std_ms')} ms." if drift and src.get("runs_tracked") else ""
        self.state_label.setText(("Locked: used in the matrix." if locked else "Not locked yet.") + extra)

    def _pin_action(self, action):
        r = self.table.currentRow()
        if r < 0:
            return
        self.request.emit(action, {"index": r})
