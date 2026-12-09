"""Export: tags first, then the tracks (with Verify each title), then render settings.

With Verify each title on, "Play next unverified" plays the first seconds of the next track whose
title is not confirmed yet; correct the title if needed and press "Title is right". Render warns
when titles are still unverified. Playback goes through the main window's transport.
"""
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QGridLayout, QGroupBox,
                             QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea,
                             QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from aud_2_sbd import constants
from aud_2_sbd.core import split_markers
from aud_2_sbd.ui.transport_bar import clock

FIELDS = (("artist", "Artist"), ("date", "Date"), ("venue", "Venue"), ("location", "City, state/country"),
          ("album", "Album / event"), ("source", "Source"), ("lineage", "Lineage"), ("taper", "Taper"),
          ("transfer", "Transfer"))
VERIFY_SECONDS = 8.0


class ExportDialog(QDialog):
    play_from = pyqtSignal(float, float)       # start s, seconds
    stop_playback = pyqtSignal()

    def __init__(self, project, total_s, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Export")
        self.project = project
        self.total_s = total_s
        outer = QVBoxLayout(self)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body = QWidget()
        lay = QVBoxLayout(body)
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)

        show = QGroupBox("Show")
        grid = QGridLayout(show)
        tags = project.get("tags", {})
        self.edits = {}
        for k, (key, label) in enumerate(FIELDS):
            e = QLineEdit(tags.get(key, ""))
            grid.addWidget(QLabel(label), (k // 3) * 2, k % 3)
            grid.addWidget(e, (k // 3) * 2 + 1, k % 3)
            self.edits[key] = e
        self.edits["date"].setPlaceholderText("1999-07-04")
        self.edits["lineage"].setPlaceholderText("AUD master cassette > deck > capture > FLAC")
        self.notes = QPlainTextEdit(tags.get("notes", ""))
        self.notes.setPlaceholderText("Notes paragraph for the info file")
        self.notes.setMaximumHeight(70)
        grid.addWidget(QLabel("Notes"), 6, 0)
        grid.addWidget(self.notes, 7, 0, 1, 3)
        info = project.get("info", {})
        self.auto_lineage = QCheckBox("Add the source and lineage line to Notes")
        self.auto_lineage.setChecked(info.get("auto_lineage", True))
        self.auto_stages = QCheckBox("Add a summary of the stages used to Notes")
        self.auto_stages.setChecked(info.get("auto_stages", True))
        grid.addWidget(self.auto_lineage, 8, 0, 1, 3)
        grid.addWidget(self.auto_stages, 9, 0, 1, 3)
        lay.addWidget(show)

        tracks = QGroupBox("Tracks")
        tl = QVBoxLayout(tracks)
        top = QHBoxLayout()
        self.splits = QCheckBox("One file per track")
        markers = project.get("markers") or []
        self.splits.setChecked(bool(project.get("splits_enabled", True)) and bool(markers))
        self.verify = QCheckBox("Verify each title")
        self.verify.setChecked(bool(markers))
        self.verify.toggled.connect(self._refresh_count)
        top.addWidget(self.splits)
        top.addStretch(1)
        top.addWidget(self.verify)
        tl.addLayout(top)
        self.segments = split_markers.segments(markers, total_s) if markers else []
        self.rows = self._rows(markers)
        self.table = QTableWidget(len(self.rows), 4)
        self.table.setHorizontalHeaderLabels(["#", "Title", "Length", "Verified"])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.verticalHeader().setVisible(False)
        for r, row in enumerate(self.rows):
            self.table.setItem(r, 0, _ro(f"{row['number']:02d}"))
            self.table.setItem(r, 1, QTableWidgetItem(row["title"]))
            self.table.setItem(r, 2, _ro(clock(row["end"] - row["start"])))
            self.table.setItem(r, 3, _ro("Yes" if row["verified"] else ""))
        self.table.itemChanged.connect(self._title_edited)
        self.table.setMinimumHeight(min(60 + 30 * len(self.rows), 320))
        tl.addWidget(self.table)
        walk = QHBoxLayout()
        self.next_btn = QPushButton("Play next unverified")
        self.next_btn.clicked.connect(self._play_next)
        self.again_btn = QPushButton("Play again")
        self.again_btn.clicked.connect(self._play_current)
        self.ok_btn = QPushButton("Title is right")
        self.ok_btn.clicked.connect(self._confirm_current)
        for w in (self.next_btn, self.again_btn, self.ok_btn):
            walk.addWidget(w)
        walk.addStretch(1)
        self.count = QLabel("")
        walk.addWidget(self.count)
        tl.addLayout(walk)
        if not self.rows:
            tl.addWidget(QLabel("No split markers: the show exports as one file. Add song ends in Line up or Tracks."))
        lay.addWidget(tracks)

        render = QGroupBox("Render")
        form = QFormLayout(render)
        self.name = QLineEdit(constants.DEFAULT_OUTPUT_NAME)
        form.addRow("File name", self.name)
        self.fmt = QComboBox()
        self.fmt.addItems(constants.EXPORT_FORMATS)
        self.depth = QComboBox()
        self.fmt.currentTextChanged.connect(self._depths)
        self._depths("FLAC")
        form.addRow("Format", self.fmt)
        form.addRow("Bit depth", self.depth)
        self.rate = QComboBox()
        native = project.get("sample_rate", 48000)
        self.rate.addItem(f"Native ({native} Hz)", None)
        for r in (44100, 48000, 88200, 96000):
            if r != native:
                self.rate.addItem(f"{r} Hz", r)
        form.addRow("Sample rate", self.rate)
        self.full = QCheckBox("Full-show file")
        self.full.setChecked(True)
        self.info = QCheckBox("Info .txt from the release template")
        self.info.setChecked(True)
        self.adjusted = QCheckBox("Adjusted source copies (matrix)")
        self.adjusted.setChecked(True)
        self.adjusted.setVisible(bool(project.get("matrix")))
        for w in (self.full, self.info, self.adjusted):
            form.addRow(w)
        lay.addWidget(render)

        buttons = QDialogButtonBox()
        self.render_btn = buttons.addButton("Render", QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton(QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._render)
        buttons.rejected.connect(self.reject)
        outer.addWidget(buttons)
        self.current = None
        self._refresh_count()
        self.resize(720, 760)

    def _rows(self, markers):
        """One row per exported track. The stretch before the first marker counts when it is a track."""
        by_t = {round(m["t"], 6): m for m in markers}
        rows = []
        for a, b, number, title in self.segments:
            m = by_t.get(round(a, 6))
            rows.append({"start": a, "end": b, "number": number, "title": (m or {}).get("title") or title,
                         "marker": m, "verified": bool((m or {}).get("verified"))})
        return rows

    def _depths(self, fmt):
        self.depth.clear()
        for d in (constants.FLAC_DEPTHS if fmt == "FLAC" else constants.WAV_DEPTHS):
            self.depth.addItem("32-bit float" if d == 32 else f"{d}-bit", d)
        self.depth.setCurrentIndex(self.depth.count() - 1 if fmt == "FLAC" else 1)

    # verify walk
    def _unverified(self):
        return [i for i, r in enumerate(self.rows) if not r["verified"]]

    def _refresh_count(self):
        on = self.verify.isChecked() and bool(self.rows)
        for w in (self.next_btn, self.again_btn, self.ok_btn):
            w.setVisible(on)
        left = len(self._unverified())
        self.count.setText(f"{len(self.rows) - left} of {len(self.rows)} titles verified" if on else "")

    def _play_next(self):
        todo = self._unverified()
        if not todo:
            self.count.setText("Every title is verified.")
            return
        self.current = todo[0]
        self.table.selectRow(self.current)
        self.table.setCurrentCell(self.current, 1)
        self._play_current()

    def _play_current(self):
        if self.current is None:
            r = self.table.currentRow()
            self.current = r if r >= 0 else None
        if self.current is not None:
            row = self.rows[self.current]
            self.play_from.emit(row["start"], min(VERIFY_SECONDS, row["end"] - row["start"]))

    def _confirm_current(self):
        r = self.current if self.current is not None else self.table.currentRow()
        if r is None or r < 0:
            return
        self.rows[r]["verified"] = True
        self.table.blockSignals(True)
        self.table.setItem(r, 3, _ro("Yes"))
        self.table.blockSignals(False)
        self.stop_playback.emit()
        self.current = None
        self._refresh_count()
        if self._unverified():
            self._play_next()

    def _title_edited(self, item):
        if item.column() != 1:
            return
        row = self.rows[item.row()]
        row["title"] = item.text()

    def _render(self):
        self.stop_playback.emit()
        left = len(self._unverified())
        if self.verify.isChecked() and left:
            answer = QMessageBox.question(self, "Export", f"{left} track title{'s are' if left > 1 else ' is'} not "
                                          "verified yet. Render anyway?")
            if answer != QMessageBox.StandardButton.Yes:
                return
        self.accept()

    # results
    def apply_to(self, project):
        """Tags, info options, track titles and verified flags back into the project."""
        project["tags"] = {k: e.text().strip() for k, e in self.edits.items()}
        project["tags"]["notes"] = self.notes.toPlainText().strip()
        project["info"] = {"auto_lineage": self.auto_lineage.isChecked(), "auto_stages": self.auto_stages.isChecked()}
        project["splits_enabled"] = self.splits.isChecked()
        markers = project.setdefault("markers", [])
        for row in self.rows:
            m = row["marker"]
            if m is None:
                if row["start"] > 0 or row["title"] == f"Track {row['number']:02d}":
                    continue
                m = {"t": 0.0, "title": "", "number": None}
                markers.append(m)
            m["title"] = row["title"]
            m["verified"] = row["verified"]
        split_markers.renumber(markers)

    def values(self):
        return {"name": self.name.text() or constants.DEFAULT_OUTPUT_NAME, "format": self.fmt.currentText(),
                "depth": self.depth.currentData(), "sample_rate": self.rate.currentData(),
                "full_show": self.full.isChecked(), "splits": self.splits.isChecked(),
                "write_info": self.info.isChecked(), "adjusted": self.adjusted.isChecked()}


def _ro(text):
    item = QTableWidgetItem(text)
    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
    return item
