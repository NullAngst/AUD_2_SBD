"""The chain list in stage order: on/off, a status dot (cached, rendering, live), and the source
picker for matrix projects (each source has its own repair settings)."""
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QComboBox, QLabel, QListWidget, QListWidgetItem, QVBoxLayout, QWidget

from aud_2_sbd.core import stage_registry

STATUS_COLORS = {"cached": "#3aa76d", "rendering": "#e0a020", "stale": "#9aa0a8", "live": "#3d7ff2",
                 "off": "#6b7078", "error": "#d62828"}


class ChainList(QWidget):
    stage_selected = pyqtSignal(str)
    stage_toggled = pyqtSignal(str, bool)
    source_changed = pyqtSignal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.source_box = QComboBox()
        self.source_box.currentIndexChanged.connect(self._source_changed)
        lay.addWidget(self.source_box)
        self.list = QListWidget()
        lay.addWidget(self.list)
        self.list.currentItemChanged.connect(self._selected)
        self.list.itemChanged.connect(self._toggled)
        self.matrix = False
        self._building = False
        self.setMinimumWidth(220)

    def set_sources(self, sources, matrix):
        self.matrix = matrix
        self._building = True
        self.source_box.clear()
        for s in sources:
            self.source_box.addItem(f"Source {s['id']} ({s['type']}) repair settings", s["id"])
        self.source_box.setVisible(matrix and len(sources) > 1)
        self._building = False

    def current_source(self):
        return self.source_box.currentData() or 1

    def rebuild(self, repair_values, live_values, statuses, ai_build):
        self._building = True
        selected = self.list.currentItem().data(Qt.ItemDataRole.UserRole) if self.list.currentItem() else None
        self.list.clear()
        self._header("Repair (rendered, cached)")
        for m in stage_registry.repair_stages(ai_build):
            self._item(m.SPEC, stage_registry.values(repair_values, m).get("enabled"), statuses.get(m.SPEC.id, "stale"))
        if self.matrix:
            it = QListWidgetItem("Matrix: mix and build (in Line up)")
            it.setData(Qt.ItemDataRole.UserRole, "matrix")
            self.list.addItem(it)
        self._header("Live (heard instantly)")
        for m in stage_registry.LIVE:
            on = stage_registry.values(live_values, m).get("enabled")
            self._item(m.SPEC, on, "live" if on else "off")
        if selected:
            for i in range(self.list.count()):
                if self.list.item(i).data(Qt.ItemDataRole.UserRole) == selected:
                    self.list.setCurrentRow(i)
        self._building = False

    def _header(self, text):
        it = QListWidgetItem(text)
        it.setFlags(Qt.ItemFlag.NoItemFlags)
        f = it.font()
        f.setBold(True)
        it.setFont(f)
        self.list.addItem(it)

    def _item(self, spec, enabled, status):
        it = QListWidgetItem(spec.name)
        it.setData(Qt.ItemDataRole.UserRole, spec.id)
        it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
        it.setCheckState(Qt.CheckState.Checked if enabled else Qt.CheckState.Unchecked)
        it.setForeground(QColor(STATUS_COLORS.get(status, "#9aa0a8")) if not enabled else it.foreground())
        it.setToolTip(f"Status: {status}")
        it.setData(Qt.ItemDataRole.DecorationRole, QColor(STATUS_COLORS.get(status, "#9aa0a8")))
        self.list.addItem(it)

    def set_status(self, stage_id, status):
        # changing item data fires itemChanged; without the guard that reads as an on/off toggle
        self._building = True
        try:
            for i in range(self.list.count()):
                it = self.list.item(i)
                if it.data(Qt.ItemDataRole.UserRole) == stage_id:
                    it.setData(Qt.ItemDataRole.DecorationRole, QColor(STATUS_COLORS.get(status, "#9aa0a8")))
                    it.setToolTip(f"Status: {status}")
        finally:
            self._building = False

    def _selected(self, cur, prev):
        if cur and cur.data(Qt.ItemDataRole.UserRole):
            self.stage_selected.emit(cur.data(Qt.ItemDataRole.UserRole))

    def _toggled(self, item):
        if self._building or not item.data(Qt.ItemDataRole.UserRole) or item.data(Qt.ItemDataRole.UserRole) == "matrix":
            return
        self.stage_toggled.emit(item.data(Qt.ItemDataRole.UserRole), item.checkState() == Qt.CheckState.Checked)

    def _source_changed(self, idx):
        if not self._building and idx >= 0:
            self.source_changed.emit(self.source_box.itemData(idx))


class Legend(QLabel):
    def __init__(self):
        super().__init__("● cached  ● rendering  ● live")
        self.setTextFormat(Qt.TextFormat.RichText)
        self.setText(" ".join(f'<span style="color:{STATUS_COLORS[k]}">●</span> {k}'
                              for k in ("cached", "rendering", "live")))
