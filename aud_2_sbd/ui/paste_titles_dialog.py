"""Paste track list: one title per line, in order. Numbers, dots and times at the start or end of
a line are dropped ("01. Song - 4:12" becomes "Song")."""
import re

from PyQt6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QPlainTextEdit, QVBoxLayout

LEAD = re.compile(r"^\s*(d\d+)?\s*(t?\d{1,3})?[\s.):_-]*", re.IGNORECASE)
TRAIL = re.compile(r"[\s\-(\[]*\d{1,2}:\d{2}(:\d{2})?[)\]]?\s*$")


def clean_titles(text):
    out = []
    for line in text.splitlines():
        t = TRAIL.sub("", LEAD.sub("", line, count=1)).strip()
        if t:
            out.append(t)
    return out


class PasteTitlesDialog(QDialog):
    def __init__(self, count, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Paste track list")
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(f"One title per line, in order. There are {count} tracks now; extra lines are ignored."))
        self.edit = QPlainTextEdit()
        self.edit.setPlaceholderText("01. First song 4:12\n02. Second song 3:30")
        lay.addWidget(self.edit, 1)
        b = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        b.accepted.connect(self.accept)
        b.rejected.connect(self.reject)
        lay.addWidget(b)
        self.resize(520, 480)

    def titles(self):
        return clean_titles(self.edit.toPlainText())
