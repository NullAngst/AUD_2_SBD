"""The window opens, every stage panel builds, and it closes, with no display (offscreen)."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PyQt6.QtWidgets")


def test_main_window_opens_and_closes(tmp_path, monkeypatch):
    from aud_2_sbd import constants
    monkeypatch.setattr(constants, "CONFIG_ROOT", tmp_path)
    monkeypatch.setattr(constants, "SETTINGS_FILE", tmp_path / "settings.json")
    from aud_2_sbd.core import stage_registry
    from aud_2_sbd.ui.main_window import MainWindow
    from aud_2_sbd.ui.stage_panel import StagePanel
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    w = MainWindow(app)
    w.show()
    app.processEvents()
    panel = StagePanel()
    for module in stage_registry.REPAIR + stage_registry.LIVE:
        panel.show_stage(module.SPEC, module.SPEC.defaults())
        app.processEvents()
    w.close()
    app.processEvents()
