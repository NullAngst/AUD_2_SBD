"""The window opens, a real (short) project goes through every step, the controls on each page do
their job, and it closes, with no display (offscreen)."""
import os
import time

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PyQt6.QtWidgets")


def _wait(app, w, seconds=60):
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        if w.job is None:
            time.sleep(0.05)
            app.processEvents()
            if w.job is None:
                return
        time.sleep(0.02)
    raise AssertionError("job did not finish")


def test_main_window_runs_every_step(tmp_path, monkeypatch, music):
    import soundfile as sf
    from aud_2_sbd import constants
    monkeypatch.setattr(constants, "CONFIG_ROOT", tmp_path)
    monkeypatch.setattr(constants, "SETTINGS_FILE", tmp_path / "settings.json")
    monkeypatch.setattr(constants, "PROJECTS_ROOT", tmp_path / "projects")
    from aud_2_sbd.core import project_store, stage_registry
    monkeypatch.setattr(project_store, "project_dir", lambda name: tmp_path / "projects" / name)
    from aud_2_sbd.ui import main_window
    monkeypatch.setattr(main_window.QMessageBox, "information", lambda *a, **k: None)
    monkeypatch.setattr(main_window.QMessageBox, "warning", lambda *a, **k: None)
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    w = main_window.MainWindow(app)
    w.show()
    app.processEvents()
    for module in stage_registry.REPAIR + stage_registry.LIVE:
        w.cleanup_page.chain.stage.show_stage(module.SPEC, module.SPEC.defaults())
    app.processEvents()

    wav = tmp_path / "show.wav"
    sf.write(wav, music(44100, 12), 44100)
    card = w.add_page.cards[0]
    card.add_paths([wav])
    w.add_page.name.setText("ui test")
    w._next()                                   # Import and continue
    _wait(app, w)
    _wait(app, w)                               # the first render
    assert w.project is not None and w.step == main_window.CLEANUP
    assert w.result_path

    cp = w.cleanup_page
    cp.goals.sliders["harsh"].box.setValue(2.0)             # a typed value is one final change
    app.processEvents()
    assert w.project["goals"]["harsh"] == 2.0
    assert w.project["live"]["problem_bands"]["harsh_mode"] == "Tame loud"
    _wait(app, w)                               # band levels get measured on first use
    assert w.project["live"]["problem_bands"]["harsh_loud_db"] != 0.0
    cp.show_tab(1)
    cp.eq.graphic.faders["g_1k"].box.setValue(3.0)
    app.processEvents()
    assert w.project["live"]["graphic_eq"]["enabled"] is True
    cp.eq.para_btn.setChecked(True)
    cp.eq.parametric.add.click()
    app.processEvents()
    assert w._eq_values()["band0_type"] == "Bell"
    cp.show_tab(2)
    cp.listen.original.setChecked(True)
    cp.listen.removed.setChecked(True)
    app.processEvents()
    assert w.engine.delta_stage == "all"
    cp.listen.removed.setChecked(False)
    w.do_undo()
    app.processEvents()

    w._go(main_window.TRACKS)
    w._seek(5.0)
    w.add_marker()
    app.processEvents()
    assert len(w.project["markers"]) == 1
    assert w.tracks_page.table.rowCount() == 2
    w._title_changed(-1, "Opening")
    assert any(m["title"] == "Opening" for m in w.project["markers"])

    w._go(main_window.EXPORT)
    app.processEvents()
    assert w.export_page.form is not None and len(w.export_page.form.rows) == 2
    w._go(main_window.ADD)
    app.processEvents()
    assert w.add_page.open_project
    w.close()
    app.processEvents()
    assert np.isfinite(w.engine.pos)
