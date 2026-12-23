"""How one recording's timing runs against the timeline over the whole show.

The line is the measured offset with the overall straight line taken out and each edit's jump
taken out too, so it shows the speed's wander alone on its own scale: slow curves mean the speed
wandered, flat means steady. Edits and join losses are dashed lines labeled with how much of
the show they lose. Crowd between songs is shaded: nothing there can match, so nothing is drawn."""
import numpy as np
from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtGui import QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QWidget

from aud_2_sbd.ui import themes
from aud_2_sbd.ui.time_text import clock


class DriftView(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(170)
        self.drift = {}
        self.dark = False

    def set_drift(self, drift):
        self.drift = drift or {}
        self.update()

    def _series(self):
        """[(timeline s, offset s)] per segment with the jumps between segments removed."""
        t = self.drift.get("map_t") or []
        u = self.drift.get("map_u") or []
        segs, cur = [], []
        for a, b in zip(t, u):
            if a is None:
                if len(cur) > 1:
                    segs.append(np.array(cur, dtype=float))
                cur = []
            else:
                cur.append((b, b - a))
        if len(cur) > 1:
            segs.append(np.array(cur, dtype=float))
        if not segs:
            return None, None
        shift = 0.0
        for k in range(1, len(segs)):
            prev, this = segs[k - 1], segs[k]
            n = min(len(prev), 20)
            slope = np.polyfit(prev[-n:, 0], prev[-n:, 1], 1)[0] if n > 2 else 0.0
            expect = prev[-1, 1] + slope * (this[0, 0] - prev[-1, 0])
            shift = expect - this[0, 1]
            this[:, 1] += shift
        allp = np.vstack(segs)
        slope, icept = np.polyfit(allp[:, 0], allp[:, 1], 1)
        out = []
        for sg in segs:
            out += [(x, y - (slope * x + icept)) for x, y in sg] + [None]
        return out, allp

    def paintEvent(self, _):
        c = themes.colors(self.dark)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        p.fillRect(self.rect(), c["bg"])
        series, good = self._series()
        if series is None:
            p.setPen(QPen(c["text"]))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Line up to see how this recording's timing runs.")
            p.end()
            return
        u0, u1 = good[:, 0].min(), good[:, 0].max()
        crowd = self.drift.get("crowd") or []
        vals = [s[1] for s in series if s and not any(a <= s[0] <= b for a, b in crowd)] or [0.0]
        lim = max(0.01, float(np.percentile(np.abs(vals), 99)) * 1.2)

        def X(u):
            return 10 + (u - u0) / max(u1 - u0, 1e-6) * (w - 20)

        def Y(v):
            return h / 2 - max(-lim, min(lim, v)) / lim * (h / 2 - 16)

        for a, b in self.drift.get("crowd") or []:
            if b > u0 and a < u1:
                xa, xb = X(max(a, u0)), X(min(b, u1))
                p.fillRect(int(xa), 0, max(int(xb - xa), 1), h, c["grid"])
        p.setPen(QPen(c["grid"], 1))
        p.drawLine(0, int(h / 2), w, int(h / 2))
        p.setPen(QPen(c["text"]))
        unit = (lim * 1000, "ms") if lim < 1 else (lim, "s")
        p.drawText(4, 12, f"+{unit[0]:.0f} {unit[1]}")
        p.drawText(4, h - 4, f"-{unit[0]:.0f} {unit[1]}")
        p.drawText(w - 70, h - 4, clock(u1))
        pen = QPen(c["clip"], 1, Qt.PenStyle.DashLine)
        last_x, row = -999, 0
        for e in sorted(self.drift.get("edits", []), key=lambda e: e.get("timeline_s") or 0):
            if e.get("timeline_s") is not None:
                p.setPen(pen)
                x = X(e["timeline_s"])
                p.drawLine(int(x), 0, int(x), h)
                miss = e.get("missing_s", 0.0)
                row = row + 1 if x - last_x < 70 else 0          # close labels step down instead of overlapping
                last_x = x
                p.drawText(int(x) + 3, 24 + 14 * (row % 3), f"-{miss:.1f} s" if miss >= 1 else f"-{miss * 1000:.0f} ms")
        path, start = QPainterPath(), True
        for s in series:
            if s is None or any(a <= s[0] <= b for a, b in self.drift.get("crowd") or []):
                start = True
                continue
            pt = QPointF(X(s[0]), Y(s[1]))
            if start:
                path.moveTo(pt)
                start = False
            else:
                path.lineTo(pt)
        p.setPen(QPen(c["wave"], 2))
        p.drawPath(path)
        p.end()
