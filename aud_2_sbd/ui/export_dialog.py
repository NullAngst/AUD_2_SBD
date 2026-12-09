"""Export: output name, format, bit depth, sample rate, full show and/or splits, info file, adjusted sources."""
from PyQt6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLineEdit, QVBoxLayout)

from aud_2_sbd import constants


class ExportDialog(QDialog):
    def __init__(self, project, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Export")
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.name = QLineEdit(constants.DEFAULT_OUTPUT_NAME)
        form.addRow("Output name", self.name)
        self.fmt = QComboBox()
        self.fmt.addItems(constants.EXPORT_FORMATS)
        self.depth = QComboBox()
        self.fmt.currentTextChanged.connect(self._depths)
        self._depths("FLAC")
        form.addRow("Format", self.fmt)
        form.addRow("Bit depth", self.depth)
        self.rate = QComboBox()
        native = project.get("sample_rate", 48000)
        self.rate.addItem(f"Native ({native} Hz)", None)
        for r in (44100, 48000, 88200, 96000):
            if r != native:
                self.rate.addItem(f"{r} Hz", r)
        form.addRow("Sample rate", self.rate)
        lay.addLayout(form)
        self.full = QCheckBox("Full-show file")
        self.full.setChecked(True)
        self.splits = QCheckBox(f"Split files ({len(project.get('markers', []))} markers)")
        self.splits.setChecked(bool(project.get("splits_enabled")) and bool(project.get("markers")))
        self.splits.setEnabled(bool(project.get("markers")))
        self.info = QCheckBox("Info .txt from the release template")
        self.info.setChecked(True)
        self.adjusted = QCheckBox("Adjusted source files (matrix)")
        self.adjusted.setChecked(True)
        self.adjusted.setVisible(bool(project.get("matrix")))
        for w in (self.full, self.splits, self.info, self.adjusted):
            lay.addWidget(w)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def _depths(self, fmt):
        self.depth.clear()
        for d in (constants.FLAC_DEPTHS if fmt == "FLAC" else constants.WAV_DEPTHS):
            self.depth.addItem("32-bit float" if d == 32 else f"{d}-bit", d)
        self.depth.setCurrentIndex(self.depth.count() - 1 if fmt == "FLAC" else 1)

    def values(self):
        return {"name": self.name.text() or constants.DEFAULT_OUTPUT_NAME, "format": self.fmt.currentText(),
                "depth": self.depth.currentData(), "sample_rate": self.rate.currentData(),
                "full_show": self.full.isChecked(), "splits": self.splits.isChecked(),
                "write_info": self.info.isChecked(), "adjusted": self.adjusted.isChecked()}
