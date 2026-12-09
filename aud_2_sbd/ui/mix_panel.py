"""Mix: how the lined-up sources combine. Master gaps, blend modes, each source's layer settings,
crossover, the steady clock, and Build matrix. Lining sources up is the Line up panel's job."""
from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QGroupBox, QHBoxLayout, QLabel,
                             QPushButton, QVBoxLayout, QWidget)

from aud_2_sbd import constants


class MixPanel(QWidget):
    request = pyqtSignal(str, dict)     # action name, arguments

    def __init__(self, project, dark=False, parent=None):
        super().__init__(parent)
        self.project = project
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("<b>Mix</b>"))
        locked = [x for x in project["sources"][1:] if x.get("confirmed")]
        lay.addWidget(QLabel(f"{len(locked)} of {len(project['sources']) - 1} sources locked."))
        pick = QHBoxLayout()
        pick.addWidget(QLabel("Layer settings for"))
        self.source = QComboBox()
        for x in project["sources"][1:]:
            self.source.addItem(f"Source {x['id']} ({x['type']})", x["id"])
        self.source.currentIndexChanged.connect(self._show_source)
        pick.addWidget(self.source, 1)
        lay.addLayout(pick)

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
        gap_btn = QPushButton("Mark the Shift+drag selection as missing from Source 1")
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
