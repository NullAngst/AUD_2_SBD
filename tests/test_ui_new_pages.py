"""The 1.3.0 parts of the window, with no display: cards, repairs, level per track, release EQ, discs, and a
set of two different shows from the first page to an exported CD."""
import os
import time

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PyQt6.QtWidgets")

SHOTS = os.environ.get("AUD_2_SBD_SHOTS")            # a folder: save a picture of every page there


def _wait(app, w, seconds=100):
    end = time.time() + seconds
    calm = 0
    while time.time() < end:
        app.processEvents()
        calm = calm + 1 if w.job is None and not w.queue and not w.repair_timer.isActive() else 0
        if calm > 8:
            return
        time.sleep(0.02)
    raise AssertionError(f"job did not finish: {w.job}")


def _shot(app, w, name):
    app.processEvents()
    if SHOTS:
        w.grab().save(os.path.join(SHOTS, name + ".png"))


@pytest.fixture
def window(home, monkeypatch):
    from aud_2_sbd import constants
    monkeypatch.setattr(constants, "CONFIG_ROOT", home)
    monkeypatch.setattr(constants, "SETTINGS_FILE", home / "settings.json")
    from aud_2_sbd.ui import main_window
    said = []
    for kind in ("information", "warning"):
        monkeypatch.setattr(main_window.QMessageBox, kind, lambda *a, **k: said.append(str(a[-1])))
    monkeypatch.setattr(main_window.QMessageBox, "question", lambda *a, **k: main_window.QMessageBox.StandardButton.Yes)
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    w = main_window.MainWindow(app)
    w.show()
    app.processEvents()
    w.said = said
    yield app, w
    w.close()
    app.processEvents()


def test_one_recording(window, home, music, monkeypatch):
    import soundfile as sf
    from aud_2_sbd.core import track_edit
    from aud_2_sbd.ui import main_window, track_details_dialog
    app, w = window
    sr = 44100
    x = music(sr, 60)
    x[int(20 * sr):int(40 * sr)] *= 0.1
    sf.write(home / "show.wav", np.clip(x * 1.6, -1, 1), sr)
    w.add_page.cards[0].add_paths([home / "show.wav"])
    w.add_page.cards[0].kind.setCurrentText("someone's recorder")
    w.add_page.name.setText("One 2001-05-06")
    w._next()
    _wait(app, w)
    assert not w.said, w.said
    src = w.project["sources"][0]
    assert src["label"] == "someone's recorder" and src["card"] and src["clips"]["samples"] > 0
    w._go(main_window.ADD)
    _shot(app, w, "add_open")
    w._recording_edited(1, "declip", True)
    w._recording_edited(1, "note", "taped from row 3")
    _wait(app, w)
    w._go(main_window.TRACKS)
    for t in (0.0, 20.0, 40.0):
        w._seek(t)
        w.add_marker()
    app.processEvents()
    w.tracks_page.level.setChecked(True)
    _wait(app, w)
    rows = w.project["shape_report"]
    assert len(rows) == 3 and rows[1]["gain_db"] > 10
    assert w._result_path() != w._base_path()
    w.tracks_page.table.item(1, 6).setCheckState(main_window_checked())
    _wait(app, w)
    assert w.project["markers"][1]["quiet"] and w.project["shape_report"][1]["gain_db"] < rows[1]["gain_db"]
    w.tracks_page.table.item(1, 5).setText("2.5")
    _wait(app, w)
    assert w.project["shape_report"][1]["gain_db"] == 2.5
    monkeypatch.setattr(track_details_dialog.TrackDetailsDialog, "exec", lambda self: (self.comment.setText("{lead}"), True)[1])
    w._track_details(1)
    assert w.project["markers"][1]["comment"] == "{lead}"
    _shot(app, w, "tracks")
    # a repair moves the marks with the audio
    before = [dict(e) for e in src.get("edits") or []]
    track_edit.add(src, {"kind": "cut", "start": 25.0, "end": 35.0, "fade_s": 1.0}, sr)
    w._edits_changed(1, before)
    _wait(app, w)
    assert [round(m["t"]) for m in w.project["markers"]] == [0, 20, 30]
    assert abs(w.engine.length / sr - 50) < 0.1
    w._go(main_window.CLEANUP)
    w.cleanup_page.show_tab(1)
    w.cleanup_page.eq.release_btn.setChecked(True)
    w._measure_release_eq()
    _wait(app, w)
    w.cleanup_page.eq.release.on.setChecked(True)
    app.processEvents()
    assert w.project["live"]["release_eq"]["enabled"] and "release_eq" in w.chain.ids() + w.engine.chain.ids()
    _shot(app, w, "release_eq")
    w._go(main_window.EXPORT)
    form = w.export_page.form
    form.discs.on.setChecked(True)
    form.release.edits["label"].setText("Own")
    form.release.pairs.setPlainText("MOOD=calm")
    form.verify.setChecked(False)
    form.full.setChecked(False)
    form.check_loudness.emit(-14.0)
    _wait(app, w)
    assert "Lands at" in form.lands.text()
    _shot(app, w, "export")
    w._next()
    _wait(app, w)
    assert not w.said or w.said[-1].startswith("Written"), w.said
    assert len(list((w.folder / "Edit" / "CD1").glob("*.flac"))) == 3
    report = (w.folder / "Edit" / "Edit.txt").read_text()
    assert "taped from row 3" in report and "someone's recorder" in report and "flat tops redrawn" in report


