"""Multi-file import: confirm the order (natural sort, drag to reorder), then join or keep as tracks."""
from pathlib import Path

from PyQt6.QtWidgets import (QAbstractItemView, QDialog, QDialogButtonBox, QLabel, QListWidget, QRadioButton,
                             QVBoxLayout)

from aud_2_sbd.core import import_files


class ImportDialog(QDialog):
    def __init__(self, paths, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Import multiple files")
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("Order (drag to reorder):"))
        self.list = QListWidget()
        self.list.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        for p in import_files.natural_sort(paths):
            self.list.addItem(str(p))
        lay.addWidget(self.list)
        self.join = QRadioButton("Line them up and join them into one recording (tape sides, sets)")
        self.tracks = QRadioButton("Keep them as individual tracks")
        self.join.setChecked(True)
        lay.addWidget(self.join)
        lay.addWidget(self.tracks)
        note = QLabel("Joined files are butted together exactly as recorded: no crossfade, no trimming.")
        note.setWordWrap(True)
        lay.addWidget(note)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)
        self.resize(600, 400)

    def values(self):
        return {"paths": [Path(self.list.item(i).text()) for i in range(self.list.count())],
                "mode": "join" if self.join.isChecked() else "tracks"}
