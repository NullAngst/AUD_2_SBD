"""Step 4, Tracks: where each track starts and what it is called. Splits drag on the waveform; the
table holds the titles; Hear split plays the seconds around a split."""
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
        for b in (self.add, self.paste):
            b.setMinimumHeight(36)
            head.addWidget(b)
        lay.addLayout(head)
        note = QLabel("Each track starts at a split. Drag a split on the waveform to move it; Hear split plays the "
                      "seconds around it.")
        note.setEnabled(False)
        note.setWordWrap(True)
        lay.addWidget(note)
        split = QSplitter(Qt.Orientation.Vertical)
        self.listen = ListenBar(compare_controls=False)
        split.addWidget(self.listen)
        body = QWidget()
        bl = QVBoxLayout(body)
        bl.setContentsMargins(0, 0, 0, 0)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["#", "Title", "Starts", "Length", ""])
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.itemChanged.connect(self._edited)
        bl.addWidget(self.table, 1)
        row = QHBoxLayout()
        self.splits = QCheckBox("Export one file per track")
        self.splits.toggled.connect(self.splits_toggled)
        row.addWidget(self.splits)
        row.addStretch(1)
        self.remove = QPushButton("Remove selected split")
        self.remove.clicked.connect(self._remove)
        row.addWidget(self.remove)
        bl.addLayout(row)
        split.addWidget(body)
        split.setSizes([260, 420])
        lay.addWidget(split, 1)
        self.markers = []

    def set_markers(self, markers, total_s, splits_enabled):
        """One row per track. Before the first split there is a track of its own only if it lasts more
        than a second (split_markers.segments); that row has no marker until it gets a title."""
        self.markers = markers
        order = sorted(range(len(markers)), key=lambda i: markers[i]["t"])
        self.lead = not markers or markers[order[0]]["t"] > 1.0
        self.row_marker = ([None] if self.lead else []) + order
        segs = split_markers.segments(markers, total_s) if total_s > 0 else []
        self.table.blockSignals(True)
        self.table.setRowCount(len(segs))
        for r, (start, end, number, title) in enumerate(segs):
            for c, text in enumerate((f"{number:02d}", title, clock(start), clock(end - start))):
                item = QTableWidgetItem(text)
                if c != 1:
                    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self.table.setItem(r, c, item)
            b = QPushButton("Hear split")
            b.clicked.connect(lambda _=False, t=start: self.hear_split.emit(t))
            self.table.setCellWidget(r, 4, b)
        self.table.blockSignals(False)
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

    def _remove(self):
        idx = self._marker_index(self.table.currentRow())
        if idx is not None:
            self.remove_split.emit(idx)
