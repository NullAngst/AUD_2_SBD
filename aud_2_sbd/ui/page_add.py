"""Step 1, Add audio: name the project, drop the files of each recording, say what each one is.

A show on two CDs or a video in parts is one recording: its files go in together, in order.
Another recording of the same show (a soundboard, a video, another tape) is a second card, and
Line up then lines them up and blends them. Recording 1 is in front in the blend.

With a project open, the cards show its recordings, each with "Add more files" for the next disc.
"""
from pathlib import Path

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (QComboBox, QFileDialog, QFormLayout, QFrame, QHBoxLayout, QLabel, QLineEdit,
                             QPushButton, QScrollArea, QVBoxLayout, QWidget)

from aud_2_sbd import constants
from aud_2_sbd.core import import_files, presets

KINDS = (("Audience recording", "AUD"), ("Soundboard", "SBD"), ("Video", "Video"), ("Other", "Other"))
LAYOUTS = (("Parts of one long recording", "join"), ("Songs, one per file", "tracks"))


def media_in(paths):
    """Files from dropped or chosen paths; folders are searched (a DVD's VIDEO_TS included)."""
    out = []
    for p in map(Path, paths):
        if p.is_dir():
            out += [f for f in p.rglob("*") if f.is_file() and f.suffix.lower() in constants.MEDIA_EXTENSIONS]
        elif p.is_file():
            out.append(p)
    vob_menu = [f for f in out if f.suffix.lower() == ".vob" and f.stem.upper().endswith("_0")]
    return import_files.natural_sort([f for f in out if f not in vob_menu])


