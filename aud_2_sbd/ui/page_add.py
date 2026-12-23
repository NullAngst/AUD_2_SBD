"""Step 1, Add audio: name the project, drop the files of each recording, say what each one is.

A show on two CDs or a video in parts is one recording: its files go in together, in order.
Another recording of the same show (a soundboard, a video, another taper) is a second card, and
Line up then lines them up and blends them. A recording of a different show can go in too: then the
project is put together song by song. Recording 1 is in front.

With a project open, the cards show its recordings: what was measured on them, what they are called in
the report, repairs, song lists, and "Add more files" for the next disc.
"""
from pathlib import Path

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout, QFrame, QHBoxLayout,
                             QLabel, QLineEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget)

from aud_2_sbd import constants
from aud_2_sbd.core import date_check, import_files, presets, recording_card, source_report, stage_registry

SHOWS = (("the same show as Recording 1", False), ("a different show", True))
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


def kind_box(text=""):
    """The type of a recording: suggestions, and free text for anything else."""
    box = QComboBox()
    box.setEditable(True)
    box.addItems(constants.SOURCE_LABELS)
    box.setCurrentText(text or constants.SOURCE_LABELS[0])
    box.setToolTip("Pick one or type your own. The report prints it as you typed it.")
    return box


class RecordingCard(QFrame):
    remove = pyqtSignal(object)
    add_disc = pyqtSignal(int)
    edited = pyqtSignal(int, str, object)        # source id, key, value (open project only)
    repairs = pyqtSignal(int)
    songs = pyqtSignal(int)
    pitch = pyqtSignal(int)

    def __init__(self, number, source=None, others=None, lead=None, parent=None):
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
            self._open_card(lay, number, source, others or [], lead)
            return
        form = QFormLayout()
        self.kind = kind_box()
        form.addRow("What is it?", self.kind)
        self.show_box = QComboBox()
        for label, value in SHOWS:
            self.show_box.addItem(label, value)
        self.show_box.setToolTip("A different show is matched song by song and goes under or around Recording 1's songs.")
        if number > 1:
            form.addRow("It is from", self.show_box)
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

    def _open_card(self, lay, number, src, others, lead):
        """A recording of an open project: what was measured, and everything that can be said about it."""
        files = src.get("files") or []
        secs = sum(f.get("duration") or 0 for f in files)
        self.summary.setText(f"{len(files)} file{'s' if len(files) != 1 else ''}, {secs / 60:.0f} min")
        lines = [recording_card.summary(src, others).capitalize()]
        c = src.get("card") or {}
        if c:
            lines[0] += (f". {c['lufs']:g} LUFS" if c.get("lufs") is not None else "") + \
                f", true peak {c['true_peak_db']:g} dB, crest {c['crest_db']:g} dB, loudness range {c['lra']:g} LU, width {c['width']:.2f}"
        clips = src.get("clips") or {}
        if clips.get("samples"):
            much = clips["samples"] > constants.CLIP_WARN_SAMPLES
            lines.append(f"{'Clipped: ' if much else ''}{clips['samples']} samples in {clips['runs']} flat tops, the longest {clips['longest']}.")
        if (src.get("pilot") or {}).get("found"):
            lines.append(f"A steady 19 kHz tone, {src['pilot']['db']:.0f} dB over its surroundings: this is an in-ear feed or an FM broadcast. "
                         f"It is filtered out.")
        lossy = source_report.lossy_text(files)
        if lossy:
            lines.append(f"Lossy source: {lossy}.")
        if number == 1 and recording_card.warning(src):
            lines.append(recording_card.warning(src))
        if lead == src["id"] and number > 1:
            lines.append("By its condition this one would do better in front.")
        measured = QLabel("\n".join(x for x in lines if x))
        measured.setWordWrap(True)
        lay.addWidget(measured)
        form = QFormLayout()
        self.kind = kind_box(src.get("label") or src.get("type"))
        self.kind.activated.connect(lambda _: self.edited.emit(src["id"], "label", self.kind.currentText()))
        self.kind.lineEdit().editingFinished.connect(lambda: self.edited.emit(src["id"], "label", self.kind.currentText()))
        form.addRow("What is it?", self.kind)
        note = QLineEdit(src.get("note") or "")
        note.setPlaceholderText("anything the report should say about it")
        note.editingFinished.connect(lambda: self.edited.emit(src["id"], "note", note.text().strip()))
        form.addRow("Note", note)
        row = QHBoxLayout()
        date = QLineEdit(src.get("show_date") or "")
        date.setPlaceholderText("1999-07-04, if it differs from the project's")
        date.editingFinished.connect(lambda: self.edited.emit(src["id"], "show_date", date.text().strip()))
        row.addWidget(date)
        if number > 1:
            show = QComboBox()
            for label, value in SHOWS:
                show.addItem(label, value)
            show.setCurrentIndex(1 if src.get("other_show") else 0)
            show.activated.connect(lambda _: self.edited.emit(src["id"], "other_show", bool(show.currentData())))
            row.addWidget(show)
        form.addRow("Show date", row)
        lay.addLayout(form)
        row = QHBoxLayout()
        declip = QCheckBox("Redraw clipped peaks")
        declip.setChecked(bool(stage_registry.values(src.get("repair"), stage_registry.by_id("declip")).get("enabled")))
        declip.setToolTip("Draws a rounded top where the wave was cut off. An estimate, not a recovery.")
        declip.toggled.connect(lambda on: self.edited.emit(src["id"], "declip", on))
        row.addWidget(declip)
        if (src.get("pilot") or {}).get("found"):
            pilot = QCheckBox("Filter the 19 kHz tone")
            pilot.setChecked(bool(stage_registry.values(src.get("repair"), stage_registry.by_id("pilot")).get("enabled")))
            pilot.toggled.connect(lambda on: self.edited.emit(src["id"], "pilot_filter", on))
            row.addWidget(pilot)
        done = QCheckBox("Already a finished release")
        done.setChecked(bool(src.get("finished")))
        done.setToolTip("Somebody mastered it already: the release EQ stays off when every recording is.")
        done.toggled.connect(lambda on: self.edited.emit(src["id"], "finished", on))
        row.addWidget(done)
        row.addStretch(1)
        row.addWidget(QLabel("Weight as a layer"))
        weight = QDoubleSpinBox()
        weight.setRange(0.05, 1.5)
        weight.setSingleStep(0.05)
        weight.setKeyboardTracking(False)
        own = src.get("layer_weight")
        weight.setValue(own if own is not None else recording_card.weight(src, others))
        weight.setToolTip("How much it is preferred as a layer when several shows have a song. Starts from its condition.")
        weight.valueChanged.connect(lambda v: self.edited.emit(src["id"], "layer_weight", round(v, 2)))
        row.addWidget(weight)
        lay.addLayout(row)
        row = QHBoxLayout()
        for text, signal in (("Add more files (next disc)", self.add_disc), ("Repairs", self.repairs), ("Songs", self.songs),
                             ("Pitch per file", self.pitch)):
            if signal is self.pitch and number == 1:
                continue
            b = QPushButton(text)
            b.clicked.connect(lambda _=False, s=signal: s.emit(src["id"]))
            row.addWidget(b)
        row.addStretch(1)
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
            self.kind.setCurrentText("Video")

    def _choose(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Choose the files of this recording")
        if paths:
            self.add_paths(paths)

    def _choose_folder(self):
        path = QFileDialog.getExistingDirectory(self, "Choose a folder with this recording")
        if path:
            self.add_paths([path])

    def values(self):
        return {"paths": list(self.paths), "label": self.kind.currentText().strip(), "preset": self.medium.currentData(),
                "mode": self.layout_box.currentData(), "other_show": bool(self.show_box.currentData())}


class AddPage(QWidget):
    start = pyqtSignal(str, list)          # project name, recordings
    add_disc = pyqtSignal(int)             # source id
    add_recording = pyqtSignal()           # to an open project
    edited = pyqtSignal(int, str, object)  # source id, key, value
    repairs = pyqtSignal(int)
    songs = pyqtSignal(int)
    pitch = pyqtSignal(int)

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
        self.warnings = QLabel("")
        self.warnings.setWordWrap(True)
        self.warnings.setStyleSheet("font-weight: 600;")
        lay.addWidget(self.warnings)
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
        side = QLabel("More than one recording? Add a soundboard, a video or another taper's recording and Line up "
                      "lines them up and blends them. Songs from a different show can go under or around this one.")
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
        self.warnings.setVisible(False)
        self.name.clear()
        self._add_card()

    def show_project(self, project):
        self.open_project = True
        self._clear()
        self.heading.setText(f"Recordings in {project['name']}")
        for w in (self.name, self.name_label, self.intro):
            w.setVisible(False)
        found = date_check.warnings(project)
        self.warnings.setText("\n".join(found))
        self.warnings.setVisible(bool(found))
        sources = project["sources"]
        lead = recording_card.suggested_lead(sources) if len(sources) > 1 else None
        for i, src in enumerate(sources, start=1):
            card = RecordingCard(i, src, [o["card"] for o in sources if o is not src and o.get("card")], lead)
            for name in ("add_disc", "edited", "repairs", "songs", "pitch"):
                getattr(card, name).connect(getattr(self, name))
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
