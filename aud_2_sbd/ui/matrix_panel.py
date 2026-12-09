"""Matrix stage controls: line up one source at a time (place, track drift, confirm), sync pins,
master gaps, blend modes, per-source layer settings, and the steady clock."""
import math

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QGridLayout, QGroupBox, QHBoxLayout, QLabel,
                             QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from aud_2_sbd import constants
from aud_2_sbd.core import source_slots
from aud_2_sbd.ui.drift_graph import DriftGraph


class MatrixPanel(QWidget):
    request = pyqtSignal(str, dict)     # action name, arguments

    def __init__(self, project, dark=False, parent=None):
        super().__init__(parent)
        self.project = project
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("<b>Matrix</b>"))
        nxt = source_slots.next_to_align(project)
        self.status = QLabel(f"Next to line up: Source {nxt['id']}" if nxt else "Every source is confirmed. Build the matrix.")
        lay.addWidget(self.status)

        pick = QHBoxLayout()
        self.source = QComboBox()
        for s in project["sources"][1:]:
            state = "confirmed" if s.get("confirmed") else ("re-check" if s.get("needs_recheck") else "not lined up")
            self.source.addItem(f"Source {s['id']} ({s['type']}, {state})", s["id"])
        if nxt:
            self.source.setCurrentIndex(self.source.findData(nxt["id"]))
        self.source.currentIndexChanged.connect(self._show_source)
        pick.addWidget(self.source, 1)
        lay.addLayout(pick)

        grid = QGridLayout()
        for k, (label, action) in enumerate((("1. Place files", "place"), ("2. Track drift", "track"),
                                             ("3. Confirm", "confirm"), ("Reopen", "reopen"))):
            b = QPushButton(label)
            b.clicked.connect(lambda _=False, a=action: self.request.emit(a, {"source_id": self.source.currentData()}))
            grid.addWidget(b, k // 2, k % 2)
        lay.addLayout(grid)

        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["File", "Start (s)", "Speed vs master", "Match", "Fit error", "Gap to next"])
        self.table.horizontalHeader().setStretchLastSection(True)
        lay.addWidget(self.table)
        self.drift_label = QLabel("")
        lay.addWidget(self.drift_label)
        self.graph = DriftGraph()
        self.graph.dark = dark
        lay.addWidget(self.graph)

        pins = QGroupBox("Sync pin")
        pf = QGridLayout(pins)
        self.pin_master = QDoubleSpinBox()
        self.pin_master.setRange(0, 1e6)
        self.pin_master.setDecimals(3)
        self.pin_master.setSuffix(" s on timeline")
        self.pin_source = QDoubleSpinBox()
        self.pin_source.setRange(0, 1e6)
        self.pin_source.setDecimals(3)
        self.pin_source.setSuffix(" s in source")
        add_pin = QPushButton("Add pin")
        add_pin.clicked.connect(lambda: self.request.emit("pin", {"source_id": self.source.currentData(),
                                                                   "timeline_s": self.pin_master.value(),
                                                                   "source_t": self.pin_source.value()}))
        clear_pins = QPushButton("Clear pins")
        clear_pins.clicked.connect(lambda: self.request.emit("clear_pins", {"source_id": self.source.currentData()}))
        for k, w in enumerate((self.pin_master, self.pin_source, add_pin, clear_pins)):
            pf.addWidget(w, k // 2, k % 2)
        lay.addWidget(pins)

        gaps = QPushButton("Measure gaps between Source 1 files")
        gaps.setToolTip("For a master in parts (video parts, tape flips): a later source that plays through a gap sets it.")
        gaps.clicked.connect(lambda: self.request.emit("gaps", {}))
        lay.addWidget(gaps)
        mg = project["matrix_settings"].get("master_gaps") or []
        if mg:
            lay.addWidget(QLabel("Gaps after each Source 1 file: " + ", ".join(f"{g:.2f} s" for g in mg)))

        blend = QGroupBox("Blend")
        bf = QFormLayout(blend)
        ms = project["matrix_settings"]
        self.modes = {}
        for key, label in (("layer", "Layer"), ("gap_fill", "Gap fill"), ("crossover", "Crossover")):
            cb = QCheckBox(label)
            cb.setChecked(key in ms.get("blend_modes", []))
            cb.toggled.connect(self._modes_changed)
            self.modes[key] = cb
            bf.addRow(cb)
        self.layer_on = QCheckBox("Layer this source under the lead")
        self.layer_level = self._spin(*constants.LAYER_LEVEL_RANGE_DB, 0.5, " dB")
        self.layer_hp = self._spin(0, 400, 5, " Hz")
        self.layer_delay = self._spin(*constants.LAYER_DELAY_RANGE_MS, 0.5, " ms")
        bf.addRow(self.layer_on)
        bf.addRow("Layer level", self.layer_level)
        bf.addRow("Layer high-pass", self.layer_hp)
        bf.addRow("Layer delay", self.layer_delay)
        for w in (self.layer_level, self.layer_hp, self.layer_delay):
            w.valueChanged.connect(self._layer_changed)
        self.layer_on.toggled.connect(self._layer_changed)
        self.xo_point = self._spin(60, 4000, 10, " Hz")
        self.xo_point.setValue((ms.get("crossover", {}).get("points_hz") or [250.0])[0])
        self.xo_low = QComboBox()
        self.xo_high = QComboBox()
        for s in project["sources"]:
            self.xo_low.addItem(f"Source {s['id']}", s["id"])
            self.xo_high.addItem(f"Source {s['id']}", s["id"])
        bs = ms.get("crossover", {}).get("band_sources") or [2, 1]
        self.xo_low.setCurrentIndex(max(self.xo_low.findData(bs[0]), 0))
        self.xo_high.setCurrentIndex(max(self.xo_high.findData(bs[-1]), 0))
        for w in (self.xo_point,):
            w.valueChanged.connect(self._xo_changed)
        self.xo_low.currentIndexChanged.connect(self._xo_changed)
        self.xo_high.currentIndexChanged.connect(self._xo_changed)
        bf.addRow("Crossover at", self.xo_point)
        bf.addRow("Below from", self.xo_low)
        bf.addRow("Above from", self.xo_high)
        gap_btn = QPushButton("Mark waveform selection as missing from Source 1")
        gap_btn.clicked.connect(lambda: self.request.emit("gap_range", {}))
        bf.addRow(gap_btn)
        lay.addWidget(blend)

        clock = QGroupBox("Steady clock")
        cf = QFormLayout(clock)
        self.steady = QComboBox()
        self.steady.addItem("Automatic (steadiest source)", None)
        for s in project["sources"]:
            self.steady.addItem(f"Source {s['id']} ({s['type']})", s["id"])
        if ms.get("steady_override"):
            self.steady.setCurrentIndex(max(self.steady.findData(ms.get("steady_source")), 0))
        self.steady.currentIndexChanged.connect(
            lambda: self.request.emit("steady", {"source_id": self.steady.currentData()}))
        cf.addRow("Timeline runs on", self.steady)
        if ms.get("steady_source"):
            cf.addRow(QLabel(f"Last build used Source {ms['steady_source']}."))
        lay.addWidget(clock)
        build = QPushButton("Build matrix")
        build.clicked.connect(lambda: self.request.emit("build", {}))
        lay.addWidget(build)
        lay.addStretch(1)
        self._show_source()

    @staticmethod
    def _spin(lo, hi, step, suffix):
        s = QDoubleSpinBox()
        s.setRange(lo, hi)
        s.setSingleStep(step)
        s.setSuffix(suffix)
        return s

    def _src(self):
        sid = self.source.currentData()
        for s in self.project["sources"]:
            if s["id"] == sid:
                return s
        return None

    def _show_source(self):
        s = self._src()
        if s is None:
            return
        pl = s.get("placements") or []
        self.table.setRowCount(len(pl))
        for r, p in enumerate(pl):
            f = s["files"][p["index"]]["original"] if p["index"] < len(s["files"]) else str(p["index"])
            speed = (p["speed"] - 1) * 100
            cells = [f, f"{p['start']:.3f}", f"{abs(speed):.3f}% {'slow' if speed < 0 else 'fast'}",
                     f"{p['score']:.2f} (next {p['next_best']:.2f})" + ("" if p.get("confident") else " CHECK"),
                     "-" if not math.isfinite(p.get("residual_ms", float("nan"))) else f"{p['residual_ms']:.1f} ms",
                     f"{p.get('gap_to_next_ms', 0):.1f} ms" if "gap_to_next_ms" in p else ""]
            for c, text in enumerate(cells):
                self.table.setItem(r, c, QTableWidgetItem(text))
        d = s.get("drift") or {}
        if d:
            self.drift_label.setText(f"Drift after tracking: spread {d.get('std_ms')} ms, range {d.get('range_ms')} ms, "
                                     f"{d.get('confident_pct')}% of windows locked")
        else:
            self.drift_label.setText("")
        self.graph.set_drift(d)
        lay = s.get("layer", {})
        for w in (self.layer_on, self.layer_level, self.layer_hp, self.layer_delay):
            w.blockSignals(True)
        self.layer_on.setChecked(bool(lay.get("enabled")))
        self.layer_level.setValue(lay.get("level_db", constants.LAYER_LEVEL_DB))
        self.layer_hp.setValue(lay.get("highpass_hz", constants.LAYER_HIGHPASS_HZ))
        self.layer_delay.setValue(lay.get("delay_ms", constants.LAYER_DELAY_MS))
        for w in (self.layer_on, self.layer_level, self.layer_hp, self.layer_delay):
            w.blockSignals(False)

    def _modes_changed(self):
        self.request.emit("modes", {"modes": [k for k, cb in self.modes.items() if cb.isChecked()]})

    def _layer_changed(self):
        self.request.emit("layer", {"source_id": self.source.currentData(),
                                    "layer": {"enabled": self.layer_on.isChecked(), "level_db": self.layer_level.value(),
                                              "highpass_hz": self.layer_hp.value(), "delay_ms": self.layer_delay.value()}})

    def _xo_changed(self):
        self.request.emit("crossover", {"points_hz": [self.xo_point.value()],
                                        "band_sources": [self.xo_low.currentData(), self.xo_high.currentData()]})
