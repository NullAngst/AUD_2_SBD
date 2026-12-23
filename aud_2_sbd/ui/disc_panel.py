"""Export's Discs box: whether the show is laid out as CDs, what goes on each, and a bar per disc against
the limit. Up and Down move a disc change by one track."""
from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import (QCheckBox, QComboBox, QGroupBox, QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout,
                             QWidget)

from aud_2_sbd import constants
from aud_2_sbd.core import disc_layout
from aud_2_sbd.jobs import export_job
from aud_2_sbd.ui.time_text import clock


class DiscPanel(QGroupBox):
    changed = pyqtSignal()

    def __init__(self, project, total_s, parent=None):
        super().__init__("Discs", parent)
        self.project, self.total_s = project, total_s
        d = export_job.disc_settings(project)
        self.breaks = d["breaks"]
        lay = QVBoxLayout(self)
        row = QHBoxLayout()
        self.on = QCheckBox("Lay out as CDs (44.1 kHz, 16-bit, a folder and a cue sheet per disc)")
        self.on.setChecked(bool(d["enabled"]) and bool(project.get("markers")))
        self.on.setEnabled(bool(project.get("markers")))
        self.on.toggled.connect(self._refresh)
        row.addWidget(self.on)
        row.addStretch(1)
        row.addWidget(QLabel("Disc size"))
        self.limit = QComboBox()
        self.limit.addItems(constants.CD_LIMITS_S)
        self.limit.setCurrentText(d["limit"])
        self.limit.currentTextChanged.connect(self._new_limit)
        row.addWidget(self.limit)
        lay.addLayout(row)
        self.discs = QWidget()
        self.discs_lay = QVBoxLayout(self.discs)
        self.discs_lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.discs)
        self.message = QLabel("")
        self.message.setWordWrap(True)
        lay.addWidget(self.message)
        row = QHBoxLayout()
        self.fades = QCheckBox(f"Fade out and in where a disc changes ({constants.DISC_FADE_OUT_S:g} s and {constants.DISC_FADE_IN_S:g} s)")
        self.fades.setChecked(bool(d["fades"]))
        self.images = QCheckBox("Also one file per disc, for burning from an image")
        self.images.setChecked(bool(d["images"]))
        row.addWidget(self.fades)
        row.addWidget(self.images)
        row.addStretch(1)
        lay.addLayout(row)
        self._refresh()

    def _new_limit(self, _):
        self.breaks = None
        self._refresh()

    def _layout(self):
        """(tracks, breaks) as they would be exported now, or a message why not."""
        tracks = export_job.disc_tracks(self.project, self.total_s)
        self.project["discs"] = self.values()
        return tracks, export_job.disc_breaks(self.project, tracks)

    def _refresh(self, *_):
        while self.discs_lay.count():
            w = self.discs_lay.takeAt(0).widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()
        self.fits = True
        for w in (self.discs, self.fades, self.images):
            w.setVisible(self.on.isChecked())
        self.message.setText("")
        if not self.on.isChecked():
            self.changed.emit()
            return
        limit = constants.CD_LIMITS_S[self.limit.currentText()]
        try:
            tracks, breaks = self._layout()
        except ValueError as e:
            self.message.setText(str(e))
            self.fits = False
            self.changed.emit()
            return
        for n, ((a, b), seconds) in enumerate(zip(disc_layout.groups(len(tracks), breaks), disc_layout.lengths(tracks, breaks)), start=1):
            row = QWidget()
            rl = QHBoxLayout(row)
            rl.setContentsMargins(0, 0, 0, 0)
            over = seconds > limit
            self.fits = self.fits and not over
            text = QLabel(f"<b>CD{n}</b>  {clock(seconds).split('.')[0]}, tracks {a + 1} to {b}: {tracks[a]['title']} ... {tracks[b - 1]['title']}")
            rl.addWidget(text, 1)
            bar = QProgressBar()
            bar.setRange(0, int(limit))
            bar.setValue(int(min(seconds, limit)))
            bar.setFormat("too long" if over else f"{100 * seconds / limit:.0f}%")
            bar.setMaximumWidth(220)
            if over:
                bar.setStyleSheet("QProgressBar::chunk { background: #d62828; }")
            rl.addWidget(bar)
            if n > 1:
                for label, step in (("Start earlier", -1), ("Start later", 1)):
                    button = QPushButton(label)
                    button.clicked.connect(lambda _=False, i=n - 2, s=step, now=breaks, count=len(tracks): self._move(now, i, s, count))
                    rl.addWidget(button)
            self.discs_lay.addWidget(row)
        self.message.setText("" if self.fits else "A disc is over its limit: move a disc change.")
        self.changed.emit()

    def _move(self, breaks, index, step, count):
        self.breaks = disc_layout.move(breaks, index, step, count)
        self._refresh()

    def values(self):
        return {"enabled": self.on.isChecked(), "limit": self.limit.currentText(), "breaks": self.breaks,
                "fades": self.fades.isChecked(), "images": self.images.isChecked()}
