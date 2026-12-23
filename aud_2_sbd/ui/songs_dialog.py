"""The songs of one recording: titles and where each starts and ends. For a set of different shows, and
for naming untitled files by matching them with a recording that has titles."""
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (QDialog, QDialogButtonBox, QHBoxLayout, QHeaderView, QLabel, QPushButton, QTableWidget,
                             QTableWidgetItem, QVBoxLayout)

from aud_2_sbd.ui import parse_time
from aud_2_sbd.ui.time_text import clock


class SongsDialog(QDialog):
    find_names = pyqtSignal()

    def __init__(self, src, songs, can_match, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Songs of Recording {src['id']}")
        lay = QVBoxLayout(self)
        note = QLabel("Songs are paired with the other recordings by title. A long recording that is not split can be split and "
                      "named here by matching it with one that has titles. Found names are suggestions: check them, then press OK.")
        note.setWordWrap(True)
        lay.addWidget(note)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Title", "Starts", "Ends"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        lay.addWidget(self.table, 1)
        row = QHBoxLayout()
        find = QPushButton("Find names by matching")
        find.setEnabled(can_match)
        find.setToolTip("" if can_match else "Needs another recording in this project whose songs have titles.")
        find.clicked.connect(self.find_names)
        add, drop = QPushButton("Add a song"), QPushButton("Remove the selected song")
        add.clicked.connect(lambda: self._row({"title": "", "from": 0.0, "to": 0.0}))
        drop.clicked.connect(lambda: self.table.removeRow(self.table.currentRow()))
        for b in (find, add, drop):
            row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)
        self.message = QLabel("")
        self.message.setWordWrap(True)
        lay.addWidget(self.message)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)
        self.resize(720, 560)
        self.set_songs(songs)

    def set_songs(self, songs, note=""):
        self.table.setRowCount(0)
        for s in songs:
            self._row(s)
        self.message.setText(note)

    def _row(self, s):
        r = self.table.rowCount()
        self.table.insertRow(r)
        title = QTableWidgetItem(s["title"])
        if s.get("suggested"):
            title.setToolTip("Suggested by matching. Check it.")
        title.setData(Qt.ItemDataRole.UserRole, (s["from"], s["to"]))
        self.table.setItem(r, 0, title)
        self.table.setItem(r, 1, QTableWidgetItem(clock(s["from"])))
        self.table.setItem(r, 2, QTableWidgetItem(clock(s["to"])))

    def songs(self):
        """Rows with a title and a length. A time nobody retyped keeps its exact value."""
        out = []
        for r in range(self.table.rowCount()):
            title = self.table.item(r, 0)
            exact = title.data(Qt.ItemDataRole.UserRole) or (None, None)
            times = []
            for c, known in ((1, exact[0]), (2, exact[1])):
                text = self.table.item(r, c).text()
                times.append(known if known is not None and text == clock(known) else parse_time.seconds(text))
            if title.text().strip() and None not in times and times[1] > times[0]:
                out.append({"title": title.text().strip(), "from": times[0], "to": times[1]})
        return sorted(out, key=lambda s: s["from"])
