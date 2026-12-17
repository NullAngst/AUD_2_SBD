"""Step 2, Line up: line every recording up with Recording 1 automatically, see how well it held
and what it found, pick which recording sets the time, and set the blend.

"Fix by hand" opens the two-lane timeline with sync pins for the rare stretch the automatic
lineup cannot hear."""
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
                             QPushButton, QVBoxLayout, QWidget)

from aud_2_sbd import constants
from aud_2_sbd.ui.drift_view import DriftView
from aud_2_sbd.ui.time_text import clock
from aud_2_sbd.ui.value_slider import ValueSlider


def _box():
    f = QFrame()
    f.setFrameShape(QFrame.Shape.StyledPanel)
    return f


class LineupPage(QWidget):
    auto_lineup = pyqtSignal()
    build_blend = pyqtSignal()
    fix_by_hand = pyqtSignal(int)
    play_at = pyqtSignal(float)
    steady_changed = pyqtSignal(object)          # source id, or None for the steadiest
    layer_changed = pyqtSignal(str, float, bool)  # layer key, value, final

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        head = QHBoxLayout()
        self.heading = QLabel("Line up the recordings")
        self.heading.setStyleSheet("font-size: 20px; font-weight: 700;")
        head.addWidget(self.heading)
        head.addStretch(1)
        self.auto = QPushButton("Line up automatically")
        self.auto.setMinimumHeight(40)
        self.auto.clicked.connect(self.auto_lineup)
        head.addWidget(self.auto)
        lay.addLayout(head)

        self.single = QLabel("There is one recording, so there is nothing to line up. Next takes you to Clean up.")
        self.single.setWordWrap(True)
        lay.addWidget(self.single)

        self.body = QWidget()
        bl = QVBoxLayout(self.body)
        bl.setContentsMargins(0, 0, 0, 0)
        status = _box()
        sl = QVBoxLayout(status)
        top = QHBoxLayout()
        self.status = QLabel("")
        self.status.setStyleSheet("font-weight: 600;")
        top.addWidget(self.status, 1)
        self.which = QComboBox()
        self.which.currentIndexChanged.connect(lambda _: self._show_source())
        top.addWidget(self.which)
        sl.addLayout(top)
        cap = QLabel("Tape speed against the timeline over the show: slow curves mean the speed wandered, flat means "
                     "steady. Dashed lines are edits or audio lost at a file join, with how much of the show each loses.")
        cap.setWordWrap(True)
        cap.setEnabled(False)
        sl.addWidget(cap)
        self.drift = DriftView()
        sl.addWidget(self.drift, 1)
        self.edits = QListWidget()
        self.edits.setMaximumHeight(96)
        self.edits.itemDoubleClicked.connect(lambda it: self.play_at.emit(it.data(Qt.ItemDataRole.UserRole) or 0.0))
        sl.addWidget(self.edits)
        row = QHBoxLayout()
        self.play_edit = QPushButton("Play here")
        self.play_edit.clicked.connect(self._play_selected)
        self.manual = QPushButton("Fix by hand (timeline with sync pins)")
        self.manual.clicked.connect(lambda: self.fix_by_hand.emit(self.which.currentData() or 2))
        row.addWidget(self.play_edit)
        row.addStretch(1)
        row.addWidget(self.manual)
        sl.addLayout(row)
        bl.addWidget(status)

        settings = QHBoxLayout()
        clock_box = _box()
        cl = QVBoxLayout(clock_box)
        cl.addWidget(QLabel("<b>Time follows</b>"))
        t = QLabel("The finished audio runs on this recording's clock. Pick the video if the audio goes back on it.")
        t.setWordWrap(True)
        t.setEnabled(False)
        cl.addWidget(t)
        self.steady = QComboBox()
        self.steady.currentIndexChanged.connect(lambda _: self.steady_changed.emit(self.steady.currentData()))
        cl.addWidget(self.steady)
        cl.addStretch(1)
        settings.addWidget(clock_box, 1)
        blend_box = _box()
        gl = QGridLayout(blend_box)
        gl.addWidget(QLabel("<b>Blend</b>"), 0, 0, 1, 2)
        b = QLabel("Recording 1 plays in front at full level. The others fill the room under it and take over "
                   "where it has gaps.")
        b.setWordWrap(True)
        b.setEnabled(False)
        gl.addWidget(b, 1, 0, 1, 2)
        lo, hi = constants.LAYER_LEVEL_RANGE_DB
        self.level = ValueSlider("Fill level under the front", lo, hi, 0.5, constants.LAYER_LEVEL_DB, unit="dB")
        self.width = ValueSlider("Fill width", 1.0, 2.0, 0.05, constants.LAYER_WIDTH, unit="x")
        self.rise = ValueSlider("Rise where the front goes quiet", 0.0, 12.0, 0.5, constants.LAYER_RISE_DB, unit="dB")
        for i, (w, key) in enumerate(((self.level, "level_db"), (self.width, "width"), (self.rise, "rise_db"))):
            w.changed.connect(lambda v, final, k=key: self.layer_changed.emit(k, v, final))
            gl.addWidget(w, 2 + i, 0, 1, 2)
        settings.addWidget(blend_box, 1)
        bl.addLayout(settings)
        brow = QHBoxLayout()
        self.blend_state = QLabel("")
        self.blend_state.setEnabled(False)
        brow.addWidget(self.blend_state, 1)
        self.build = QPushButton("Build the blend")
        self.build.setMinimumHeight(38)
        self.build.clicked.connect(self.build_blend)
        brow.addWidget(self.build)
        bl.addLayout(brow)
        lay.addWidget(self.body, 1)
        self.project = None

    def set_project(self, project, blend_ready):
        self.project = project
        multi = bool(project and len(project["sources"]) > 1)
        self.single.setVisible(not multi)
        self.body.setVisible(multi)
        self.auto.setVisible(multi)
        if not multi:
            return
        keep = self.which.currentData()
        self.which.blockSignals(True)
        self.which.clear()
        for s in project["sources"][1:]:
            self.which.addItem(f"Recording {s['id']} ({s['type']})", s["id"])
        if keep is not None and self.which.findData(keep) >= 0:
            self.which.setCurrentIndex(self.which.findData(keep))
        self.which.setVisible(len(project["sources"]) > 2)
        self.which.blockSignals(False)
        ms = project.get("matrix_settings", {})
        self.steady.blockSignals(True)
        self.steady.clear()
        self.steady.addItem("The steadiest recording (automatic)", None)
        for s in project["sources"]:
            self.steady.addItem(f"Recording {s['id']} ({s['type']})", s["id"])
        if ms.get("steady_override") and ms.get("steady_source") is not None:
            self.steady.setCurrentIndex(max(self.steady.findData(ms["steady_source"]), 0))
        self.steady.blockSignals(False)
        lay = (project["sources"][1].get("layer") or {})
        self.level.set_value(lay.get("level_db", constants.LAYER_LEVEL_DB))
        self.width.set_value(lay.get("width", constants.LAYER_WIDTH))
        self.rise.set_value(lay.get("rise_db", constants.LAYER_RISE_DB))
        self.blend_state.setText("The blend is up to date." if blend_ready else
                                 "The blend needs building (Next builds it too).")
        self._show_source()

    def _show_source(self):
        if not self.project or len(self.project["sources"]) < 2:
            return
        sid = self.which.currentData() or self.project["sources"][1]["id"]
        src = next(s for s in self.project["sources"] if s["id"] == sid)
        drift = src.get("drift") or {}
        self.drift.set_drift(drift)
        if not src.get("runs"):
            self.status.setText(f"Recording {sid} is not lined up yet.")
        elif drift.get("method") == "spectral":
            self.status.setText(f"Recording {sid}: lined up, {drift.get('confident_pct', 0):.0f}% of the show "
                                f"checked and holding.")
        else:
            self.status.setText(f"Recording {sid}: placed. Line up automatically to follow it through the show.")
        self.edits.clear()
        for at, gap, k in self._master_gaps(sid):
            it = QListWidgetItem(f"Recording 1 has nothing for {clock(gap)} at {clock(at)}, between its files "
                                 f"{k + 1} and {k + 2}; this recording fills it.")
            it.setData(Qt.ItemDataRole.UserRole, max(at - 3.0, 0.0))
            self.edits.addItem(it)
        joins = [e for e in drift.get("edits", []) if e["kind"] == "join"]
        for e in drift.get("edits", []):
            if e["kind"] != "edit":
                continue
            where = "this recording" if e["side"] == "this source" else "Recording 1"
            it = QListWidgetItem(f"Edit at {clock(e['timeline_s'])}: {e['missing_s']:.1f} s of the show missing "
                                 f"in {where} (found by {e['placed_by']})")
            it.setData(Qt.ItemDataRole.UserRole, max(e["timeline_s"] - 3.0, 0.0))
            self.edits.addItem(it)
        if joins:
            ms = sorted(round(e["missing_s"] * 1000) for e in joins)
            it = QListWidgetItem(f"{len(joins)} file join{'s' if len(joins) > 1 else ''} lost "
                                 f"{', '.join(str(m) for m in ms)} ms; the lineup puts it back.")
            it.setData(Qt.ItemDataRole.UserRole, max(joins[0]["timeline_s"] - 3.0, 0.0))
            self.edits.addItem(it)
        if not self.edits.count():
            self.edits.addItem("No edits found." if src.get("runs") else "")
        self.play_edit.setEnabled(self.edits.count() > 0)

    def _master_gaps(self, sid):
        """(timeline start, length, file index) of each gap in Recording 1 that recording sid measured."""
        ms = self.project.get("matrix_settings", {})
        if ms.get("master_gaps_by") != sid:
            return []
        sr = self.project["sample_rate"]
        lengths = [f["frames"] / sr for f in self.project["sources"][0]["files"]]
        out, pos = [], 0.0
        for k, g in enumerate(ms.get("master_gaps", [])):
            pos += lengths[k]
            if g:
                out.append((pos, g, k))
            pos += g or 0.0
        return out

    def _play_selected(self):
        it = self.edits.currentItem() or self.edits.item(0)
        if it is not None and it.data(Qt.ItemDataRole.UserRole) is not None:
            self.play_at.emit(float(it.data(Qt.ItemDataRole.UserRole)))
