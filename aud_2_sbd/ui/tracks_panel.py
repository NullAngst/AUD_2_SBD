"""Tracks inspector: the split markers as a track list with editable titles and numbers.

Markers come from song-end marks (Line up, or Shift+1) and from M at the playhead. A song where a
source cut early is flagged, since that source's audio stops before the track does.
"""
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (QCheckBox, QHBoxLayout, QLabel, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout,
                             QWidget)

from aud_2_sbd.ui.transport_bar import clock


class TracksPanel(QWidget):
    changed = pyqtSignal()
    add_at_playhead = pyqtSignal()
    add_end_at_playhead = pyqtSignal()
    remove_marker = pyqtSignal(int)
    goto = pyqtSignal(float)
    splits_toggled = pyqtSignal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("<b>Tracks</b>"))
        self.enabled = QCheckBox("Export one file per track")
        self.enabled.toggled.connect(self.splits_toggled)
        lay.addWidget(self.enabled)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["#", "Title", "Starts", "Note"])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.verticalHeader().setVisible(False)
        self.table.itemChanged.connect(self._edited)
        self.table.cellDoubleClicked.connect(lambda r, _c: self.goto.emit(self.markers[r]["t"]) if r < len(self.markers) else None)
        lay.addWidget(self.table, 1)
        row = QHBoxLayout()
        for label, sig in (("Track starts here (M)", self.add_at_playhead), ("Song ends here (Shift+1)", self.add_end_at_playhead)):
            b = QPushButton(label)
            b.clicked.connect(sig)
            row.addWidget(b)
        rem = QPushButton("Remove")
        rem.clicked.connect(lambda: self.remove_marker.emit(self.table.currentRow()) if self.table.currentRow() >= 0 else None)
        row.addWidget(rem)
        lay.addLayout(row)
        lay.addWidget(QLabel("Double-click a track to jump to it. Drag its flag on the ruler to move it."))
        self.markers = []
        self._loading = False

    def set_markers(self, markers, enabled, early=None):
        """early: {marker index: [source ids that cut that song short]}"""
        self._loading = True
        self.markers = markers
        self.enabled.setChecked(bool(enabled))
        self.table.setRowCount(len(markers))
        for i, m in enumerate(markers):
            self.table.setItem(i, 0, QTableWidgetItem(str(m.get("number") or i + 1)))
            self.table.setItem(i, 1, QTableWidgetItem(m.get("title", "")))
            start = QTableWidgetItem(clock(m["t"]))
            start.setFlags(start.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.table.setItem(i, 2, start)
            cut = (early or {}).get(i) or []
            note = QTableWidgetItem(("Source " + ", ".join(map(str, cut)) + " cut the song before this one short") if cut else "")
            note.setFlags(note.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.table.setItem(i, 3, note)
        self._loading = False

    def _edited(self, item):
        if self._loading or item.row() >= len(self.markers):
            return
        m = self.markers[item.row()]
        if item.column() == 1:
            m["title"] = item.text()
            m["verified"] = False
        elif item.column() == 0:
            try:
                m["number"] = int(item.text())
                m["manual_number"] = True
            except ValueError:
                return
        self.changed.emit()
