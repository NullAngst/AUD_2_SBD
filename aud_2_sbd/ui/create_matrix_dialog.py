"""Create Matrix: numbered source slots, each with its files and type. Source 1 is the master."""
from pathlib import Path

from PyQt6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFileDialog, QGroupBox, QHBoxLayout, QLabel,
                             QLineEdit, QMessageBox, QPushButton, QScrollArea, QVBoxLayout, QWidget)

from aud_2_sbd import constants
from aud_2_sbd.core import import_files, project_store


class Slot(QGroupBox):
    def __init__(self, number, parent=None):
        title = f"Source {number}" + (": master, every other source aligns to this one" if number == 1 else "")
        super().__init__(title, parent)
        lay = QVBoxLayout(self)
        row = QHBoxLayout()
        self.type = QComboBox()
        self.type.addItems(constants.SOURCE_TYPES)
        self.type.setCurrentText("SBD" if number == 1 else "AUD")
        pick = QPushButton("Select file(s)")
        pick.clicked.connect(self._pick)
        row.addWidget(QLabel("Type"))
        row.addWidget(self.type)
        row.addStretch(1)
        row.addWidget(pick)
        lay.addLayout(row)
        self.files_label = QLabel("No files")
        self.files_label.setWordWrap(True)
        lay.addWidget(self.files_label)
        self.paths = []

    def _pick(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Select file(s)")
        if paths:
            self.paths = [Path(p) for p in import_files.natural_sort(paths)]
            self.files_label.setText("\n".join(p.name for p in self.paths))


class CreateMatrixDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Create Matrix")
        lay = QVBoxLayout(self)
        self.name = QLineEdit()
        self.name.setPlaceholderText("Project name")
        lay.addWidget(self.name)
        lay.addWidget(QLabel("Line up one source at a time: Source 2 to Source 1 first, confirm it, then Source 3, "
                             "and so on. Files in a slot are placed one by one, so a video in parts or a show "
                             "split into tracks both work."))
        self.holder = QWidget()
        self.slots_lay = QVBoxLayout(self.holder)
        scroll = QScrollArea()
        scroll.setWidget(self.holder)
        scroll.setWidgetResizable(True)
        lay.addWidget(scroll, 1)
        add = QPushButton("Add source")
        add.clicked.connect(self.add_slot)
        lay.addWidget(add)
        self.slots = []
        self.add_slot()
        self.add_slot()
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._ok)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)
        self.resize(620, 560)

    def add_slot(self):
        slot = Slot(len(self.slots) + 1)
        self.slots.append(slot)
        self.slots_lay.addWidget(slot)

    def _ok(self):
        filled = [s for s in self.slots if s.paths]
        if len(filled) < 2 or not self.slots[0].paths:
            QMessageBox.warning(self, "Create Matrix", "Source 1 and at least one more source need files.")
            return
        types = [s.type.currentText() for s in filled]
        if types[0] != "SBD" and "SBD" in types[1:]:
            k = types.index("SBD")
            answer = QMessageBox.question(self, "Create Matrix",
                                          f"Source {k + 1} is an SBD. An SBD is usually the cleanest timing reference. "
                                          f"Swap it into Source 1?")
            if answer == QMessageBox.StandardButton.Yes:
                a, b = filled[0], filled[k]
                a.paths, b.paths = b.paths, a.paths
                ta, tb = a.type.currentText(), b.type.currentText()
                a.type.setCurrentText(tb)
                b.type.setCurrentText(ta)
        self.accept()

    def values(self):
        return {"name": project_store.safe_name(self.name.text()),
                "sources": [{"type": s.type.currentText(), "paths": s.paths} for s in self.slots if s.paths]}
