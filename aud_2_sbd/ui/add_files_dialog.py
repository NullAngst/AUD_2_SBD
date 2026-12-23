"""Add files to an existing source: CD 2 of a set, a second reel or card. They go on after what is there."""
from pathlib import Path

from PyQt6.QtWidgets import (QAbstractItemView, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QListWidget,
                             QRadioButton, QSpinBox, QVBoxLayout)

from aud_2_sbd.core import import_files


class AddFilesDialog(QDialog):
    def __init__(self, paths, project, next_discs, parent=None):
        """next_discs: {source id: the disc number to suggest}"""
        super().__init__(parent)
        self.setWindowTitle("Add files")
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.source = QComboBox()
        for s in project["sources"]:
            self.source.addItem(f"Recording {s['id']} ({s['type']})", s["id"])
        self.source.setVisible(bool(project.get("matrix")))
        if project.get("matrix"):
            form.addRow("Add to", self.source)
        self.disc = QSpinBox()
        self.disc.setRange(1, 99)
        self.next_discs = next_discs
        self.disc.setValue(next_discs.get(1, 2))
        self.source.currentIndexChanged.connect(lambda: self.disc.setValue(self.next_discs.get(self.source.currentData(), 2)))
        form.addRow("These files are disc", self.disc)
        lay.addLayout(form)
        lay.addWidget(QLabel("Order (drag to reorder):"))
        self.list = QListWidget()
        self.list.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        for p in import_files.natural_sort(paths):
            self.list.addItem(str(p))
        lay.addWidget(self.list)
        self.join = QRadioButton("Join them into one recording")
        self.tracks = QRadioButton("Keep them as individual tracks (a split marker at each file)")
        (self.tracks if len(paths) > 1 else self.join).setChecked(True)
        lay.addWidget(self.join)
        lay.addWidget(self.tracks)
        note = QLabel("They go on right after the audio already in the project, with no gap and no crossfade. "
                      "Everything already placed keeps its position. A split marker goes at the start of the "
                      "new disc, and the info file and tags list it as its own disc.")
        note.setWordWrap(True)
        lay.addWidget(note)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)
        self.resize(620, 440)

    def values(self):
        return {"paths": [Path(self.list.item(i).text()) for i in range(self.list.count())],
                "mode": "join" if self.join.isChecked() else "tracks",
                "disc": self.disc.value(), "source_id": self.source.currentData() or 1}
