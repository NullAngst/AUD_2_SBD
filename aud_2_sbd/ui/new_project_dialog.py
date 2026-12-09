"""New project: a name, and whether to import one file or several."""
from PyQt6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit, QRadioButton,
                             QVBoxLayout)

from aud_2_sbd import constants
from aud_2_sbd.core import project_store


class NewProjectDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("New project")
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.name = QLineEdit()
        self.name.setPlaceholderText("e.g. 1991-09-14 Venue Name AUD")
        form.addRow("Project name", self.name)
        self.preset = QComboBox()
        self.preset.addItems(("None",) + constants.SOURCE_PRESETS)
        form.addRow("Source type preset", self.preset)
        lay.addLayout(form)
        self.single = QRadioButton("Import single file")
        self.multi = QRadioButton("Import multiple files")
        self.single.setChecked(True)
        lay.addWidget(self.single)
        lay.addWidget(self.multi)
        self.where = QLabel()
        lay.addWidget(self.where)
        self.name.textChanged.connect(self._where)
        self._where("")
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def _where(self, text):
        self.where.setText(f"Saved in {project_store.project_dir(text or 'Untitled')}")

    def values(self):
        return {"name": project_store.safe_name(self.name.text()), "preset": self.preset.currentText(),
                "multi": self.multi.isChecked()}
