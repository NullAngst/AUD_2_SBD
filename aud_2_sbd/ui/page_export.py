"""Step 5, Export: tags first, then the tracks (with Verify each title), the release and its artwork, the
discs, the loudness, then the files to write.

With Verify each title on, "Play next unverified" plays the first seconds of the next track whose
title is not confirmed yet; correct the title if needed and press "Title is right". Export warns
when titles are still unverified. Playback goes through the main window.
"""
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QGridLayout, QGroupBox, QHBoxLayout, QHeaderView,
                             QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea, QTableWidget,
                             QTableWidgetItem, QVBoxLayout, QWidget)

from aud_2_sbd import constants
from aud_2_sbd.core import split_markers, stage_loudness, stage_registry
from aud_2_sbd.ui.disc_panel import DiscPanel
from aud_2_sbd.ui.release_panel import ReleasePanel
from aud_2_sbd.ui.time_text import clock

FIELDS = (("artist", "Artist"), ("date", "Date"), ("venue", "Venue"), ("location", "City, state/country"),
          ("album", "Album / event"), ("source", "Source"), ("lineage", "Lineage"), ("taper", "Taper"),
          ("transfer", "Transfer"), ("format", "Format (report)"))
VERIFY_SECONDS = 8.0


class ExportPage(QWidget):
    """The page around the form: a heading, the form, and the Export button. The form is rebuilt
    for each project (set_project), since its rows come from the project's splits."""
    play_from = pyqtSignal(float, float)       # start s, seconds
    stop_playback = pyqtSignal()
    export = pyqtSignal()
    check_loudness = pyqtSignal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        title = QLabel("Export")
        title.setStyleSheet("font-size: 20px; font-weight: 700;")
        lay.addWidget(title)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        lay.addWidget(self.scroll, 1)
        row = QHBoxLayout()
        self.where = QLabel("")
        self.where.setEnabled(False)
        row.addWidget(self.where, 1)
        lay.addLayout(row)
        self.label = "Export"           # the main window's Next button shows this
        self.form = None

    def set_project(self, project, total_s, folder=None):
        self.form = ExportForm(project, total_s)
        self.form.play_from.connect(self.play_from)
        self.form.stop_playback.connect(self.stop_playback)
        self.form.check_loudness.connect(self.check_loudness)
        self.scroll.setWidget(self.form)
        self.where.setText(f"Saves to {folder}, with a report .txt and SHA-256 sums." if folder else "")
        n = len(self.form.rows) or 1
        self.label = f"Export {n} track{'s' if n > 1 else ''}" if self.form.rows else "Export the show"

    def _export(self):
        if self.form is not None and self.form.ready():
            self.export.emit()


