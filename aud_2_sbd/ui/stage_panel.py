"""Controls for the selected stage, built from the stage's SPEC: numeric entry, a slider, and fine
adjust (Shift with the arrow keys or the mouse wheel moves a tenth of a step)."""
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout,
                             QLabel, QLineEdit, QPushButton, QSlider, QSpinBox, QToolBox, QVBoxLayout, QWidget)

SLIDER_STEPS = 1000


class FineSpinBox(QDoubleSpinBox):
    def __init__(self, step):
        super().__init__()
        self._step = step
        self.setSingleStep(step)

    def keyPressEvent(self, e):
        fine = e.modifiers() & Qt.KeyboardModifier.ShiftModifier
        self.setSingleStep(self._step / 10 if fine else self._step)
        super().keyPressEvent(e)

    def wheelEvent(self, e):
        fine = e.modifiers() & Qt.KeyboardModifier.ShiftModifier
        self.setSingleStep(self._step / 10 if fine else self._step)
        super().wheelEvent(e)


class StagePanel(QWidget):
    changed = pyqtSignal(str, str, object)      # stage_id, key, value
    action = pyqtSignal(str, str)               # stage_id, action key
    delta_toggled = pyqtSignal(str, bool)
    group_opened = pyqtSignal(int)              # index of the parameter group opened (Band 1 = 0)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.outer = QVBoxLayout(self)
        self.outer.setContentsMargins(0, 0, 0, 0)
        self.body = None
        self.layout_ = None
        self.stage_id = None
        self.widgets = {}
        self.toolbox = None
        self._loading = False
        self.clear()

    def clear(self):
        """Replace the whole body widget, so nested layouts from the last stage go with it."""
        if self.body is not None:
            self.outer.removeWidget(self.body)
            self.body.hide()
            self.body.deleteLater()
        self.body = QWidget()
        self.layout_ = QVBoxLayout(self.body)
        self.outer.addWidget(self.body)
        self.widgets = {}
        self.toolbox = None

    def show_stage(self, spec, values, note="", delta_available=True):
        self._loading = True
        self.clear()
        self.stage_id = spec.id
        title = QLabel(f"<b>{spec.name}</b>")
        self.layout_.addWidget(title)
        if spec.help:
            h = QLabel(spec.help)
            h.setWordWrap(True)
            self.layout_.addWidget(h)
        if note:
            n = QLabel(note)
            n.setWordWrap(True)
            n.setStyleSheet("color: #d62828")
            self.layout_.addWidget(n)
        top = QHBoxLayout()
        enabled = QCheckBox("On")
        enabled.setChecked(bool(values.get("enabled")))
        enabled.toggled.connect(lambda v: self._emit("enabled", v))
        top.addWidget(enabled)
        self.widgets["enabled"] = enabled
        if delta_available and not spec.changes_length:
            delta = QCheckBox("Delta listen")
            delta.setToolTip("Hear only what this stage changes. Music in the delta means it is set too hard.")
            delta.toggled.connect(lambda v: self.delta_toggled.emit(spec.id, v))
            top.addWidget(delta)
        top.addStretch(1)
        self.layout_.addLayout(top)
        for key, label in spec.actions:
            b = QPushButton(label)
            b.clicked.connect(lambda _=False, k=key: self.action.emit(spec.id, k))
            self.layout_.addWidget(b)
        groups = []
        for p in spec.params:
            if p.group not in groups:
                groups.append(p.group)
        if len(groups) > 3:
            box = QToolBox()
            self.toolbox = box
            box.currentChanged.connect(lambda i: None if self._loading else self.group_opened.emit(i))
            for g in groups:
                page = QWidget()
                form = QFormLayout(page)
                for p in spec.params:
                    if p.group == g:
                        form.addRow(p.label, self._control(p, values.get(p.key, p.default)))
                box.addItem(page, g or "General")
            self.layout_.addWidget(box)
        else:
            for g in groups:
                holder = QGroupBox(g) if g else QWidget()
                form = QFormLayout(holder)
                for p in spec.params:
                    if p.group == g:
                        form.addRow(p.label, self._control(p, values.get(p.key, p.default)))
                self.layout_.addWidget(holder)
        self.layout_.addStretch(1)
        self._loading = False

    def open_group(self, index):
        """Open one parameter group (a band of the parametric EQ) without reporting it back."""
        if self.toolbox is not None and 0 <= index < self.toolbox.count():
            self.toolbox.blockSignals(True)
            self.toolbox.setCurrentIndex(index)
            self.toolbox.blockSignals(False)

    def set_group_titles(self, titles):
        if self.toolbox is not None:
            for i, t in enumerate(titles[:self.toolbox.count()]):
                self.toolbox.setItemText(i, t)

    def show_widget(self, widget):
        self.clear()
        self.stage_id = None
        self.layout_.addWidget(widget)

    def _emit(self, key, value):
        if not self._loading and self.stage_id:
            self.changed.emit(self.stage_id, key, value)

    def _control(self, p, value):
        if p.kind in ("float", "int"):
            row = QWidget()
            lay = QHBoxLayout(row)
            lay.setContentsMargins(0, 0, 0, 0)
            if p.kind == "int":
                spin = QSpinBox()
                spin.setRange(int(p.minimum), int(p.maximum))
                spin.setSingleStep(max(int(p.step), 1))
                spin.setValue(int(value))
            else:
                spin = FineSpinBox(p.step)
                decimals = 0 if p.step >= 1 else (1 if p.step >= 0.1 else (2 if p.step >= 0.01 else 3))
                spin.setDecimals(decimals + 1)
                spin.setRange(p.minimum, p.maximum)
                spin.setValue(float(value))
            spin.setSuffix(f" {p.unit}" if p.unit else "")
            slider = QSlider(Qt.Orientation.Horizontal)
            slider.setRange(0, SLIDER_STEPS)
            span = (p.maximum - p.minimum) or 1.0

            def to_slider(v):
                return int(round((v - p.minimum) / span * SLIDER_STEPS))

            slider.setValue(to_slider(float(value)))
            guard = {"busy": False}

            def from_spin(v):
                if guard["busy"]:
                    return
                guard["busy"] = True
                slider.setValue(to_slider(v))
                guard["busy"] = False
                self._emit(p.key, v)

            def from_slider(s):
                if guard["busy"]:
                    return
                guard["busy"] = True
                v = p.minimum + s / SLIDER_STEPS * span
                v = round(v / p.step) * p.step if p.step else v
                spin.setValue(int(v) if p.kind == "int" else v)
                guard["busy"] = False
                self._emit(p.key, int(v) if p.kind == "int" else v)

            spin.valueChanged.connect(from_spin)
            slider.valueChanged.connect(from_slider)
            lay.addWidget(slider, 3)
            lay.addWidget(spin, 2)
            if p.help:
                row.setToolTip(p.help)
            self.widgets[p.key] = spin
            return row
        if p.kind == "bool":
            cb = QCheckBox()
            cb.setChecked(bool(value))
            cb.toggled.connect(lambda v, k=p.key: self._emit(k, v))
            cb.setToolTip(p.help)
            self.widgets[p.key] = cb
            return cb
        if p.kind == "choice":
            combo = QComboBox()
            combo.addItems([str(c) for c in p.choices])
            combo.setCurrentText(str(value))
            combo.currentTextChanged.connect(lambda v, k=p.key: self._emit(k, v))
            combo.setToolTip(p.help)
            self.widgets[p.key] = combo
            return combo
        if p.kind == "file":
            row = QWidget()
            lay = QHBoxLayout(row)
            lay.setContentsMargins(0, 0, 0, 0)
            edit = QLineEdit(str(value or ""))
            edit.editingFinished.connect(lambda k=p.key, e=edit: self._emit(k, e.text()))
            browse = QPushButton("Browse")

            def pick(_=False, k=p.key, e=edit):
                path, _ = QFileDialog.getOpenFileName(self, p.label)
                if path:
                    e.setText(path)
                    self._emit(k, path)

            browse.clicked.connect(pick)
            lay.addWidget(edit, 1)
            lay.addWidget(browse)
            self.widgets[p.key] = edit
            return row
        edit = QLineEdit(str(value))
        edit.editingFinished.connect(lambda k=p.key, e=edit: self._emit(k, e.text()))
        self.widgets[p.key] = edit
        return edit

    def set_value(self, key, value):
        w = self.widgets.get(key)
        if w is None:
            return
        self._loading = True
        if isinstance(w, (QDoubleSpinBox, QSpinBox)):
            w.setValue(value)
        elif isinstance(w, QCheckBox):
            w.setChecked(bool(value))
        elif isinstance(w, QComboBox):
            w.setCurrentText(str(value))
        elif isinstance(w, QLineEdit):
            w.setText(str(value))
        self._loading = False
