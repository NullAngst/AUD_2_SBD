"""Preferences: theme, audio device, disk space, and Demucs (bundled CPU or an external GPU install)."""
from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFormLayout, QGroupBox, QLabel, QLineEdit,
                             QHeaderView, QPushButton, QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout)

from aud_2_sbd import constants
from aud_2_sbd.core import cache_manager


class PreferencesDialog(QDialog):
    clear_cache = pyqtSignal()
    test_demucs = pyqtSignal(dict)

    def __init__(self, settings, devices, cache_size_gb, ai_build, parent=None, current_cache=None):
        super().__init__(parent)
        self.current_cache = current_cache
        self.setWindowTitle("Preferences")
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.theme = QComboBox()
        self.theme.addItems(("System",) + constants.THEMES)
        self.theme.setCurrentText(settings.get("theme", "System"))
        form.addRow("Theme", self.theme)
        self.device = QComboBox()
        self.device.addItem("System default", None)
        for idx, name in devices:
            self.device.addItem(name, idx)
            if settings.get("audio_device") == idx:
                self.device.setCurrentIndex(self.device.count() - 1)
        form.addRow("Audio output", self.device)
        self.cache_limit = QSpinBox()
        self.cache_limit.setRange(1, 2000)
        self.cache_limit.setSuffix(" GB")
        self.cache_limit.setValue(int(settings.get("cache_limit_gb", 50)))
        form.addRow("Cache size limit", self.cache_limit)
        clear = QPushButton(f"Clear this project's cache ({cache_size_gb:.1f} GB)")
        clear.clicked.connect(self.clear_cache)
        form.addRow("", clear)
        lay.addLayout(form)
        lay.addWidget(self._disk_box())
        dm = QGroupBox("Demucs (AI build)")
        df = QFormLayout(dm)
        d = settings.get("demucs", {})
        self.dmode = QComboBox()
        self.dmode.addItem("Bundled (CPU)", "bundled")
        self.dmode.addItem("External command (GPU)", "external")
        self.dmode.setCurrentIndex(1 if d.get("mode") == "external" else 0)
        df.addRow("Run with", self.dmode)
        self.dcmd = QLineEdit(d.get("command", "demucs"))
        df.addRow("External command", self.dcmd)
        self.denv = QLineEdit(d.get("env", ""))
        self.denv.setPlaceholderText("e.g. HSA_OVERRIDE_GFX_VERSION=10.3.0")
        df.addRow("Environment", self.denv)
        test = QPushButton("Test external Demucs (10 s of audio)")
        test.clicked.connect(lambda: self.test_demucs.emit(self.demucs_values()))
        df.addRow("", test)
        self.test_result = QLabel("")
        self.test_result.setWordWrap(True)
        df.addRow("", self.test_result)
        dm.setEnabled(ai_build)
        if not ai_build:
            dm.setToolTip("Stem separation is only in the AUD_2_SBD_AI build.")
        lay.addWidget(dm)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def _disk_box(self):
        """Working files per project, with a button to clean each up."""
        box = QGroupBox("Working files")
        v = QVBoxLayout(box)
        self.disk = QLabel("")
        self.disk.setWordWrap(True)
        v.addWidget(self.disk)
        self.caches = QTableWidget(0, 3)
        self.caches.setHorizontalHeaderLabels(["Project", "Size", ""])
        self.caches.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.caches.verticalHeader().setVisible(False)
        self.caches.setMinimumHeight(150)
        v.addWidget(self.caches)
        self._fill_disk()
        return box

    def _fill_disk(self):
        rows = cache_manager.projects()
        gone = {folder for folder, *_ in cache_manager.project_folder_names()}
        free = cache_manager.free_gb()
        self.disk.setText(f"{cache_manager.label(sum(n for *_, n in rows))} in all, {free:.0f} GB free on this disk." +
                          (" That is low: a long show needs several GB to work in." if cache_manager.is_low() else "") +
                          " Cleaned-up projects rebuild their files when they are opened.")
        self.caches.setRowCount(len(rows))
        for r, (folder, name, size) in enumerate(rows):
            self.caches.setItem(r, 0, QTableWidgetItem(name + (" (project folder is gone)" if folder in gone else "")))
            self.caches.setItem(r, 1, QTableWidgetItem(cache_manager.label(size)))
            b = QPushButton("Clean up")
            b.setEnabled(folder != self.current_cache)
            b.setToolTip("" if folder != self.current_cache else "This project is open. Use the button above.")
            b.clicked.connect(lambda _=False, f=folder: (cache_manager.clean(f), self._fill_disk()))
            self.caches.setCellWidget(r, 2, b)

    def demucs_values(self):
        return {"mode": self.dmode.currentData(), "command": self.dcmd.text().strip(), "env": self.denv.text().strip()}

    def apply_to(self, settings):
        settings["theme"] = self.theme.currentText()
        settings["audio_device"] = self.device.currentData()
        settings["cache_limit_gb"] = self.cache_limit.value()
        settings.setdefault("demucs", {}).update(self.demucs_values())