class ExportForm(QWidget):
    play_from = pyqtSignal(float, float)       # start s, seconds
    stop_playback = pyqtSignal()
    check_loudness = pyqtSignal(float)         # target

    def __init__(self, project, total_s, parent=None):
        super().__init__(parent)
        self.project = project
        self.total_s = total_s
        lay = QVBoxLayout(self)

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
        self.edits["format"].setPlaceholderText("2CD (blank: the file format)")
        self.notes = QPlainTextEdit(tags.get("notes", ""))
        self.notes.setPlaceholderText("Notes paragraph for the info file")
        self.notes.setMaximumHeight(70)
        grid.addWidget(QLabel("Notes"), 8, 0)
        grid.addWidget(self.notes, 9, 0, 1, 3)
        info = project.get("info", {})
        self.auto_lineage = QCheckBox("End the Lineage line with the sources and this app")
        self.auto_lineage.setChecked(info.get("auto_lineage", True))
        self.auto_stages = QCheckBox("List the matrix, lineup and cleanup settings in Notes")
        self.auto_stages.setChecked(info.get("auto_stages", True))
        grid.addWidget(self.auto_lineage, 10, 0, 1, 3)
        grid.addWidget(self.auto_stages, 11, 0, 1, 3)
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
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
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
            tl.addWidget(QLabel("No splits: the show exports as one file. Add splits in Tracks."))
        lay.addWidget(tracks)

        self.release = ReleasePanel(project)
        lay.addWidget(self.release)
        self.discs = DiscPanel(project, total_s)
        self.discs.changed.connect(self._discs_changed)
        lay.addWidget(self.discs)

        loud = QGroupBox("Loudness")
        ll = QHBoxLayout(loud)
        now = stage_registry.values(project.get("live"), stage_loudness)
        self.level_on = QCheckBox("One level for the whole release, toward")
        self.level_on.setChecked(bool(now.get("enabled")))
        self.target = QDoubleSpinBox()
        self.target.setRange(*constants.LOUDNESS_RANGE_LUFS)
        self.target.setSingleStep(0.5)
        self.target.setSuffix(" LUFS")
        self.target.setKeyboardTracking(False)
        self.target.setValue(float(now["target_lufs"]))
        self.level_on.toggled.connect(self.target.setEnabled)
        self.target.setEnabled(self.level_on.isChecked())
        check = QPushButton("See where it lands")
        check.setToolTip("Measures the whole show. It stays under the target when the limiter would have to work too hard.")
        check.clicked.connect(lambda: self.check_loudness.emit(self.target.value()))
        self.lands = QLabel("")
        self.lands.setWordWrap(True)
        for w in (self.level_on, self.target, check):
            ll.addWidget(w)
        ll.addWidget(self.lands, 1)
        lay.addWidget(loud)

        render = QGroupBox("Render")
        form = QFormLayout(render)
        self.name = QLineEdit(constants.DEFAULT_OUTPUT_NAME)
        form.addRow("File name", self.name)
        self.fmt = QComboBox()
        self.fmt.addItems(constants.EXPORT_FORMATS)
        self.depth = QComboBox()
        self.fmt.currentTextChanged.connect(self._depths)
        self._depths("FLAC")
        pref = project.get("template_export") or (project.get("exports") or [{}])[-1]
        if pref.get("format") in constants.EXPORT_FORMATS:
            self.fmt.setCurrentText(pref["format"])
        if self.depth.findData(pref.get("depth")) >= 0:
            self.depth.setCurrentIndex(self.depth.findData(pref.get("depth")))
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
        self.info = QCheckBox("Report .txt: per track SHA-256, loudness and true peak, every file read back and checked")
        self.info.setChecked(True)
        self.adjusted = QCheckBox("Adjusted source copies (matrix)")
        self.adjusted.setChecked(True)
        self.adjusted.setVisible(bool(project.get("matrix")))
        for w in (self.full, self.info, self.adjusted):
            form.addRow(w)
        lay.addWidget(render)
        lay.addStretch(1)
        self.current = None
        self._refresh_count()
        self._discs_changed()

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

    def _discs_changed(self):
        """CDs have one format, so its controls rest while they are on."""
        on = self.discs.on.isChecked()
        for w in (self.fmt, self.depth, self.rate):
            w.setEnabled(not on)
        if on:
            self.splits.setChecked(True)
        self.splits.setEnabled(not on)

    def show_landing(self, text):
        self.lands.setText(text)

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

    def ready(self):
        """True when it is fine to go ahead: titles verified, or the user says go anyway."""
        self.stop_playback.emit()
        if self.discs.on.isChecked() and not self.discs.fits:
            QMessageBox.information(self, "Export", self.discs.message.text() or "The discs do not fit.")
            return False
        left = len(self._unverified())
        if self.verify.isChecked() and left:
            answer = QMessageBox.question(self, "Export", f"{left} track title{'s are' if left > 1 else ' is'} not "
                                          "verified yet. Export anyway?")
            return answer == QMessageBox.StandardButton.Yes
        return True

    # results
    def apply_to(self, project):
        """Tags, info options, track titles and verified flags back into the project."""
        project.setdefault("tags", {}).update({k: e.text().strip() for k, e in self.edits.items()})
        project["tags"]["notes"] = self.notes.toPlainText().strip()
        project["info"] = {"auto_lineage": self.auto_lineage.isChecked(), "auto_stages": self.auto_stages.isChecked()}
        self.release.apply_to(project)
        project["discs"] = self.discs.values()
        project.setdefault("live", {}).setdefault("loudness", {}).update(enabled=self.level_on.isChecked(), target_lufs=self.target.value())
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
                "write_info": self.info.isChecked(), "adjusted": self.adjusted.isChecked(), "discs": self.discs.on.isChecked()}


def _ro(text):
    item = QTableWidgetItem(text)
    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
    return item
