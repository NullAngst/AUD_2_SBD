"""Track list: split markers with editable titles and numbers. Every marker is placed by the user."""
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (QCheckBox, QHBoxLayout, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout,
                             QWidget)

from aud_2_sbd.ui.transport_bar import clock


class SplitPanel(QWidget):
    changed = pyqtSignal()
    add_at_playhead = pyqtSignal()
    remove_marker = pyqtSignal(int)
    splits_toggled = pyqtSignal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        self.enabled = QCheckBox("Export split files")
        self.enabled.toggled.connect(self.splits_toggled)
        lay.addWidget(self.enabled)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Start", "#", "Title"])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.itemChanged.connect(self._edited)
        lay.addWidget(self.table)
        row = QHBoxLayout()
        add = QPushButton("Add at playhead (M)")
        add.clicked.connect(self.add_at_playhead)
        rem = QPushButton("Remove selected")
        rem.clicked.connect(lambda: self.remove_marker.emit(self.table.currentRow()) if self.table.currentRow() >= 0 else None)
        row.addWidget(add)
        row.addWidget(rem)
        lay.addLayout(row)
        self.markers = []
        self._loading = False

    def set_markers(self, markers, enabled):
        self._loading = True
        self.markers = markers
        self.enabled.setChecked(bool(enabled))
        self.table.setRowCount(len(markers))
        for i, m in enumerate(markers):
            t = QTableWidgetItem(clock(m["t"]))
            t.setFlags(t.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.table.setItem(i, 0, t)
            self.table.setItem(i, 1, QTableWidgetItem(str(m.get("number") or i + 1)))
            self.table.setItem(i, 2, QTableWidgetItem(m.get("title", "")))
        self._loading = False

    def _edited(self, item):
        if self._loading:
            return
        r = item.row()
        if r >= len(self.markers):
            return
        if item.column() == 2:
            self.markers[r]["title"] = item.text()
        elif item.column() == 1:
            try:
                self.markers[r]["number"] = int(item.text())
                self.markers[r]["manual_number"] = True
            except ValueError:
                return
        self.changed.emit()
