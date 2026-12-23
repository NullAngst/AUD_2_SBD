"""Step 4, Tracks: where each track starts and what it is called. Splits drag on the waveform; the
table holds the titles; Hear split plays the seconds around a split. Below it, level, tone and width
per track: everything there can be typed over or switched off."""
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (QCheckBox, QHBoxLayout, QHeaderView, QLabel, QPushButton, QSplitter, QTableWidget,
                             QTableWidgetItem, QVBoxLayout, QWidget)

from aud_2_sbd.core import split_markers
from aud_2_sbd.ui.listen_bar import ListenBar
from aud_2_sbd.ui.time_text import clock


class TracksPage(QWidget):
    add_split = pyqtSignal()
    remove_split = pyqtSignal(int)
    title_changed = pyqtSignal(int, str)
    hear_split = pyqtSignal(float)
    paste_titles = pyqtSignal()
    splits_toggled = pyqtSignal(bool)
    load_points = pyqtSignal()
    trim_start = pyqtSignal(float)               # leave off everything before this
    repairs = pyqtSignal()
    details = pyqtSignal(int)                    # marker index
    flag_changed = pyqtSignal(int, str, object)  # marker index, "quiet" / "break" / "gain_db", value
    shape_changed = pyqtSignal(str, bool)        # "level" / "tone" / "pseudo"

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        head = QHBoxLayout()
        title = QLabel("Tracks")
        title.setStyleSheet("font-size: 20px; font-weight: 700;")
        head.addWidget(title)
        head.addStretch(1)
        self.add = QPushButton("Add split at playhead")
        self.add.setToolTip("M")
        self.add.clicked.connect(self.add_split)
        self.paste = QPushButton("Paste track list")
        self.paste.clicked.connect(self.paste_titles)
        self.points = QPushButton("Load track points")
        self.points.setToolTip("From a Kdenlive project, a cue sheet or Audacity labels")
        self.points.clicked.connect(self.load_points)
        self.repair = QPushButton("Repairs")
        self.repair.setToolTip("Cut a dead stretch, end the recording earlier, split or join its files. Shift+drag on the waveform first to fill "
                               "in the times.")
        self.repair.clicked.connect(self.repairs)
        for b in (self.add, self.paste, self.points, self.repair):
            b.setMinimumHeight(36)
            head.addWidget(b)
        lay.addLayout(head)
        note = QLabel("Each track starts at a split. Drag a split on the waveform to move it; Hear split plays the "
                      "seconds around it.")
        note.setEnabled(False)
        note.setWordWrap(True)
        lay.addWidget(note)
        self.trim_row = QWidget()
        tr = QHBoxLayout(self.trim_row)
        tr.setContentsMargins(0, 0, 0, 0)
        self.trim_note = QLabel("")
        tr.addWidget(self.trim_note, 1)
        hear, take, leave = QPushButton("Hear it"), QPushButton("Start there"), QPushButton("Leave it")
        hear.clicked.connect(lambda: self.hear_split.emit(self.trim_at))
        take.clicked.connect(lambda: self.trim_start.emit(self.trim_at))
        leave.clicked.connect(lambda: self.trim_row.setVisible(False))
        for b in (hear, take, leave):
            tr.addWidget(b)
        self.trim_at = 0.0
        self.trim_row.setVisible(False)
        lay.addWidget(self.trim_row)
        split = QSplitter(Qt.Orientation.Vertical)
        self.listen = ListenBar(compare_controls=False)
        split.addWidget(self.listen)
        body = QWidget()
        bl = QVBoxLayout(body)
        bl.setContentsMargins(0, 0, 0, 0)
        self.table = QTableWidget(0, 9)
        self.table.setHorizontalHeaderLabels(["#", "Title", "Starts", "Length", "LUFS", "Gain", "Quiet", "Break", ""])
        self.table.horizontalHeaderItem(5).setToolTip("dB, with the level evened out. Type over it to set your own; clear it to go back.")
        self.table.horizontalHeaderItem(6).setToolTip("An intro, an outro or a piano piece: sits a little under the songs")
        self.table.horizontalHeaderItem(7).setToolTip("An encore break or a set break: discs change here first")
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.itemChanged.connect(self._edited)
        bl.addWidget(self.table, 1)
        row = QHBoxLayout()
        self.splits = QCheckBox("Export one file per track")
        self.splits.toggled.connect(self.splits_toggled)
        row.addWidget(self.splits)
        self.level = QCheckBox("Even out level and tone")
        self.level.setToolTip("Every song to the same loudness, and halfway to the set's average sound. For recordings where someone rode the gain, "
                              "and for sets from several nights. Leave it off for a healthy board recording.")
        self.tone = QCheckBox("Match tone to the blend")
        self.tone.setToolTip("Eases songs only one recording has toward the sound of the blended ones")
        self.pseudo = QCheckBox("Pseudo-stereo for near-mono tracks")
        self.pseudo.setToolTip("Adds a quiet late copy of the centre to the sides. The mono sum stays the same.")
        for box, key in ((self.level, "level"), (self.tone, "tone"), (self.pseudo, "pseudo")):
            box.toggled.connect(lambda on, k=key: self.shape_changed.emit(k, on))
            row.addWidget(box)
        row.addStretch(1)
        self.more = QPushButton("Track details")
        self.more.setToolTip("Comment, original artist, working title and tags of the selected track")
        self.more.clicked.connect(self._details)
        row.addWidget(self.more)
        self.remove = QPushButton("Remove selected split")
        self.remove.clicked.connect(self._remove)
        row.addWidget(self.remove)
        bl.addLayout(row)
        self.shape_note = QLabel("")
        self.shape_note.setWordWrap(True)
        self.shape_note.setEnabled(False)
        bl.addWidget(self.shape_note)
        split.addWidget(body)
        split.setSizes([260, 420])
        lay.addWidget(split, 1)
        self.markers = []
        self.rows = []

    def suggest_trim(self, at):
        """Offer to leave off the time before the show, or hide the offer."""
        self.trim_row.setVisible(at is not None)
        if at is not None:
            self.trim_at = float(at)
            self.trim_note.setText(f"The show seems to start at {clock(at)}: it stays quiet until then.")

    def set_shape(self, settings, rows, note="", blend=False):
        """settings: which shaping is on. rows: per track what was measured and done (jobs/shape_job.py)."""
        for box, key in ((self.level, "level"), (self.tone, "tone"), (self.pseudo, "pseudo")):
            box.blockSignals(True)
            box.setChecked(bool(settings.get(key)))
            box.blockSignals(False)
        self.tone.setVisible(blend)
        self.shape_note.setText(note)
        self.rows = rows
        self._fill_shape()

    def _fill_shape(self):
        self.table.blockSignals(True)
        for r in range(self.table.rowCount()):
            m = self._marker_index(r)
            marker = self.markers[m] if m is not None else {}
            row = self.rows[r] if r < len(self.rows) else {}
            lufs = QTableWidgetItem(f"{row['lufs']:.1f}" if row.get("lufs") is not None else "")
            lufs.setFlags(lufs.flags() & ~Qt.ItemFlag.ItemIsEditable)
            if row.get("tone"):
                lufs.setToolTip(f"Tone: {row['tone']}")
            own = marker.get("gain_db")
            gain = QTableWidgetItem(f"{own:+.1f}" if own is not None else (f"{row['gain_db']:+.1f}" if self.level.isChecked() and "gain_db" in row else ""))
            if m is None or not self.level.isChecked():
                gain.setFlags(gain.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.table.setItem(r, 4, lufs)
            self.table.setItem(r, 5, gain)
            for c, key in ((6, "quiet"), (7, "break")):
                box = QTableWidgetItem("")
                box.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable if m is not None else Qt.ItemFlag.NoItemFlags)
                if m is not None:
                    box.setCheckState(Qt.CheckState.Checked if marker.get(key) else Qt.CheckState.Unchecked)
                self.table.setItem(r, c, box)
        self.table.blockSignals(False)

    def _details(self):
        idx = self._marker_index(self.table.currentRow())
        if idx is not None:
            self.details.emit(idx)

    def set_markers(self, markers, total_s, splits_enabled):
        """One row per track. Before the first split there is a track of its own only if it lasts more
        than a second (split_markers.segments); that row has no marker until it gets a title."""
        self.markers = markers
        order = sorted(range(len(markers)), key=lambda i: markers[i]["t"])
        self.lead = not markers or markers[order[0]]["t"] > 1.0
        self.row_marker = ([None] if self.lead else []) + order
        segs = split_markers.segments(markers, total_s) if total_s > 0 else []
        self.table.blockSignals(True)
        self.table.setRowCount(0)                # drops the old Hear split buttons with their rows
        self.table.setRowCount(len(segs))
        for r, (start, end, number, title) in enumerate(segs):
            for c, text in enumerate((f"{number:02d}", title, clock(start), clock(end - start))):
                item = QTableWidgetItem(text)
                if c != 1:
                    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self.table.setItem(r, c, item)
            b = QPushButton("Hear split")
            b.clicked.connect(lambda _=False, t=start: self.hear_split.emit(t))
            self.table.setCellWidget(r, 8, b)
        self.table.blockSignals(False)
        self._fill_shape()
        self.splits.blockSignals(True)
        self.splits.setChecked(bool(splits_enabled) and bool(markers))
        self.splits.blockSignals(False)

    def _marker_index(self, row):
        rows = getattr(self, "row_marker", [])
        return rows[row] if 0 <= row < len(rows) else None

    def _edited(self, item):
        if item.column() == 1:
            idx = self._marker_index(item.row())
            self.title_changed.emit(-1 if idx is None else idx, item.text().strip())
            return
        idx = self._marker_index(item.row())
        if idx is None:
            return
        if item.column() == 5:
            try:
                value = float(item.text().replace(",", ".")) if item.text().strip() else None
            except ValueError:
                value = None
            self.flag_changed.emit(idx, "gain_db", value)
        elif item.column() in (6, 7):
            self.flag_changed.emit(idx, "quiet" if item.column() == 6 else "break", item.checkState() == Qt.CheckState.Checked)

    def _remove(self):
        idx = self._marker_index(self.table.currentRow())
        if idx is not None:
            self.remove_split.emit(idx)
