"""Repairs to one recording's files (core/track_edit.py): split, join, cut a stretch, trim the end.

A list of what is done, with a way to add one and to take any of them back. Times are typed in the
recording's own time as it was imported; Tracks fills them in from the selection on the waveform.
"""
from PyQt6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                             QPushButton, QVBoxLayout)

from aud_2_sbd import constants
from aud_2_sbd.core import track_edit
from aud_2_sbd.ui import parse_time
from aud_2_sbd.ui.time_text import clock

KINDS = (("Cut a stretch, with a fade before it", "cut"), ("Split a file here", "split"), ("Join two files here", "join"))


class RepairsDialog(QDialog):
    def __init__(self, src, sr, quietest=None, start=None, end=None, parent=None):
        """quietest(from s, to s) -> s finds the quietest spot between two times, for splitting."""
        super().__init__(parent)
        self.src, self.sr, self.quietest = src, sr, quietest
        self.changed = False
        self.setWindowTitle(f"Repairs to Recording {src['id']}")
        lay = QVBoxLayout(self)
        note = QLabel("For files that arrived badly cut. The files themselves are never touched, and every repair can be "
                      "taken back. Times are in this recording as it was imported.")
        note.setWordWrap(True)
        lay.addWidget(note)
        self.list = QListWidget()
        lay.addWidget(self.list, 1)
        back = QPushButton("Take the selected repair back")
        back.clicked.connect(self._remove)
        lay.addWidget(back)
        row = QHBoxLayout()
        self.kind = QComboBox()
        for label, value in KINDS:
            self.kind.addItem(label, value)
        self.kind.currentIndexChanged.connect(self._kind_changed)
        row.addWidget(self.kind)
        self.start = QLineEdit(clock(start) if start is not None else "")
        self.start.setPlaceholderText("from, like 1:02:15")
        self.end = QLineEdit(clock(end) if end is not None else "")
        self.end.setPlaceholderText("to (blank: the end)")
        row.addWidget(self.start)
        row.addWidget(self.end)
        add = QPushButton("Add")
        add.clicked.connect(self._add)
        row.addWidget(add)
        lay.addLayout(row)
        self.message = QLabel("")
        self.message.setWordWrap(True)
        lay.addWidget(self.message)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.accept)
        lay.addWidget(buttons)
        self.resize(640, 420)
        self._kind_changed()
        self._fill()

    def _total(self):
        return sum(f["frames"] for f in self.src["files"]) / self.sr

    def _fill(self):
        self.list.clear()
        self.list.addItems(track_edit.report_lines(self.src, self.sr) or ["No repairs."])
        n = len(track_edit.pieces(self.src, self.sr))
        self.message.setText(f"{n} file{'s' if n != 1 else ''} after repairs.")

    def _kind_changed(self):
        kind = self.kind.currentData()
        self.end.setEnabled(kind != "join")
        self.end.setPlaceholderText({"cut": "to (blank: the end)", "split": "or: quietest up to here"}.get(kind, ""))

    def _add(self):
        kind = self.kind.currentData()
        a = parse_time.seconds(self.start.text())
        b = parse_time.seconds(self.end.text()) if self.end.text().strip() else None
        if a is None or a > self._total():
            self.message.setText("Type a time inside the recording, like 12:30.")
            return
        if kind == "cut":
            b = self._total() if b is None else min(b, self._total())
            if b <= a:
                self.message.setText("The end has to come after the start.")
                return
            edit = {"kind": "cut", "start": a, "end": b, "fade_s": min(constants.EDIT_FADE_S, max(a, 0.01))}
        elif kind == "split":
            edit = {"kind": "split", "at": self.quietest(a, b) if b is not None and b > a and self.quietest else a}
        else:
            edit = {"kind": "join", "at": a}
        track_edit.add(self.src, edit, self.sr)
        self.changed = True
        self._fill()

    def _remove(self):
        i = self.list.currentRow()
        if 0 <= i < len(track_edit.edits(self.src)):
            track_edit.remove(self.src, i)
            self.changed = True
            self._fill()