class RecordingCard(QFrame):
    remove = pyqtSignal(object)
    add_disc = pyqtSignal(int)

    def __init__(self, number, source=None, parent=None):
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.paths = []
        self.source = source
        lay = QVBoxLayout(self)
        head = QHBoxLayout()
        self.title = QLabel(f"<b>Recording {number}</b>" + ("  (in front)" if number == 1 else ""))
        head.addWidget(self.title)
        head.addStretch(1)
        self.summary = QLabel("No files yet")
        self.summary.setEnabled(False)
        head.addWidget(self.summary)
        lay.addLayout(head)
        if source is not None:
            kind = next((k for k, v in KINDS if v == source["type"]), source["type"])
            files = source.get("files") or []
            secs = sum(f.get("duration") or 0 for f in files)
            self.summary.setText(f"{kind}, {len(files)} file{'s' if len(files) != 1 else ''}, "
                                 f"{secs / 60:.0f} min")
            more = QPushButton("Add more files to this recording (next disc)")
            more.clicked.connect(lambda: self.add_disc.emit(source["id"]))
            lay.addWidget(more, 0, Qt.AlignmentFlag.AlignLeft)
            return
        form = QFormLayout()
        self.kind = QComboBox()
        for label, value in KINDS:
            self.kind.addItem(label, value)
        form.addRow("What is it?", self.kind)
        self.medium = QComboBox()
        self.medium.addItem("Not sure (start from nothing)", None)
        for name in presets.BUILT_IN:
            self.medium.addItem(name, name)
        self.medium.setToolTip("Sets a starting point for Clean up. Everything stays adjustable.")
        form.addRow("Recorded on", self.medium)
        self.layout_box = QComboBox()
        for label, value in LAYOUTS:
            self.layout_box.addItem(label, value)
        form.addRow("The files are", self.layout_box)
        lay.addLayout(form)
        self.files = QLabel("")
        self.files.setWordWrap(True)
        self.files.setEnabled(False)
        lay.addWidget(self.files)
        row = QHBoxLayout()
        choose = QPushButton("Choose files")
        choose.clicked.connect(self._choose)
        folder = QPushButton("Choose a folder")
        folder.clicked.connect(self._choose_folder)
        row.addWidget(choose)
        row.addWidget(folder)
        row.addStretch(1)
        if number > 1:
            drop = QPushButton("Remove this recording")
            drop.clicked.connect(lambda: self.remove.emit(self))
            row.addWidget(drop)
        lay.addLayout(row)

    def add_paths(self, paths):
        self.paths += [p for p in media_in(paths) if p not in self.paths]
        self.paths = import_files.natural_sort(self.paths)
        n = len(self.paths)
        self.summary.setText(f"{n} file{'s' if n != 1 else ''}" if n else "No files yet")
        names = [p.name for p in self.paths]
        self.files.setText(", ".join(names[:12]) + (f" and {n - 12} more" if n > 12 else ""))
        if n > 1 and all(import_files.disc_track_from_name(p.name)[1] for p in self.paths):
            self.layout_box.setCurrentIndex(1)          # d1t01-style names: songs, one per file
        if any(p.suffix.lower() in (".vob", ".mkv", ".mp4", ".mov", ".avi") for p in self.paths):
            self.kind.setCurrentIndex(2)

    def _choose(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Choose the files of this recording")
        if paths:
            self.add_paths(paths)

    def _choose_folder(self):
        path = QFileDialog.getExistingDirectory(self, "Choose a folder with this recording")
        if path:
            self.add_paths([path])

    def values(self):
        return {"paths": list(self.paths), "type": self.kind.currentData(), "preset": self.medium.currentData(),
                "mode": self.layout_box.currentData()}


class AddPage(QWidget):
    start = pyqtSignal(str, list)          # project name, recordings
    add_disc = pyqtSignal(int)             # source id
    add_recording = pyqtSignal()           # to an open project

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.heading = QLabel("Add your recording")
        self.heading.setStyleSheet("font-size: 20px; font-weight: 700;")
        lay.addWidget(self.heading)
        self.intro = QLabel("Drop the files of one recording here, or choose them. A show on two CDs or a video in "
                            "parts goes in as one recording, in order.")
        self.intro.setWordWrap(True)
        lay.addWidget(self.intro)
        name_row = QHBoxLayout()
        self.name_label = QLabel("Project name")
        self.name = QLineEdit()
        self.name.setPlaceholderText("Artist 1999-07-04 City")
        name_row.addWidget(self.name_label)
        name_row.addWidget(self.name, 1)
        lay.addLayout(name_row)
        body = QWidget()
        self.cards_lay = QVBoxLayout(body)
        self.cards_lay.setContentsMargins(0, 0, 0, 0)
        self.cards_lay.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidget(body)
        scroll.setWidgetResizable(True)
        lay.addWidget(scroll, 1)
        row = QHBoxLayout()
        side = QLabel("More than one recording of this show? Add a soundboard, a video or another tape and Line up "
                      "lines them up and blends them.")
        side.setWordWrap(True)
        side.setEnabled(False)
        row.addWidget(side, 1)
        self.another = QPushButton("Add another recording")
        self.another.setMinimumHeight(40)
        self.another.clicked.connect(self._another)
        row.addWidget(self.another)
        lay.addLayout(row)
        self.cards = []
        self.open_project = False
        self.new_project()

    # modes
    def new_project(self):
        self.open_project = False
        self._clear()
        self.heading.setText("Add your recording")
        for w in (self.name, self.name_label, self.intro):
            w.setVisible(True)
        self.name.clear()
        self._add_card()

    def show_project(self, project):
        self.open_project = True
        self._clear()
        self.heading.setText(f"Recordings in {project['name']}")
        for w in (self.name, self.name_label, self.intro):
            w.setVisible(False)
        for i, src in enumerate(project["sources"], start=1):
            card = RecordingCard(i, src)
            card.add_disc.connect(self.add_disc)
            self._insert(card)

    def _clear(self):
        for c in self.cards:
            c.setParent(None)
            c.deleteLater()
        self.cards = []

    def _insert(self, card):
        self.cards_lay.insertWidget(len(self.cards), card)
        self.cards.append(card)

    def _add_card(self):
        card = RecordingCard(len(self.cards) + 1)
        card.remove.connect(self._remove_card)
        self._insert(card)
        return card

    def _remove_card(self, card):
        self.cards.remove(card)
        card.setParent(None)
        card.deleteLater()

    def _another(self):
        if self.open_project:
            self.add_recording.emit()
        else:
            self._add_card()

    # dropping files: they go to the last card that has none yet, else the last card
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls() and not self.open_project:
            e.acceptProposedAction()

    def dropEvent(self, e):
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        target = next((c for c in self.cards if not c.paths), self.cards[-1] if self.cards else self._add_card())
        target.add_paths(paths)
        if not self.name.text().strip() and target.paths:
            self.name.setText(Path(paths[0]).stem if Path(paths[0]).is_dir() else target.paths[0].parent.name)

    def recordings(self):
        return [c.values() for c in self.cards if c.source is None and c.paths]

    def try_start(self):
        """Emit start if there is a name and at least one recording with files. Returns a problem or ''."""
        recs = self.recordings()
        if not recs:
            return "Add the files of at least one recording first."
        name = self.name.text().strip() or recs[0]["paths"][0].parent.name
        self.name.setText(name)
        self.start.emit(name, recs)
        return ""
