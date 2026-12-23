"""What goes into one track's tags beyond its title: a comment, whose song it is, tags of its own, and
the marks that decide how it is treated."""
from PyQt6.QtWidgets import QCheckBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit, QPlainTextEdit, QVBoxLayout


def parse_pairs(text):
    """{KEY: value} from KEY=value lines."""
    out = {}
    for line in text.splitlines():
        k, eq, v = line.partition("=")
        if eq and k.strip() and v.strip():
            out[k.strip()] = v.strip()
    return out


def pairs_text(pairs):
    return "\n".join(f"{k}={v}" for k, v in (pairs or {}).items())


class TrackDetailsDialog(QDialog):
    def __init__(self, title, marker, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Details of {title}")
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.comment = QLineEdit(marker.get("comment", ""))
        self.comment.setPlaceholderText("{lead}, {layers}, {coverage} and {date} are filled in at export")
        form.addRow("Comment", self.comment)
        self.artist = QLineEdit(marker.get("original_artist", ""))
        self.artist.setPlaceholderText("for a cover")
        form.addRow("Original artist", self.artist)
        self.working = QLineEdit(marker.get("working_title", ""))
        self.working.setPlaceholderText("what the song was called back then")
        form.addRow("Working title", self.working)
        self.tags = QPlainTextEdit(pairs_text(marker.get("tags")))
        self.tags.setPlaceholderText("KEY=value, one per line")
        self.tags.setMaximumHeight(110)
        form.addRow("More tags", self.tags)
        lay.addLayout(form)
        self.no_tone = QCheckBox("Leave this track out of the tone match")
        self.no_tone.setChecked(bool(marker.get("no_tone")))
        lay.addWidget(self.no_tone)
        hint = QLabel("Quiet and Break are in the track table.")
        hint.setEnabled(False)
        lay.addWidget(hint)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)
        self.resize(520, 380)

    def apply_to(self, marker):
        for key, value in (("comment", self.comment.text().strip()), ("original_artist", self.artist.text().strip()),
                           ("working_title", self.working.text().strip()), ("tags", parse_pairs(self.tags.toPlainText())),
                           ("no_tone", self.no_tone.isChecked())):
            if value:
                marker[key] = value
            else:
                marker.pop(key, None)
