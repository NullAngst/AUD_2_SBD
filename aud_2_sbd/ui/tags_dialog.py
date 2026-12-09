"""Tags and info file fields."""
from PyQt6.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QFormLayout, QLineEdit, QPlainTextEdit,
                             QVBoxLayout)

FIELDS = (("artist", "Artist"), ("album", "Album / event"), ("date", "Date"), ("venue", "Venue"),
          ("location", "City, state/country"), ("source", "Source"), ("lineage", "Lineage"),
          ("taper", "Taper"), ("transfer", "Transfer"))


class TagsDialog(QDialog):
    def __init__(self, project, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Tags and info file")
        lay = QVBoxLayout(self)
        form = QFormLayout()
        tags = project.get("tags", {})
        self.edits = {}
        for key, label in FIELDS:
            e = QLineEdit(tags.get(key, ""))
            form.addRow(label, e)
            self.edits[key] = e
        self.edits["lineage"].setPlaceholderText("e.g. AUD master cassette > deck > capture > FLAC")
        self.notes = QPlainTextEdit(tags.get("notes", ""))
        self.notes.setPlaceholderText("Notes paragraph for the info file")
        form.addRow("Notes", self.notes)
        lay.addLayout(form)
        info = project.get("info", {})
        self.auto_lineage = QCheckBox("Add the source and lineage line to Notes")
        self.auto_lineage.setChecked(info.get("auto_lineage", True))
        self.auto_stages = QCheckBox("Add a summary of the stages used to Notes")
        self.auto_stages.setChecked(info.get("auto_stages", True))
        lay.addWidget(self.auto_lineage)
        lay.addWidget(self.auto_stages)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)
        self.resize(520, 520)

    def apply_to(self, project):
        project["tags"] = {k: e.text().strip() for k, e in self.edits.items()}
        project["tags"]["notes"] = self.notes.toPlainText().strip()
        project["info"] = {"auto_lineage": self.auto_lineage.isChecked(), "auto_stages": self.auto_stages.isChecked()}