def main_window_checked():
    from PyQt6.QtCore import Qt
    return Qt.CheckState.Checked


def test_two_different_shows(window, home, monkeypatch):
    import soundfile as sf
    from aud_2_sbd.core import set_builder
    from aud_2_sbd.ui import main_window
    from tests.test_different_shows import SR, _stereo, _take
    app, w = window
    shows = {1: [("Alpha", _take(120, 16, 11)), ("Beta", _take(100, 14, 12)), ("Gamma", _take(130, 18, 13))],
             2: [("Alpha", _take(120, 16, 11, tail_s=5)), ("Gamma demo", _take(130, 18, 13, tail_s=4))]}
    for sid, songs in shows.items():
        d = home / f"in{sid}"
        d.mkdir()
        for k, (title, x) in enumerate(songs, 1):
            sf.write(d / f"d1t0{k} {title}.wav", _stereo(x, 10 * sid + k), SR, subtype="PCM_24")
    w.add_page.cards[0].add_paths([home / "in1"])
    w.add_page._another()
    card = w.add_page.cards[1]
    card.add_paths([home / "in2"])
    card.show_box.setCurrentIndex(1)
    _shot(app, w, "add_new")
    w.add_page.name.setText("Two shows")
    w._next()
    _wait(app, w)
    assert w.step == main_window.LINEUP and not w.said, w.said
    panel = w.lineup_page.set_panel
    assert panel.isVisible() and panel.table.rowCount() == 4
    monkeypatch.setattr(main_window.QInputDialog, "getMultiLineText", lambda *a, **k: ("Gamma demo = Gamma", True))
    w._renames()
    assert panel.table.rowCount() == 3
    w._match_songs()
    _wait(app, w)
    assert "%" in panel.table.item(0, 3).text()
    _shot(app, w, "set")
    panel.table.cellWidget(2, 1).setCurrentIndex(1)              # the second show leads the last song
    assert set_builder.settings(w.project)["songs"][set_builder.key("Gamma")]["lead"] == 2
    panel.mode.setCurrentIndex(1)
    app.processEvents()
    assert set_builder.settings(w.project)["mode"] == "room"
    w._next()
    _wait(app, w)
    assert w.step == main_window.CLEANUP and w._result_path()
    assert [m["title"] for m in w.project["markers"]] == ["Alpha", "Beta", "Gamma"]
    w._go(main_window.LINEUP)
    _shot(app, w, "set_built")
    w._go(main_window.TRACKS)
    _shot(app, w, "set_tracks")
    assert not w.said, w.said
