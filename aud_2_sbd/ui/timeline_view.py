"""The timeline: an overview strip, a ruler with split-marker flags, and one lane per source.

Zooms from the whole show down to single samples (Ctrl+wheel around the pointer, or the zoom
slider); the wheel and a plain drag scroll. Each lane is drawn through its time map, so a lined-up
source sits where it plays. Draws only: what a click means is decided by the main window.

Mouse:
- lane click: puts that lane's cursor there and seeks (lane_clicked)
- drag in a lane: scroll; Shift+drag: select a stretch (noise profile, missing range)
- drag a pin: move it (pin_moved)
- ruler: click seeks, drag sets the loop region, drag a flag moves that split marker
- overview: click or drag to move the view
"""
import math

import numpy as np
from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QWidget

from aud_2_sbd.core import run_map

HEADER_W = 150
OVERVIEW_H = 26
RULER_H = 22
GRAB_PX = 5
LANE_COLORS = ("#378ADD", "#1D9E75", "#D85A30", "#7F77DD", "#BA7517", "#D4537E")
PIN_COLOR = "#D85A30"
END_COLOR = "#7F77DD"
PLAYHEAD_COLOR = "#E24B4A"


class TimelineView(QWidget):
    lane_clicked = pyqtSignal(int, float, float)     # lane index, timeline s, source s (nan if outside)
    seek = pyqtSignal(float)
    loop_changed = pyqtSignal(object)                # (a, b) or None
    selection_changed = pyqtSignal(object)
    marker_moved = pyqtSignal(int, float)
    pin_moved = pyqtSignal(int, int, float)          # lane index, pin index, new source s
    view_changed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(220)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.lanes = []
        self.markers = []
        self.guidelines = []
        self.total = 1.0
        self.playhead = 0.0
        self.loop = None
        self.selection = None
        self.follow = True
        self.t0 = 0.0
        self.spp = 0.01                  # seconds per pixel
        self.overview_peaks = None       # (mins, maxs) of lane 0 over the whole show
        self._drag = None

    # data
    def set_lanes(self, lanes, total):
        """lanes: [{"name", "info": [str], "pyramid", "sr", "runs", "cursor", "pins": [(t, label, done)],
        "ends": [t], "trim": (a, b) or None, "active": bool}]"""
        fit = not self.lanes or abs(total - self.total) > 1.0
        self.lanes = lanes
        self.total = max(float(total), 1.0)
        self._overview()
        if fit:
            self.zoom_to_fit()
        self.update()

    def update_lane(self, index, **fields):
        if 0 <= index < len(self.lanes):
            self.lanes[index].update(fields)
            if index == 0 and ("runs" in fields or "pyramid" in fields):
                self._overview()
            self.update()

    def _overview(self):
        self.overview_peaks = None
        if not self.lanes or self.lanes[0].get("pyramid") is None:
            return
        lane = self.lanes[0]
        n = 1000
        v = np.linspace(0, self.total, n + 1)
        self.overview_peaks = self._lane_minmax(lane, v)

    # view
    def plot_width(self):
        return max(self.width() - HEADER_W, 10)

    def zoom_to_fit(self):
        self.spp = self.total / self.plot_width()
        self.t0 = 0.0
        self.view_changed.emit()
        self.update()

    def min_spp(self):
        sr = max((lane.get("sr") or 48000) for lane in self.lanes) if self.lanes else 48000
        return 1.0 / (sr * 16)           # 16 px per sample at the deepest zoom

    def zoom(self, factor, anchor_t=None):
        anchor_t = self.t0 + self.plot_width() * self.spp / 2 if anchor_t is None else anchor_t
        ax = (anchor_t - self.t0) / self.spp
        self.spp = min(max(self.spp * factor, self.min_spp()), self.total / self.plot_width() * 1.05)
        self.t0 = anchor_t - ax * self.spp
        self._clamp()
        self.view_changed.emit()
        self.update()

    def set_zoom_fraction(self, f):
        """0 = whole show, 1 = deepest zoom, on a log scale, around the middle of the view."""
        lo, hi = math.log(self.min_spp()), math.log(self.total / self.plot_width())
        target = math.exp(hi + (lo - hi) * f)
        self.zoom(target / self.spp)

    def zoom_fraction(self):
        lo, hi = math.log(self.min_spp()), math.log(self.total / self.plot_width())
        return 0.0 if hi == lo else (hi - math.log(self.spp)) / (hi - lo)

    def center_on(self, t):
        self.t0 = t - self.plot_width() * self.spp / 2
        self._clamp()
        self.view_changed.emit()
        self.update()

    def _clamp(self):
        span = self.plot_width() * self.spp
        self.t0 = min(max(self.t0, -span * 0.05), max(self.total - span * 0.95, 0.0))

    def zoom_label(self):
        ms = self.spp * 1000
        if self.lanes and self.spp * (self.lanes[0].get("sr") or 48000) < 1:
            px = 1 / (self.spp * (self.lanes[0].get("sr") or 48000))
            return f"1 sample = {px:.1f} px"
        if ms < 1:
            return f"1 px = {ms * 1000:.0f} us"
        if ms < 1000:
            return f"1 px = {ms:.1f} ms"
        return f"1 px = {ms / 1000:.1f} s"

    def set_playhead(self, t):
        self.playhead = t
        if self.follow:
            span = self.plot_width() * self.spp
            if t < self.t0 or t > self.t0 + span:
                self.t0 = t - span * 0.1
                self._clamp()
                self.view_changed.emit()
        self.update()

    def visible_range(self):
        return self.t0, self.t0 + self.plot_width() * self.spp

    # geometry
    def _x(self, t):
        return HEADER_W + (t - self.t0) / self.spp

    def _t(self, x):
        return self.t0 + (x - HEADER_W) * self.spp

    def _lane_rect(self, i):
        top = OVERVIEW_H + RULER_H
        h = (self.height() - top) / max(len(self.lanes), 1)
        return QRectF(0, top + i * h, self.width(), h)

    def _lane_at(self, y):
        for i in range(len(self.lanes)):
            r = self._lane_rect(i)
            if r.top() <= y < r.bottom():
                return i
        return None

    # drawing
    def paintEvent(self, _):
        p = QPainter(self)
        pal = self.palette()
        base, text = pal.base().color(), pal.text().color()
        mid = pal.mid().color()
        p.fillRect(self.rect(), base)
        self._paint_overview(p, text, mid)
        self._paint_ruler(p, text, mid)
        for i, lane in enumerate(self.lanes):
            self._paint_lane(p, i, lane, text, mid)
        self._paint_overlays(p, text)
        p.end()

    def _paint_overview(self, p, text, mid):
        r = QRectF(HEADER_W, 0, self.plot_width(), OVERVIEW_H)
        p.fillRect(r, pal_alt(self))
        if self.overview_peaks is not None:
            mins, maxs, valid = self.overview_peaks
            n = len(mins)
            p.setPen(QPen(mid, 1))
            for k in range(0, n, 1):
                if not valid[k]:
                    continue
                x = HEADER_W + k / n * self.plot_width()
                yc = OVERVIEW_H / 2
                p.drawLine(QPointF(x, yc - maxs[k] * yc * 0.9), QPointF(x, yc - mins[k] * yc * 0.9))
        a, b = self.visible_range()
        xa = HEADER_W + a / self.total * self.plot_width()
        xb = HEADER_W + b / self.total * self.plot_width()
        p.setPen(QPen(QColor("#EF9F27"), 1.5))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(QRectF(xa, 1, max(xb - xa, 2), OVERVIEW_H - 2))
        p.setPen(text)
        p.drawText(QRectF(6, 0, HEADER_W - 8, OVERVIEW_H), Qt.AlignmentFlag.AlignVCenter, "Whole show")

    def _paint_ruler(self, p, text, mid):
        top = OVERVIEW_H
        p.fillRect(QRectF(0, top, self.width(), RULER_H), pal_alt(self))
        p.setPen(QPen(mid, 1))
        p.drawLine(QPointF(0, top + RULER_H - 0.5), QPointF(self.width(), top + RULER_H - 0.5))
        step = _tick_step(self.spp * 110)
        a, b = self.visible_range()
        f = QFont(self.font())
        f.setPointSizeF(max(f.pointSizeF() - 1.5, 7))
        p.setFont(f)
        t = math.floor(a / step) * step
        while t <= b:
            x = self._x(t)
            if x >= HEADER_W:
                p.setPen(QPen(mid, 1))
                p.drawLine(QPointF(x, top + RULER_H - 6), QPointF(x, top + RULER_H))
                p.setPen(text)
                p.drawText(QPointF(x + 3, top + 12), _fmt_time(t, step))
            t += step
        if self.loop:
            xa, xb = self._x(self.loop[0]), self._x(self.loop[1])
            p.fillRect(QRectF(max(xa, HEADER_W), top, max(xb - max(xa, HEADER_W), 0), RULER_H), QColor(239, 159, 39, 90))
        for m in self.markers:
            x = self._x(m["t"])
            if x < HEADER_W or x > self.width():
                continue
            p.setPen(QPen(QColor(PIN_COLOR), 1.5))
            p.drawLine(QPointF(x, top), QPointF(x, top + RULER_H))
            label = f"{m.get('number') or ''} {m.get('title') or ''}".strip()
            p.setPen(text)
            p.drawText(QPointF(x + 3, top + RULER_H - 4), label[:28])
        p.setPen(text)
        p.drawText(QRectF(6, top, HEADER_W - 8, RULER_H), Qt.AlignmentFlag.AlignVCenter, self.zoom_label())
        p.setFont(self.font())

    def _paint_lane(self, p, i, lane, text, mid):
        r = self._lane_rect(i)
        color = QColor(lane.get("color") or LANE_COLORS[i % len(LANE_COLORS)])
        head = QRectF(0, r.top(), HEADER_W, r.height())
        p.fillRect(head, pal_alt(self))
        if lane.get("active"):
            p.fillRect(QRectF(0, r.top(), 3, r.height()), color)
        p.setPen(text)
        bold = QFont(self.font())
        bold.setBold(True)
        p.setFont(bold)
        p.drawText(QRectF(8, r.top() + 4, HEADER_W - 12, 18), Qt.AlignmentFlag.AlignLeft, lane.get("name", ""))
        p.setFont(self.font())
        for k, line in enumerate(lane.get("info", [])[:4]):
            p.drawText(QRectF(8, r.top() + 22 + k * 15, HEADER_W - 12, 15), Qt.AlignmentFlag.AlignLeft, line)
        p.setPen(QPen(mid, 1))
        p.drawLine(QPointF(0, r.bottom() - 0.5), QPointF(self.width(), r.bottom() - 0.5))
        p.drawLine(QPointF(HEADER_W - 0.5, r.top()), QPointF(HEADER_W - 0.5, r.bottom()))
        p.save()
        p.setClipRect(QRectF(HEADER_W, r.top(), self.plot_width(), r.height()))
        self._paint_trim(p, lane, r)
        self._paint_wave(p, lane, r, color)
        self._paint_lane_marks(p, lane, r, text)
        p.restore()

    def _paint_trim(self, p, lane, r):
        """Grey out what a trim leaves out: before the start and after the end."""
        trim = lane.get("trim")
        if not trim:
            return
        shade = QColor(128, 128, 128, 70)
        start, end = trim
        if start is not None:
            v = float(run_map.to_timeline(lane.get("runs"), np.array([start]))[0])
            if np.isfinite(v):
                x = self._x(v)
                p.fillRect(QRectF(HEADER_W, r.top(), max(x - HEADER_W, 0), r.height()), shade)
        if end is not None:
            v = float(run_map.to_timeline(lane.get("runs"), np.array([end]))[0])
            if np.isfinite(v):
                x = self._x(v)
                p.fillRect(QRectF(x, r.top(), max(self.width() - x, 0), r.height()), shade)

    def _lane_minmax(self, lane, v_edges):
        pyr, sr = lane.get("pyramid"), lane.get("sr") or 48000
        t = run_map.to_source(lane.get("runs"), v_edges)
        n = len(v_edges) - 1
        mins = np.zeros(n, np.float32)
        maxs = np.zeros(n, np.float32)
        valid = np.zeros(n, bool)
        if pyr is None:
            return mins, maxs, valid
        ok = np.isfinite(t)
        # contiguous stretches where both edges map, drawn one stretch at a time
        good = ok[:-1] & ok[1:]
        k = 0
        while k < n:
            if not good[k]:
                k += 1
                continue
            j = k
            while j < n and good[j]:
                j += 1
            lo, hi, vd = pyr.minmax(t[k:j + 1] * sr)
            mins[k:j], maxs[k:j], valid[k:j] = lo, hi, vd
            k = j
        return mins, maxs, valid

    def _paint_wave(self, p, lane, r, color):
        if lane.get("pyramid") is None:
            p.setPen(self.palette().text().color())
            p.drawText(r.adjusted(HEADER_W + 10, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter, lane.get("empty_text", "Loading..."))
            return
        w = int(self.plot_width())
        yc = r.center().y()
        amp = r.height() * 0.45
        sr = lane.get("sr") or 48000
        if self.spp * sr < 1.0:
            self._paint_samples(p, lane, r, color, yc, amp, sr)
            return
        v = self.t0 + np.arange(w + 1) * self.spp
        mins, maxs, valid = self._lane_minmax(lane, v)
        p.setPen(QPen(color, 1))
        for k in range(w):
            if valid[k]:
                x = HEADER_W + k + 0.5
                p.drawLine(QPointF(x, yc - maxs[k] * amp), QPointF(x, yc - min(mins[k], maxs[k] - 1 / amp) * amp))

    def _paint_samples(self, p, lane, r, color, yc, amp, sr):
        runs = lane.get("runs")
        a, b = self.visible_range()
        ts = run_map.to_source(runs, np.array([a, b]))
        if not np.all(np.isfinite(ts)):
            ts = np.array([a, b]) if runs is None else ts
            if not np.all(np.isfinite(ts)):
                return
        s0, s1 = int(math.floor(min(ts) * sr)) - 2, int(math.ceil(max(ts) * sr)) + 3
        start, x = lane["pyramid"].samples(s0, s1)
        if not len(x):
            return
        xs = self._x(run_map.to_timeline(runs, (start + np.arange(len(x))) / sr))
        path = QPainterPath()
        first = True
        for px, val in zip(xs, x):
            if not np.isfinite(px):
                first = True
                continue
            pt = QPointF(px, yc - val * amp)
            if first:
                path.moveTo(pt)
                first = False
            else:
                path.lineTo(pt)
        p.setPen(QPen(color, 1.3))
        p.drawPath(path)
        if len(xs) > 1 and np.nanmin(np.diff(xs)) > 6:
            p.setBrush(color)
            for px, val in zip(xs, x):
                if np.isfinite(px):
                    p.drawEllipse(QPointF(px, yc - val * amp), 2.2, 2.2)
            p.setBrush(Qt.BrushStyle.NoBrush)

    def _paint_lane_marks(self, p, lane, r, text):
        runs = lane.get("runs")
        for t_src, label, done in lane.get("pins", []):
            x = float(run_map.to_timeline(runs, np.array([t_src]))[0])
            if not np.isfinite(x):
                continue
            x = self._x(x)
            pen = QPen(QColor(PIN_COLOR), 1.8)
            if not done:
                pen.setStyle(Qt.PenStyle.DashLine)
            p.setPen(pen)
            p.drawLine(QPointF(x, r.top()), QPointF(x, r.bottom()))
            p.setBrush(QColor(PIN_COLOR))
            p.drawEllipse(QPointF(x, r.top() + 6), 4, 4)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(text)
            p.drawText(QPointF(x + 6, r.top() + 11), str(label))
        for t_src in lane.get("ends", []):
            x = float(run_map.to_timeline(runs, np.array([t_src]))[0])
            if not np.isfinite(x):
                continue
            x = self._x(x)
            p.setPen(QPen(QColor(END_COLOR), 2))
            p.drawLine(QPointF(x, r.top()), QPointF(x, r.bottom()))
            p.setPen(text)
            p.drawText(QPointF(x - 26, r.bottom() - 4), "end")
        cur = lane.get("cursor")
        if cur is not None:
            x = float(run_map.to_timeline(runs, np.array([cur]))[0])
            if np.isfinite(x):
                x = self._x(x)
                p.setPen(QPen(text, 2 if lane.get("active") else 1))
                p.drawLine(QPointF(x, r.top()), QPointF(x, r.bottom()))

    def _paint_overlays(self, p, text):
        top = OVERVIEW_H + RULER_H
        bottom = self.height()
        p.save()
        p.setClipRect(QRectF(HEADER_W, top, self.plot_width(), bottom - top))
        for g in self.guidelines:
            x = self._x(g["t"])
            pen = QPen(QColor(LANE_COLORS[(g["source"] - 1) % len(LANE_COLORS)]), 1)
            pen.setStyle(Qt.PenStyle.DotLine)
            p.setPen(pen)
            p.drawLine(QPointF(x, top), QPointF(x, bottom))
        for m in self.markers:
            x = self._x(m["t"])
            pen = QPen(QColor(PIN_COLOR), 1)
            pen.setStyle(Qt.PenStyle.DashLine)
            p.setPen(pen)
            p.drawLine(QPointF(x, top), QPointF(x, bottom))
        if self.loop:
            xa, xb = self._x(self.loop[0]), self._x(self.loop[1])
            p.fillRect(QRectF(xa, top, xb - xa, bottom - top), QColor(239, 159, 39, 40))
        if self.selection:
            xa, xb = self._x(self.selection[0]), self._x(self.selection[1])
            p.fillRect(QRectF(xa, top, xb - xa, bottom - top), QColor(55, 138, 221, 50))
        x = self._x(self.playhead)
        p.setPen(QPen(QColor(PLAYHEAD_COLOR), 1.5))
        p.drawLine(QPointF(x, OVERVIEW_H), QPointF(x, bottom))
        p.restore()

    # mouse
    def mousePressEvent(self, e):
        pos = e.position()
        x, y = pos.x(), pos.y()
        self._drag = {"x0": x, "y0": y, "moved": False}
        if y < OVERVIEW_H:
            self._drag["kind"] = "overview"
            self._overview_to(x)
            return
        if x < HEADER_W:
            lane = self._lane_at(y)
            if lane is not None:
                self._drag["kind"] = "header"
                self._drag["lane"] = lane
            return
        if y < OVERVIEW_H + RULER_H:
            idx = self._marker_near(x)
            self._drag["kind"] = "marker" if idx is not None else "loop"
            self._drag["index"] = idx
            self._drag["t0"] = self._t(x)
            return
        lane = self._lane_at(y)
        self._drag["lane"] = lane
        pin = self._pin_near(lane, x) if lane is not None else None
        if pin is not None:
            self._drag["kind"] = "pin"
            self._drag["index"] = pin
        elif e.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            self._drag["kind"] = "select"
            self._drag["t0"] = self._t(x)
        else:
            self._drag["kind"] = "pan"
            self._drag["view_t0"] = self.t0

    def mouseMoveEvent(self, e):
        if not self._drag:
            return
        x = e.position().x()
        d = self._drag
        if abs(x - d["x0"]) > 3:
            d["moved"] = True
        kind = d.get("kind")
        if kind == "overview":
            self._overview_to(x)
        elif kind == "pan" and d["moved"]:
            self.t0 = d["view_t0"] - (x - d["x0"]) * self.spp
            self._clamp()
            self.view_changed.emit()
            self.update()
        elif kind == "loop" and d["moved"]:
            a, b = sorted((d["t0"], self._t(x)))
            self.loop = (max(a, 0.0), min(b, self.total))
            self.update()
        elif kind == "select" and d["moved"]:
            a, b = sorted((d["t0"], self._t(x)))
            self.selection = (max(a, 0.0), min(b, self.total))
            self.update()
        elif kind == "marker" and d["moved"]:
            self.markers[d["index"]]["t"] = max(0.0, self._t(x))
            self.update()
        elif kind == "pin" and d["moved"]:
            lane = self.lanes[d["lane"]]
            t_src = float(run_map.to_source(lane.get("runs"), np.array([self._t(x)]))[0])
            if np.isfinite(t_src):
                pins = list(lane["pins"])
                old = pins[d["index"]]
                pins[d["index"]] = (t_src, old[1], old[2])
                lane["pins"] = pins
                d["new_t"] = t_src
                self.update()

    def mouseReleaseEvent(self, e):
        d, self._drag = self._drag, None
        if not d:
            return
        x = e.position().x()
        kind = d.get("kind")
        if kind == "loop":
            if d["moved"]:
                self.loop_changed.emit(self.loop)
            else:
                self.seek.emit(max(0.0, self._t(x)))
        elif kind == "select" and d["moved"]:
            self.selection_changed.emit(self.selection)
        elif kind == "marker" and d["moved"]:
            self.marker_moved.emit(d["index"], self.markers[d["index"]]["t"])
        elif kind == "pin" and d.get("new_t") is not None:
            self.pin_moved.emit(d["lane"], d["index"], d["new_t"])
        elif kind == "pan" and not d["moved"] and d.get("lane") is not None:
            t = max(0.0, self._t(x))
            lane = self.lanes[d["lane"]]
            t_src = float(run_map.to_source(lane.get("runs"), np.array([t]))[0])
            self.lane_clicked.emit(d["lane"], t, t_src)
        elif kind == "header" and not d["moved"]:
            lane = self.lanes[d["lane"]]
            t_src = lane.get("cursor")
            t = self.playhead if t_src is None else float(run_map.to_timeline(lane.get("runs"), np.array([t_src]))[0])
            self.lane_clicked.emit(d["lane"], t if np.isfinite(t) else self.playhead,
                                   t_src if t_src is not None else float("nan"))

    def wheelEvent(self, e):
        dy = e.angleDelta().y() or e.angleDelta().x()
        if e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.zoom(0.8 if dy > 0 else 1.25, self._t(e.position().x()))
        else:
            self.t0 -= dy / 120 * self.plot_width() * self.spp * 0.15
            self._clamp()
            self.view_changed.emit()
            self.update()
        e.accept()

    def resizeEvent(self, e):
        self._clamp()
        super().resizeEvent(e)

    def _overview_to(self, x):
        t = (x - HEADER_W) / self.plot_width() * self.total
        self.center_on(t)

    def _marker_near(self, x):
        best, bd = None, GRAB_PX + 1
        for i, m in enumerate(self.markers):
            d = abs(self._x(m["t"]) - x)
            if d < bd:
                best, bd = i, d
        return best

    def _pin_near(self, lane_index, x):
        lane = self.lanes[lane_index]
        best, bd = None, GRAB_PX + 1
        for i, (t_src, _, _) in enumerate(lane.get("pins", [])):
            v = float(run_map.to_timeline(lane.get("runs"), np.array([t_src]))[0])
            if np.isfinite(v):
                d = abs(self._x(v) - x)
                if d < bd:
                    best, bd = i, d
        return best


def pal_alt(widget):
    return widget.palette().alternateBase().color()


def _tick_step(seconds):
    for s in (0.0001, 0.0002, 0.0005, 0.001, 0.002, 0.005, 0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10, 15, 30,
              60, 120, 300, 600, 900, 1800, 3600):
        if s >= seconds:
            return s
    return 7200


def _fmt_time(t, step):
    sign = "-" if t < 0 else ""
    t = abs(t)
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    if step >= 1:
        body = f"{int(m):02d}:{int(round(s)) % 60:02d}"
    elif step >= 0.01:
        body = f"{int(m):02d}:{s:05.2f}"
    else:
        body = f"{int(m):02d}:{s:07.4f}"
    return f"{sign}{int(h)}:{body}" if h else sign + body
