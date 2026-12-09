"""Matrix lanes: one lane per source under the waveform, each file drawn where it was placed, with
sync pins. Drag a file left or right to correct a wrong placement."""
from PyQt6.QtCore import QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QPainter, QPen
from PyQt6.QtWidgets import QWidget

from aud_2_sbd.ui import themes

LANE_H = 22


class MatrixLanes(QWidget):
    file_dragged = pyqtSignal(int, int, float)     # source id, file index, new start seconds

    def __init__(self, parent=None):
        super().__init__(parent)
        self.sources = []          # [{"id", "type", "files": [(index, start, end, confident)], "pins": [s]}]
        self.duration = 1.0
        self.dark = False
        self._drag = None
        self.setVisible(False)

    def set_data(self, sources, duration):
        self.sources = sources
        self.duration = max(duration, 1.0)
        self.setFixedHeight(LANE_H * max(len(sources), 1) + 4)
        self.setVisible(bool(sources))
        self.update()

    def _x(self, t):
        return t / self.duration * self.width()

    def paintEvent(self, e):
        c = themes.colors(self.dark)
        p = QPainter(self)
        p.fillRect(self.rect(), c["bg"])
        for row, s in enumerate(self.sources):
            y = row * LANE_H + 2
            p.fillRect(QRectF(0, y, self.width(), LANE_H - 2), c["lane"])
            for idx, a, b, ok in s["files"]:
                col = c["file"] if ok else c["clip"]
                p.fillRect(QRectF(self._x(a), y + 2, max(self._x(b) - self._x(a), 2), LANE_H - 6), col)
            p.setPen(QPen(c["text"]))
            p.drawText(4, y + 15, f"S{s['id']} {s['type']}")
            p.setPen(QPen(c["pin"], 2))
            for t in s.get("pins", []):
                p.drawLine(int(self._x(t)), y, int(self._x(t)), y + LANE_H - 2)
        p.end()

    def mousePressEvent(self, e):
        row = int(e.position().y() // LANE_H)
        if row >= len(self.sources) or row == 0:
            return
        t = e.position().x() / max(self.width(), 1) * self.duration
        for idx, a, b, _ in self.sources[row]["files"]:
            if a <= t <= b:
                self._drag = (row, idx, a, e.position().x())
                return

    def mouseReleaseEvent(self, e):
        if self._drag is None:
            return
        row, idx, a, x0 = self._drag
        dt = (e.position().x() - x0) / max(self.width(), 1) * self.duration
        if abs(dt) > 0.01:
            self.file_dragged.emit(self.sources[row]["id"], idx, a + dt)
        self._drag = None
        self.setCursor(Qt.CursorShape.ArrowCursor)
