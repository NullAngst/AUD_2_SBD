"""Drift graph: offset against time for one source, dots colored by confidence, the smoothed line,
and jumps (cuts, splices) marked."""
from PyQt6.QtCore import QPointF
from PyQt6.QtGui import QColor, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QWidget

from aud_2_sbd.ui import themes


class DriftGraph(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(160)
        self.drift = {}
        self.dark = False

    def set_drift(self, drift):
        self.drift = drift or {}
        self.update()

    def paintEvent(self, e):
        c = themes.colors(self.dark)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), c["bg"])
        times = self.drift.get("times") or []
        if not times:
            p.setPen(QPen(c["text"]))
            p.drawText(10, 20, "Run Track drift to see the offset over time.")
            p.end()
            return
        offs = self.drift.get("offsets_ms", [])
        scores = self.drift.get("scores", [])
        t0, t1 = min(times), max(times) or 1
        lim = max(10.0, max(abs(v) for v in offs) if offs else 10.0)
        lim = min(lim, 60.0)
        w, h = self.width(), self.height()

        def X(t):
            return (t - t0) / max(t1 - t0, 1e-6) * (w - 20) + 10

        def Y(ms):
            return h / 2 - ms / lim * (h / 2 - 12)

        p.setPen(QPen(c["grid"], 1))
        p.drawLine(0, int(Y(0)), w, int(Y(0)))
        p.setPen(QPen(c["text"]))
        p.drawText(4, 12, f"+{lim:.0f} ms")
        p.drawText(4, h - 4, f"-{lim:.0f} ms")
        for t, o, s in zip(times, offs, scores):
            q = max(0.0, min(1.0, s))
            col = QColor(c["wave"]) if q > 0.3 else QColor(c["orig"])
            col.setAlphaF(0.25 + 0.75 * q)
            p.setPen(QPen(col, 3))
            p.drawPoint(QPointF(X(t), Y(max(-lim, min(lim, o)))))
        st, so = self.drift.get("smooth_times") or [], self.drift.get("smooth_ms") or []
        if st:
            path = QPainterPath()
            path.moveTo(QPointF(X(st[0]), Y(so[0])))
            for t, o in zip(st[1:], so[1:]):
                path.lineTo(QPointF(X(t), Y(o)))
            p.setPen(QPen(c["playhead"], 1.6))
            p.drawPath(path)
        p.setPen(QPen(c["marker"], 1))
        for j in self.drift.get("jumps_s", []):
            p.drawLine(int(X(j)), 0, int(X(j)), h)
        p.end()
