"""Pitch per file: how far each file of a recording runs from Recording 1, and which corrections to take."""
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QDialog, QDialogButtonBox, QHeaderView, QLabel, QPushButton, QTableWidget, QTableWidgetItem,
                             QVBoxLayout)


class PitchDialog(QDialog):
    def __init__(self, src, names, rows, parent=None):
        """rows: core/pitch_offset.measure_files result, one per file."""
        super().__init__(parent)
        self.setWindowTitle(f"Pitch of Recording {src['id']}, file by file")
        lay = QVBoxLayout(self)
        note = QLabel("One tape can run at two speeds. Positive cents: the file runs fast (sharp) against Recording 1. Ticked files get "
                      "their correction, and the recording is lined up again.")
        note.setWordWrap(True)
        lay.addWidget(note)
        self.table = QTableWidget(len(rows), 4)
        self.table.setHorizontalHeaderLabels(["File", "Cents", "Match", "Note"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for r, (name, row) in enumerate(zip(names, rows)):
            first = QTableWidgetItem(name)
            first.setFlags(first.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            first.setCheckState(Qt.CheckState.Checked if row["flag"] == "ok" and abs(row["cents"]) >= 3 else Qt.CheckState.Unchecked)
            self.table.setItem(r, 0, first)
            self.table.setItem(r, 1, QTableWidgetItem(f"{row['cents']:+.1f}"))
            self.table.setItem(r, 2, QTableWidgetItem(f"{row['confidence']:.2f}"))
            how = "against Recording 1" if row["method"] == "pair" else "from its tuning, no matching music"
            self.table.setItem(r, 3, QTableWidgetItem(("check this one: far off its neighbours, weak match" if row["flag"] == "check" else how)))
        lay.addWidget(self.table, 1)
        every = QPushButton("Tick all")
        every.clicked.connect(lambda: [self.table.item(r, 0).setCheckState(Qt.CheckState.Checked) for r in range(self.table.rowCount())])
        lay.addWidget(every)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Apply | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Apply).clicked.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)
        self.resize(760, 520)

    def cents(self):
        """Cents per file to take out, 0 for the ones left alone."""
        out = []
        for r in range(self.table.rowCount()):
            try:
                value = float(self.table.item(r, 1).text().replace(",", "."))
            except ValueError:
                value = 0.0
            out.append(value if self.table.item(r, 0).checkState() == Qt.CheckState.Checked else 0.0)
        return out
