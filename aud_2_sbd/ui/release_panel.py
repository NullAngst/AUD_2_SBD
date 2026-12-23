"""Export's Release box: the tags a release has beyond the show's own, artwork, and free tags."""
from pathlib import Path

from PyQt6.QtWidgets import (QCheckBox, QFileDialog, QFormLayout, QGridLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
                             QPlainTextEdit, QPushButton, QVBoxLayout)

from aud_2_sbd.core import replay_gain
from aud_2_sbd.ui.track_details_dialog import pairs_text, parse_pairs

FIELDS = (("albumartist", "Album artist"), ("label", "Label"), ("catalognumber", "Catalogue number"), ("genre", "Genre"),
          ("releasedate", "Release date"), ("originaldate", "Original date"), ("tour", "Tour"), ("support", "Support act"),
          ("occasion", "Occasion"), ("media", "Media"), ("releasetype", "Release type"), ("releasestatus", "Release status"))
PICTURES = "Pictures (*.jpg *.jpeg *.png *.webp *.tif *.tiff *.bmp);;All files (*)"


class ReleasePanel(QGroupBox):
    def __init__(self, project, parent=None):
        super().__init__("Release", parent)
        tags = project.get("tags") or {}
        lay = QVBoxLayout(self)
        grid = QGridLayout()
        self.edits = {}
        for k, (key, label) in enumerate(FIELDS):
            e = QLineEdit(str(tags.get(key) or ""))
            grid.addWidget(QLabel(label), (k // 4) * 2, k % 4)
            grid.addWidget(e, (k // 4) * 2 + 1, k % 4)
            self.edits[key] = e
        lay.addLayout(grid)
        form = QFormLayout()
        self.subtitles = QLineEdit(" | ".join(tags.get("disc_subtitles") or []))
        self.subtitles.setPlaceholderText("First disc's name | Second disc's name")
        form.addRow("Disc names", self.subtitles)
        art = project.get("artwork") or {}
        self.front, self.back = QLineEdit(art.get("front") or ""), QLineEdit(art.get("back") or "")
        self.front.setPlaceholderText("goes into every file, and beside them as folder.jpg")
        self.labels = QLineEdit(" | ".join(art.get("labels") or []))
        self.labels.setPlaceholderText("one picture per disc")
        self.extra = QLineEdit(" | ".join(art.get("extra") or []))
        self.extra.setPlaceholderText("a booklet, photos: copied into Artwork as they are")
        for label, edit, many in (("Front", self.front, False), ("Back", self.back, False), ("Disc labels", self.labels, True),
                                  ("More artwork", self.extra, True)):
            row = QHBoxLayout()
            row.addWidget(edit, 1)
            b = QPushButton("Choose")
            b.clicked.connect(lambda _=False, e=edit, m=many: self._choose(e, m))
            row.addWidget(b)
            form.addRow(label, row)
        self.pairs = QPlainTextEdit(pairs_text(project.get("extra_tags")))
        self.pairs.setPlaceholderText("KEY=value, one per line. {lead}, {layers}, {coverage} and {date} are filled in per track.")
        self.pairs.setMaximumHeight(80)
        form.addRow("More tags", self.pairs)
        lay.addLayout(form)
        row = QHBoxLayout()
        self.coverage = QCheckBox("Say in each comment which recordings play")
        self.coverage.setChecked(bool((project.get("info") or {}).get("coverage_comment")))
        self.coverage.setVisible(len(project["sources"]) > 1)
        self.gain = QCheckBox("ReplayGain (FLAC)")
        self.gain.setChecked(bool(project.get("replay_gain", True)))
        self.gain.setToolTip("" if replay_gain.available() else "metaflac was not found: the report will say it was skipped.")
        self.chapters = QCheckBox("Chapter list for a video description")
        self.chapters.setChecked(bool(project.get("chapters")))
        for w in (self.gain, self.chapters, self.coverage):
            row.addWidget(w)
        row.addStretch(1)
        lay.addLayout(row)

    def _choose(self, edit, many):
        start = str(Path(edit.text().split(" | ")[0]).parent) if edit.text() else ""
        if many:
            paths, _ = QFileDialog.getOpenFileNames(self, "Choose artwork", start, "All files (*)")
            if paths:
                edit.setText(" | ".join(paths))
        else:
            path, _ = QFileDialog.getOpenFileName(self, "Choose artwork", start, PICTURES)
            if path:
                edit.setText(path)

    def apply_to(self, project):
        def many(edit):
            return [p.strip() for p in edit.text().split("|") if p.strip()]
        tags = project.setdefault("tags", {})
        tags.update({k: e.text().strip() for k, e in self.edits.items()})
        tags["disc_subtitles"] = [p.strip() for p in self.subtitles.text().split("|")] if self.subtitles.text().strip() else []
        project["artwork"] = {"front": self.front.text().strip(), "back": self.back.text().strip(), "labels": many(self.labels),
                              "extra": many(self.extra)}
        project["extra_tags"] = parse_pairs(self.pairs.toPlainText())
        project["replay_gain"] = self.gain.isChecked()
        project["chapters"] = self.chapters.isChecked()
        project.setdefault("info", {})["coverage_comment"] = self.coverage.isChecked()
