"""Main window: mode bar on top (Line up, Clean up, Tracks, Export), the timeline in the middle,
the inspector for the current mode on the right, transport and meters at the bottom.

Draws and calls jobs. Line up shows track 1 (the timeline) over the source being lined up and
plays them together through the current pins. Clean up and Tracks show what is heard: the
repair output, or the built matrix.
"""
import copy
import time
from pathlib import Path

import numpy as np
from PyQt6.QtCore import QObject, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QAction, QKeySequence, QShortcut
from PyQt6.QtWidgets import (QButtonGroup, QFileDialog, QHBoxLayout, QInputDialog, QLabel, QMainWindow, QMessageBox,
                             QProgressBar, QPushButton, QScrollArea, QSplitter, QStackedWidget, QStatusBar,
                             QTabWidget, QVBoxLayout, QWidget)

from aud_2_sbd import constants
from aud_2_sbd.core import (analyze_bands, app_settings, demucs_external, export_render, lane_mix, live_chain, original_copy, presets,
                            project_store, repair_cache, run_map, source_slots, speed_estimate, split_markers,
                            stage_azimuth, stage_param_eq, stage_problem_bands, stage_reference_match, stage_registry,
                            stage_stems,
                            pin_match, sync_pins, waveform_pyramid, working_file)
from aud_2_sbd.core.undo_history import UndoHistory
from aud_2_sbd.jobs import (analyze_job, export_job, import_job, job_runner, lineup_job, matrix_job, playback_engine,
                            repair_job)
from aud_2_sbd.ui import themes
from aud_2_sbd.ui.add_files_dialog import AddFilesDialog
from aud_2_sbd.ui.analyze_dialog import AnalyzeDialog
from aud_2_sbd.ui.cleanup_panel import CleanupPanel
from aud_2_sbd.ui.create_matrix_dialog import CreateMatrixDialog
from aud_2_sbd.ui.export_dialog import ExportDialog
from aud_2_sbd.ui.import_dialog import ImportDialog
from aud_2_sbd.ui.lineup_panel import LineupPanel
from aud_2_sbd.ui.meters import Meters
from aud_2_sbd.ui.mix_panel import MixPanel
from aud_2_sbd.ui.new_project_dialog import NewProjectDialog
from aud_2_sbd.ui.preferences_dialog import PreferencesDialog
from aud_2_sbd.ui.spectrum_view import SpectrumView
from aud_2_sbd.ui.timeline_view import TimelineView
from aud_2_sbd.ui.tracks_panel import TracksPanel
from aud_2_sbd.ui.transport_bar import TransportBar, clock

MODES = (("lineup", "Line up"), ("cleanup", "Clean up"), ("tracks", "Tracks"))


class Bridge(QObject):
    progress = pyqtSignal(float)
    status = pyqtSignal(str)
    done = pyqtSignal(str, object)
    error = pyqtSignal(str, str)
    pyramid = pyqtSignal(str, object)        # audio path, Pyramid


class MainWindow(QMainWindow):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.settings = app_settings.load()
        self.dark = themes.apply(app, self.settings.get("theme", "System"))
        self.ai_build = stage_stems.available()
        self.setWindowTitle(constants.APP_NAME + (" (AI)" if self.ai_build else ""))
        self.resize(1500, 920)
        self.project = None
        self.folder = None
        self.undo = UndoHistory()
        self.engine = playback_engine.PlaybackEngine()
        self.engine.device = self.settings.get("audio_device")
        self.chain = None
        self.repair_result = None
        self.result_path = None
        self.report = None
        self.current_stage = None
        self.current_source = 1
        self.delta = None
        self.job = None
        self.reference_firs = {}
        self.mode = "cleanup"
        self.pyramids = {}                   # audio path -> Pyramid
        self.lane_audio = {}                 # source id -> (path, memmap)
        self.track2 = None                   # source being lined up
        self.cursors = {0: None, 1: None}    # lane 0 in timeline s, lane 1 in track 2's source s
        self.active_lane = 0
        self.match_on = True
        self.solo = "both"
        self.mix = None
        self.lineup_result = {}
        self.stop_at = None
        self._batch = False                  # applying several changes as one undo step
        self._eq_drag = None                 # band being dragged on the spectrum
        self._eq_wheel_at = 0.0
        self.bridge = Bridge()
        self.bridge.progress.connect(lambda f: self.progress.setValue(int(f * 1000)))
        self.bridge.status.connect(lambda s: self.status_label.setText(s))
        self.bridge.done.connect(self._job_done)
        self.bridge.error.connect(self._job_error)
        self.bridge.pyramid.connect(self._pyramid_ready)
        self._build_ui()
        self._build_menu()
        self._shortcuts()
        self.repair_timer = QTimer(self)
        self.repair_timer.setSingleShot(True)
        self.repair_timer.timeout.connect(self._render_repair)
        self.ui_timer = QTimer(self)
        self.ui_timer.timeout.connect(self._tick)
        self.ui_timer.start(33)
        self._set_mode("cleanup")

    # layout
    def _build_ui(self):
        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(4, 4, 4, 4)

        bar = QHBoxLayout()
        self.project_label = QLabel("No project open")
        self.project_label.setStyleSheet("font-weight: bold;")
        bar.addWidget(self.project_label)
        bar.addStretch(1)
        self.mode_group = QButtonGroup(self)
        self.mode_buttons = {}
        for key, label in MODES:
            b = QPushButton(label)
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, k=key: self._set_mode(k))
            self.mode_group.addButton(b)
            self.mode_buttons[key] = b
            bar.addWidget(b)
        export = QPushButton("Export")
        export.setToolTip("Ctrl+E")
        export.clicked.connect(self.export)
        bar.addWidget(export)
        root.addLayout(bar)

        split = QSplitter(Qt.Orientation.Horizontal)
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        vsplit = QSplitter(Qt.Orientation.Vertical)
        self.timeline = TimelineView()
        self.timeline.lane_clicked.connect(self._lane_clicked)
        self.timeline.seek.connect(self._seek)
        self.timeline.loop_changed.connect(self._loop_changed)
        self.timeline.marker_moved.connect(self._marker_moved)
        self.timeline.pin_moved.connect(self._pin_moved)
        self.timeline.view_changed.connect(lambda: self.transport.set_zoom(self.timeline.zoom_fraction()))
        vsplit.addWidget(self.timeline)
        self.spectrum = SpectrumView()
        self.spectrum.dark = self.dark
        self.spectrum.band_dragged.connect(self._eq_dragged)
        self.spectrum.band_q.connect(self._eq_q)
        self.spectrum.band_selected.connect(self._eq_selected)
        self.spectrum.band_added.connect(self._eq_added)
        self.spectrum.band_off.connect(lambda i: self._eq_set(i, {"type": "Off"}))
        vsplit.addWidget(self.spectrum)
        vsplit.setSizes([560, 260])
        ll.addWidget(vsplit, 1)
        self.meters = Meters()
        ll.addWidget(self.meters)
        split.addWidget(left)

        self.inspector = QStackedWidget()
        self.lineup_tabs = QTabWidget()
        self.lineup = LineupPanel()
        self.lineup.request.connect(self._lineup_request)
        self.lineup_tabs.addTab(_scroll(self.lineup), "Line up")
        self.mix_holder = QWidget()
        QVBoxLayout(self.mix_holder)
        self.lineup_tabs.addTab(_scroll(self.mix_holder), "Mix")
        self.inspector.addWidget(self.lineup_tabs)
        self.cleanup = CleanupPanel()
        self.cleanup.chain_list.stage_selected.connect(self._select_stage)
        self.cleanup.chain_list.stage_toggled.connect(lambda sid, on: self._param_changed(sid, "enabled", on))
        self.cleanup.chain_list.source_changed.connect(self._source_changed)
        self.cleanup.analyze.clicked.connect(self.analyze)
        self.cleanup.stage.changed.connect(self._param_changed)
        self.cleanup.stage.action.connect(self._stage_action)
        self.cleanup.stage.delta_toggled.connect(self._delta_toggled)
        self.cleanup.stage.group_opened.connect(self._eq_group_opened)
        self.inspector.addWidget(self.cleanup)
        self.tracks = TracksPanel()
        self.tracks.changed.connect(self._markers_changed)
        self.tracks.add_at_playhead.connect(self.add_marker)
        self.tracks.add_end_at_playhead.connect(lambda: self._song_end_key(1))
        self.tracks.remove_marker.connect(self._remove_marker)
        self.tracks.goto.connect(lambda t: (self._seek(t), self.timeline.center_on(t)))
        self.tracks.splits_toggled.connect(self._splits_toggled)
        self.inspector.addWidget(self.tracks)
        self.inspector.setMinimumWidth(400)
        split.addWidget(self.inspector)
        split.setSizes([1060, 440])
        root.addWidget(split, 1)

        self.transport = TransportBar()
        self.transport.play_pause.connect(self.play_pause)
        self.transport.stop.connect(self.stop)
        self.transport.to_start.connect(lambda: (self._seek(0.0), self.timeline.center_on(0.0)))
        self.transport.loop_toggled.connect(self._loop_toggled)
        self.transport.ab_toggled.connect(self._ab_toggled)
        self.transport.bypass_toggled.connect(lambda v: setattr(self.engine, "bypass", v))
        self.transport.level_match_toggled.connect(lambda v: setattr(self.engine, "level_match", v))
        self.transport.solo_changed.connect(self._solo_changed)
        self.transport.zoom_changed.connect(self.timeline.set_zoom_fraction)
        self.transport.zoom_fit.connect(self.timeline.zoom_to_fit)
        root.addWidget(self.transport)
        self.setCentralWidget(central)

        sb = QStatusBar()
        self.status_label = QLabel("Start with File > New project or File > Create Matrix.")
        self.progress = QProgressBar()
        self.progress.setRange(0, 1000)
        self.progress.setMaximumWidth(260)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self._cancel_job)
        sb.addWidget(self.status_label, 1)
        sb.addPermanentWidget(self.progress)
        sb.addPermanentWidget(cancel)
        self.setStatusBar(sb)

    def _build_menu(self):
        m = self.menuBar()
        f = m.addMenu("&File")
        for label, fn, key in (("New project...", self.new_project, "Ctrl+N"), ("Open project...", self.open_project, "Ctrl+O"),
                               ("Create Matrix...", self.create_matrix, None),
                               ("Add files (next disc)...", self.add_files, "Ctrl+Shift+I"),
                               ("Export...", self.export, "Ctrl+E"),
                               ("Save preset...", self.save_preset, None)):
            a = QAction(label, self)
            if key:
                a.setShortcut(QKeySequence(key))
            a.triggered.connect(fn)
            f.addAction(a)
        self.preset_menu = f.addMenu("Load preset")
        self.preset_menu.aboutToShow.connect(self._fill_presets)
        f.addSeparator()
        q = QAction("Quit", self)
        q.triggered.connect(self.close)
        f.addAction(q)
        e = m.addMenu("&Edit")
        for label, fn, key in (("Undo", self.do_undo, "Ctrl+Z"), ("Redo", self.do_redo, "Ctrl+Shift+Z"),
                               ("Preferences...", self.preferences, None)):
            a = QAction(label, self)
            if key:
                a.setShortcut(QKeySequence(key))
            a.triggered.connect(fn)
            e.addAction(a)
        h = m.addMenu("&Help")
        about = QAction("About", self)
        about.triggered.connect(lambda: QMessageBox.about(
            self, constants.APP_NAME, f"{constants.APP_NAME} {constants.APP_VERSION}\n\nMakes audience recordings of "
            f"concerts sound closer to a soundboard capture.\n\nGPL-3.0\n{constants.REPO_URL}"))
        h.addAction(about)

    def _shortcuts(self):
        keys = (("Space", self.play_pause), ("B", lambda: self.transport.ab_btn.toggle()),
                ("L", lambda: self.transport.loop_btn.toggle()), ("M", self.add_marker),
                ("D", self._toggle_delta_key), ("1", lambda: self._pin_key(1)), ("2", lambda: self._pin_key(2)),
                ("Shift+1", lambda: self._song_end_key(1)), ("!", lambda: self._song_end_key(1)),
                ("Shift+2", lambda: self._song_end_key(2)), ("@", lambda: self._song_end_key(2)),
                ("[", lambda: self._nudge(-1.0)), ("]", lambda: self._nudge(1.0)),
                ("Shift+[", lambda: self._nudge("-s")), ("{", lambda: self._nudge("-s")),
                ("Shift+]", lambda: self._nudge("+s")), ("}", lambda: self._nudge("+s")),
                ("+", lambda: self.timeline.zoom(0.5)), ("=", lambda: self.timeline.zoom(0.5)),
                ("-", lambda: self.timeline.zoom(2.0)), ("Z", self.timeline.zoom_to_fit),
                ("Home", lambda: (self._seek(0.0), self.timeline.center_on(0.0))))
        for key, fn in keys:
            QShortcut(QKeySequence(key), self, activated=fn)

    # jobs
    def _run(self, name, fn, label):
        if self.job is not None:
            QMessageBox.information(self, constants.APP_NAME, "Wait for the current job to finish, or cancel it.")
            return False
        ctx = job_runner.JobContext(on_progress=self.bridge.progress.emit, on_status=self.bridge.status.emit)
        self.job = (name, ctx)
        self.status_label.setText(label)
        self.progress.setValue(0)
        job_runner.start(fn, ctx, on_done=lambda r: self.bridge.done.emit(name, r),
                         on_error=lambda msg: self.bridge.error.emit(name, msg))
        return True

    def _cancel_job(self):
        if self.job:
            self.job[1].cancel()

    def _job_error(self, name, msg):
        self.job = None
        self.progress.setValue(0)
        self.status_label.setText(f"{name} stopped: {msg}")
        if msg != "Cancelled":
            QMessageBox.warning(self, constants.APP_NAME, f"{name} failed:\n{msg}")

    def _job_done(self, name, result):
        self.job = None
        self.progress.setValue(1000)
        handler = getattr(self, f"_done_{name}", None)
        if handler:
            handler(result)
        if self.repair_timer.property("pending"):
            self.repair_timer.setProperty("pending", False)
            self.repair_timer.start(50)

    # modes
    def _set_mode(self, mode):
        matrix = bool(self.project and self.project.get("matrix"))
        if mode == "lineup" and not matrix:
            mode = "cleanup"
        self.mode_buttons["lineup"].setVisible(matrix)
        self.mode_buttons[mode].setChecked(True)
        previous, self.mode = self.mode, mode
        self.inspector.setCurrentIndex({"lineup": 0, "cleanup": 1, "tracks": 2}[mode])
        self.transport.set_mode(mode)
        self.spectrum.setVisible(mode == "cleanup")
        if not self.project:
            return
        if mode == "lineup":
            self.engine.pause()
            self._show_mix_panel()
            self._load_lanes()
        elif previous == "lineup" or self.timeline.lanes == [] or mode != previous:
            self._show_result_lane()

    # project lifecycle
    def new_project(self):
        d = NewProjectDialog(self)
        if not d.exec():
            return
        v = d.values()
        if v["multi"]:
            paths, _ = QFileDialog.getOpenFileNames(self, "Import multiple files")
            if not paths:
                return
            idlg = ImportDialog(paths, self)
            if not idlg.exec():
                return
            iv = idlg.values()
            paths, mode = iv["paths"], iv["mode"]
        else:
            path, _ = QFileDialog.getOpenFileName(self, "Import single file")
            if not path:
                return
            paths, mode = [Path(path)], "join"
        folder = project_store.project_dir(v["name"])
        if project_store.exists(folder):
            QMessageBox.information(self, constants.APP_NAME, "A project with that name exists, opening it instead.")
            self._open(folder)
            return
        project = project_store.new_project(v["name"])
        if v["preset"] in presets.BUILT_IN:
            presets.apply(project, 1, presets.BUILT_IN[v["preset"]])
            project["sources"][0]["preset"] = v["preset"]
        project_store.save(folder, project)
        self.folder, self.project = folder, project
        self._run("import", lambda ctx: import_job.run(ctx, folder, project, 1, paths, mode), "Importing")

    def _done_import(self, _):
        self._after_open()

    def add_files(self):
        """More files for a source already in the project: CD 2 of a set, a second tape."""
        if not self.project:
            QMessageBox.information(self, constants.APP_NAME, "Open or create a project first.")
            return
        paths, _ = QFileDialog.getOpenFileNames(self, "Add files (next disc)")
        if not paths:
            return
        nxt = {s["id"]: import_job.next_disc(s) for s in self.project["sources"]}
        d = AddFilesDialog(paths, self.project, nxt, self)
        if not d.exec():
            return
        v = d.values()
        self.stop()
        self.undo.record(self.project)
        folder, project = self.folder, self.project
        self._run("add_files", lambda ctx: import_job.append(ctx, folder, project, v["source_id"], v["paths"],
                                                              v["mode"], v["disc"]),
                  f"Adding disc {v['disc']}")

    def _done_add_files(self, _):
        self.status_label.setText("Files added after the existing audio. Rendering.")
        self.repair_result = None
        self._after_open()

    def open_project(self):
        path = QFileDialog.getExistingDirectory(self, "Open project", str(constants.PROJECTS_ROOT))
        if path:
            self._open(Path(path))

    def _open(self, folder):
        if not project_store.exists(folder):
            QMessageBox.warning(self, constants.APP_NAME, "That folder has no project.json.")
            return
        self.stop()
        self.folder = Path(folder)
        self.project = project_store.load(folder)
        bad = []
        for s in self.project["sources"]:
            sf = project_store.source_folder(folder, self.project, s["id"])
            bad += [r["original"] for r in s["files"] if not original_copy.verify(r, sf)]
        if bad:
            QMessageBox.warning(self, constants.APP_NAME, "These originals no longer match the copy made at import:\n"
                                + "\n".join(bad))
        cache = project_store.cache_dir(folder)
        missing = [s["id"] for s in self.project["sources"]
                   if s["files"] and not import_job.working_path(cache, s["id"]).exists()]
        if missing:
            self._run("rebuild", lambda ctx: self._rebuild_working(ctx, missing), "Rebuilding working files")
            return
        self._after_open()

    def _rebuild_working(self, ctx, ids):
        for sid in ids:
            src = project_store.source(self.project, sid)
            folder = project_store.source_folder(self.folder, self.project, sid)
            paths = [folder / r["original"] for r in src["files"]]
            import_job.run(ctx, self.folder, self.project, sid, paths, src.get("import_mode", "join"))

    def _done_rebuild(self, _):
        self._after_open()

    def _after_open(self):
        app_settings.add_recent(self.settings, self.folder)
        app_settings.save(self.settings)
        self.setWindowTitle(f"{self.project['name']} - {constants.APP_NAME}")
        self.project_label.setText(self.project["name"] + ("  (matrix)" if self.project.get("matrix") else ""))
        self.undo = UndoHistory()
        self.pyramids, self.lane_audio, self.mix = {}, {}, None
        self.timeline.lanes = []
        self.cleanup.chain_list.set_sources(self.project["sources"], self.project.get("matrix"))
        self.current_source = 1
        nxt = source_slots.next_to_align(self.project) if self.project.get("matrix") else None
        others = self.project["sources"][1:]
        self.track2 = nxt["id"] if nxt else (others[0]["id"] if others else None)
        self._refresh_chain_list()
        self._rebuild_chain()
        self._sync_eq_handles(self._eq_values())
        self._refresh_tracks()
        self._render_repair()
        matrix = bool(self.project.get("matrix"))
        self._set_mode("lineup" if matrix and not matrix_job.output_path(self.project) else "cleanup")

    def _refresh_chain_list(self, statuses=None):
        if not self.project:
            return
        src = project_store.source(self.project, self.current_source)
        self.cleanup.chain_list.rebuild(src.get("repair"), self.project.get("live"), statuses or {}, self.ai_build)

    # repair render and what is heard
    def _schedule_repair(self):
        if self.job is not None and self.job[0] == "repair":
            self.job[1].cancel()
            self.repair_timer.setProperty("pending", True)
            return
        self.repair_timer.start(600)

    def _render_repair(self):
        if not self.project:
            return
        if self.job is not None:
            self.repair_timer.setProperty("pending", True)
            return
        project = copy.deepcopy(self.project)
        folder, settings = self.folder, self.settings
        first = self.engine.pos if self.engine.length and self.mode != "lineup" else None
        sid = self.current_source if project.get("matrix") else 1
        self._preview()
        self._run("repair", lambda ctx: (sid, repair_job.run(ctx, folder, project, sid, settings, first)),
                  "Rendering repair stages")

    def _preview(self):
        """Loop region (or 30 s at the playhead) through the repair stages in memory, heard right away."""
        if not self.project or not self.engine.length or self.project.get("matrix") or self.mode == "lineup":
            return
        sr = self.project["sample_rate"]
        start = self.engine.loop[0] / sr if self.engine.loop else self.engine.pos / sr
        secs = (self.engine.loop[1] - self.engine.loop[0]) / sr if self.engine.loop else constants.PREVIEW_SECONDS
        project, folder = copy.deepcopy(self.project), self.folder

        def work(_ctx):
            try:
                arr = repair_job.preview(folder, project, 1, start, min(secs, 120.0), self.settings)
                self.engine.set_preview(int(start * sr), arr)
            except Exception:  # noqa: BLE001 - preview is best effort; the full render follows anyway
                pass
        job_runner.start(work, job_runner.JobContext())

    def _done_repair(self, result):
        sid, res = result
        self.repair_result = res
        statuses = {k: "cached" for k in res["stages"]}
        self._refresh_chain_list(statuses)
        self.status_label.setText("Repair render done.")
        if self.mode != "lineup":
            self._show_result_lane()

    def _result_path(self):
        if self.project.get("matrix"):
            out = matrix_job.output_path(self.project)
            if out:
                return out
        if self.repair_result:
            return self.repair_result["output"]
        return None

    def _show_result_lane(self):
        """Clean up and Tracks: one lane with what is heard."""
        path = self._result_path()
        self.engine.set_chain(self.chain)
        if not path:
            self.timeline.set_lanes([{"name": "Result", "info": ["Rendering..."], "pyramid": None,
                                      "sr": self.project["sample_rate"], "runs": None}], 1.0)
            return
        self._load_audio(path)

    def _load_audio(self, path):
        sr = self.project["sample_rate"]
        processed = working_file.open_read(path)
        original = working_file.open_read(import_job.working_path(project_store.cache_dir(self.folder), 1))
        pos = self.engine.pos
        self.result_path = str(path)
        self.engine.set_sources(processed, original, sr)
        self.engine.set_chain(self.chain)
        self.engine.seek(pos)
        if self.delta and self.delta[1] == "repair":
            self._apply_delta()
        label = "Matrix" if self.project.get("matrix") and str(path) == str(matrix_job.output_path(self.project)) \
            else "Result"
        lane = {"name": label, "info": ["What you hear", f"{processed.shape[0] / sr / 60:.1f} min"],
                "pyramid": self.pyramids.get(str(path)), "sr": sr, "runs": None, "active": True}
        self.timeline.set_lanes([lane], processed.shape[0] / sr)
        self._refresh_overlays()
        if lane["pyramid"] is None:
            self._build_pyramid(path, processed)

    def _build_pyramid(self, path, audio):
        cache = self._pyramid_cache(path)

        def work(_ctx):
            pyr = waveform_pyramid.Pyramid.build(audio, cache)
            self.bridge.pyramid.emit(str(path), pyr)
        job_runner.start(work, job_runner.JobContext())

    def _pyramid_cache(self, path):
        p = Path(path)
        st = p.stat()
        return project_store.cache_dir(self.folder) / "peaks" / f"{p.stem}_{st.st_size}_{int(st.st_mtime)}.npz"

    def _pyramid_ready(self, path, pyr):
        self.pyramids[path] = pyr
        if self.mode != "lineup" and path == self.result_path and self.timeline.lanes:
            self.timeline.update_lane(0, pyramid=pyr)

    def _rebuild_chain(self):
        if not self.project or not self.project.get("sample_rate"):
            return
        ctx = {"reference_fir": self.reference_firs.get("live")}
        self.chain = live_chain.build(self.project.get("live"), self.project["sample_rate"], ctx)
        if self.mode != "lineup":
            self.engine.set_chain(self.chain)
        if self.chain.errors:
            self.status_label.setText("Some live stages are off: " + "; ".join(f"{k}: {v}" for k, v in self.chain.errors.items()))

    # Line up
    def _show_mix_panel(self):
        lay = self.mix_holder.layout()
        while lay.count():
            w = lay.takeAt(0).widget()
            if w:
                w.deleteLater()
        panel = MixPanel(self.project, self.dark)
        panel.request.connect(self._matrix_request)
        lay.addWidget(panel)

    def _load_lanes(self):
        """Repair-render track 1 and track 2 if needed, and build their waveforms, then show them."""
        if self.track2 is None:
            return
        ids = [1, self.track2]
        if all(sid in self.lane_audio and self.lane_audio[sid][0] in self.pyramids for sid in ids):
            self._show_lanes()
            return
        folder, project, settings = self.folder, copy.deepcopy(self.project), self.settings

        def work(ctx):
            out = {}
            for k, sid in enumerate(ids):
                ctx.status(f"Preparing Source {sid} for lining up")
                audio, path = matrix_job.source_audio(ctx, folder, project, sid, settings,
                                                      sub=lambda f, k=k: ctx.progress((k + f * 0.7) / len(ids)))
                pyr = waveform_pyramid.Pyramid.build(audio, self._pyramid_cache(path))
                out[sid] = (str(path), audio, pyr)
            return out
        self._run("lanes", work, "Preparing the lanes")

    def _done_lanes(self, out):
        for sid, (path, audio, pyr) in out.items():
            self.lane_audio[sid] = (path, audio)
            self.pyramids[path] = pyr
        if self.mode == "lineup":
            self._show_lanes()

    def _lane_runs(self, sid):
        return lineup_job.runs_for(self.project, sid)

    def _show_lanes(self):
        sr = self.project["sample_rate"]
        s1 = project_store.source(self.project, 1)
        s2 = project_store.source(self.project, self.track2)
        p1, a1 = self.lane_audio[1]
        p2, a2 = self.lane_audio[self.track2]
        r1, r2 = self._lane_runs(1), self._lane_runs(self.track2)
        total = max(run_map.end_time(r1, a1.shape[0] / sr), run_map.end_time(r2, a2.shape[0] / sr), 1.0)
        self.timeline.set_lanes([self._lane(1, s1, p1, r1, 0), self._lane(self.track2, s2, p2, r2, 1)], total)
        self.mix = lane_mix.LaneMix(sr, int(total * sr))
        self.mix.add(a1, r1)
        self.mix.add(a2, r2)
        self._solo_changed(self.solo)
        pos = self.engine.pos
        self.engine.set_sources(self.mix, None, sr)
        self.engine.set_chain(None)
        self.engine.seek(min(pos, int(total * sr) - 1))
        self.lineup.set_sources(self.project["sources"], self.track2)
        self._refresh_lineup()

    def _lane(self, sid, src, path, runs, index):
        sr = self.project["sample_rate"]
        state = src.get("lineup") or sync_pins.new_state()
        if index == 0:
            # lane 1 draws through Source 1's own time; its pins and ends are kept in timeline time
            def src_t(v):
                return float(run_map.to_source(runs, np.array([v]))[0]) if runs else v
            pins = [(src_t(p["t1"]), i + 1, p["t2"] is not None) for i, p in
                    enumerate((project_store.source(self.project, self.track2).get("lineup") or {}).get("pairs", []))
                    if p["t1"] is not None]
            info = ["Track 1, the timeline", f"Source 1 ({src['type']})"]
            cursor = None if self.cursors[0] is None else src_t(self.cursors[0])
            ends = [src_t(t) for t in src.get("track_ends", [])]
        else:
            pins = [(p["t2"], i + 1, p["t1"] is not None) for i, p in enumerate(state["pairs"]) if p["t2"] is not None]
            info = [f"Source {sid} ({src['type']})"] + self._lane_info(src, runs)
            cursor = self.cursors[1]
            ends = list(src.get("track_ends", []))
        trim = src.get("trim") or {}
        return {"name": f"{'1' if index == 0 else '2'}. {src['type']}", "info": info,
                "pyramid": self.pyramids.get(path), "sr": sr, "runs": runs, "cursor": cursor, "pins": pins,
                "ends": ends, "trim": (trim.get("start"), trim.get("end")) if trim and index == 1 else None,
                "active": self.active_lane == index}

    def _lane_info(self, src, runs):
        if not runs:
            return ["Not lined up", "Shown from 0:00"]
        r = runs[0]
        speed = (r["knots_v"][-1] - r["knots_v"][0]) / max(r["knots_t"][-1] - r["knots_t"][0], 1e-9)
        state = "Locked" if src.get("confirmed") else "Lined up, not locked"
        return [f"Starts at {clock(r['knots_v'][0], ms=True)}", f"Speed {(speed - 1) * 100:+.4f}%", state]

    def _refresh_lineup(self):
        """After any pin, end mark or trim: recompute, redraw both lanes, update the mix and panel."""
        if self.track2 is None or 1 not in self.lane_audio or self.track2 not in self.lane_audio:
            return
        res = lineup_job.solve(self.project, self.track2) if sync_pins.complete_pairs(
            lineup_job.state(project_store.source(self.project, self.track2))) else \
            {"pairs": 0, "segments": [], "problems": [], "runs": []}
        open_ = sync_pins.open_pair(lineup_job.state(project_store.source(self.project, self.track2)))
        if open_ is not None and not res["problems"]:
            res["problems"] = [f"Pin {open_[0] + 1} still needs its track {open_[1]} side"]
        self.lineup_result = res
        project_store.save(self.folder, self.project)
        s1 = project_store.source(self.project, 1)
        s2 = project_store.source(self.project, self.track2)
        r1, r2 = self._lane_runs(1), self._lane_runs(self.track2)
        p1, p2 = self.lane_audio[1][0], self.lane_audio[self.track2][0]
        self.timeline.lanes = [self._lane(1, s1, p1, r1, 0), self._lane(self.track2, s2, p2, r2, 1)]
        if self.mix is not None:
            sr = self.project["sample_rate"]
            self.mix.set_runs(0, r1)
            self.mix.set_runs(1, r2)
            total = max(run_map.end_time(r1, self.lane_audio[1][1].shape[0] / sr),
                        run_map.end_time(r2, self.lane_audio[self.track2][1].shape[0] / sr), 1.0)
            if int(total * sr) > self.mix.shape[0]:
                self.mix.shape = (int(total * sr), 2)
                self.timeline.total = total
            self.engine.seek(self.engine.pos)          # drop audio queued under the old lineup
        self.lineup.set_sources(self.project["sources"], self.track2)
        self.lineup.show_result(s2, res, lambda t: clock(t, ms=True))
        self._refresh_overlays()

    def _refresh_overlays(self):
        self.timeline.markers = self.project.get("markers", [])
        self.timeline.guidelines = lineup_job.guidelines(self.project) if self.project.get("matrix") else []
        self.timeline.update()

    def _lane_clicked(self, lane, t, t_src):
        if not self.project:
            return
        if self.mode != "lineup":
            self._seek(t)
            return
        self.active_lane = lane
        sid = 1 if lane == 0 else self.track2
        runs = self._lane_runs(sid)
        if not np.isfinite(t_src):
            self.status_label.setText("That spot is outside this source.")
            return
        if lane == 0:
            v = float(run_map.to_timeline(runs, np.array([t_src]))[0]) if runs else t_src
            self.cursors[0] = v
            self._seek(v)
        else:
            self.cursors[1] = t_src
            v = float(run_map.to_timeline(runs, np.array([t_src]))[0]) if runs else t_src
            if np.isfinite(v):
                self._seek(v)
        self._refresh_lineup()

    def _pin_key(self, lane):
        if self.mode == "lineup":
            self._lineup_request("pin", {"lane": lane})

    def _song_end_key(self, lane):
        if not self.project:
            return
        if self.mode == "lineup":
            self._lineup_request("end", {"lane": lane})
        elif lane == 1:
            self.undo.record(self.project)
            lineup_job.add_song_end(self.project, 1, self.engine.pos / self.project["sample_rate"])
            self._markers_changed()

    def _nudge(self, amount):
        if self.mode == "lineup":
            self._lineup_request("nudge", {"amount": amount})

    def _lineup_request(self, action, args):
        if not self.project or self.track2 is None:
            return
        src2 = project_store.source(self.project, self.track2)
        state = lineup_job.state(src2)
        sr = self.project["sample_rate"]
        if action == "pick":
            if args.get("source_id") and args["source_id"] != self.track2:
                self.track2 = args["source_id"]
                self.cursors[1] = None
                self._load_lanes()
            return
        if action == "match":
            self.match_on = args["on"]
            return
        if action in ("pin", "end"):
            lane = args["lane"]
            t = self.cursors[lane - 1]
            if t is None:
                self.status_label.setText(f"Click lane {lane} first, on the hit you want.")
                return
            self.undo.record(self.project)
            if action == "pin":
                i = sync_pins.add_pin(state, lane, t)
                pair = state["pairs"][i]
                if self.match_on and pair["t1"] is not None and pair["t2"] is not None:
                    self._match_pin(state, i)
            else:
                lineup_job.add_song_end(self.project, 1 if lane == 1 else self.track2, t)
                self._refresh_tracks()
            self._refresh_lineup()
        elif action == "nudge":
            lane = self.active_lane
            if self.cursors[lane] is None:
                return
            step = args["amount"] / 1000 if isinstance(args["amount"], float) else \
                (1 if args["amount"] == "+s" else -1) / sr
            self.cursors[lane] = max(0.0, self.cursors[lane] + step)
            self._refresh_lineup()
            self.timeline.center_on(self.cursors[0] if lane == 0 else
                                    float(run_map.to_timeline(self._lane_runs(self.track2),
                                                              np.array([self.cursors[1]]))[0]))
        elif action in ("goto_pin", "move_pin", "delete_pin"):
            i = args["index"]
            if i >= len(state["pairs"]):
                return
            pair = state["pairs"][i]
            if action == "goto_pin":
                self.cursors = {0: pair["t1"], 1: pair["t2"]}
                if pair["t1"] is not None:
                    self._seek(pair["t1"])
                    self.timeline.center_on(pair["t1"])
            else:
                self.undo.record(self.project)
                if action == "move_pin":
                    for lane in (1, 2):
                        if self.cursors[lane - 1] is not None:
                            sync_pins.move_pin(state, i, lane, self.cursors[lane - 1])
                else:
                    del state["pairs"][i]
            self._refresh_lineup()
        elif action == "trim":
            self.undo.record(self.project)
            which = args["which"]
            if which == "clear":
                lineup_job.set_trim(self.project, self.track2, start="clear", end="clear")
            elif self.cursors[1] is None:
                self.status_label.setText("Click lane 2 where the show starts or ends first.")
                return
            else:
                lineup_job.set_trim(self.project, self.track2, **{which: self.cursors[1]})
            self._refresh_lineup()
        elif action == "auto_place":
            folder, project, settings, sid = self.folder, self.project, self.settings, self.track2
            self._run("matrix_place", lambda ctx: matrix_job.place(ctx, folder, project, sid, settings),
                      f"Placing Source {sid} automatically")
        elif action == "auto_drift":
            if not src2.get("runs"):
                QMessageBox.information(self, "Line up", "Add a sync pin pair (or use Auto place) first.")
                return
            folder, project, settings, sid = self.folder, self.project, self.settings, self.track2
            self._run("matrix_track", lambda ctx: lineup_job.auto_drift(ctx, folder, project, sid, settings),
                      f"Following drift for Source {sid}")
        elif action == "lock":
            if not src2.get("runs"):
                QMessageBox.information(self, "Line up", "Line this source up first.")
                return
            lineup_job.lock(self.folder, self.project, self.track2)
            self.lineup.set_sources(self.project["sources"], self.track2)
            self._refresh_lineup()
            nxt = source_slots.next_to_align(self.project)
            self.status_label.setText(f"Source {self.track2} locked." +
                                      (f" Next: Source {nxt['id']}." if nxt else " Every source is locked: build it in Mix."))
        elif action == "reopen":
            source_slots.reopen(self.project, self.track2)
            project_store.save(self.folder, self.project)
            self.lineup.set_sources(self.project["sources"], self.track2)
            self._refresh_lineup()

    def _match_pin(self, state, i):
        """Move track 2's side of pair i to where the music best matches track 1's side."""
        sr = self.project["sample_rate"]
        pair = state["pairs"][i]
        others = [(p["t1"], p["t2"]) for k, p in enumerate(state["pairs"])
                  if k != i and p["t1"] is not None and p["t2"] is not None]
        speed = None
        if others:
            # the speed near this pin from the lineup without it
            near = min(others, key=lambda p: abs(p[1] - pair["t2"]))
            far = [p for p in others if p is not near]
            ref = min(far, key=lambda p: abs(p[1] - pair["t2"])) if far else None
            if ref and abs(ref[1] - near[1]) > 1.0:
                speed = (ref[0] - near[0]) / (ref[1] - near[1])
            else:
                speed = lineup_job.default_speed(project_store.source(self.project, self.track2))
        # track 1 is drawn through Source 1's own time; the match reads Source 1's audio
        r1 = self._lane_runs(1)
        t1_src = float(run_map.to_source(r1, np.array([pair["t1"]]))[0]) if r1 else pair["t1"]
        self.app.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            t2, sp, n = pin_match.refine(self.lane_audio[1][1], t1_src, self.lane_audio[self.track2][1],
                                         pair["t2"], sr, speed)
        finally:
            self.app.restoreOverrideCursor()
        if n < constants.PIN_MATCH_MIN_WINDOWS:
            self.status_label.setText(f"Pin {i + 1}: the music around here did not match clearly, so the pin "
                                      "stays where you clicked. Listen and nudge if needed, or pin a louder spot.")
            return
        moved = (t2 - pair["t2"]) * 1000
        pair["t2"] = t2
        self.cursors[1] = t2
        if speed is None and sp:
            state["speed_hint"] = sp
        extra = f" Speed from this pin: {(sp - 1) * 100:+.2f}%." if speed is None and sp else ""
        self.status_label.setText(f"Pin {i + 1}: track 2 side moved {moved:+.1f} ms to match track 1 "
                                  f"({n} one-second windows agree).{extra}")

    def _pin_moved(self, lane, index, t_src):
        if self.mode != "lineup" or self.track2 is None:
            return
        state = lineup_job.state(project_store.source(self.project, self.track2))
        pins_on_lane = [i for i, p in enumerate(state["pairs"]) if p[f"t{lane + 1}"] is not None]
        if index >= len(pins_on_lane):
            return
        self.undo.record(self.project)
        if lane == 0:
            runs = self._lane_runs(1)
            t_src = float(run_map.to_timeline(runs, np.array([t_src]))[0]) if runs else t_src
        sync_pins.move_pin(state, pins_on_lane[index], lane + 1, t_src)
        self._refresh_lineup()

    def _solo_changed(self, which):
        self.solo = which
        if self.mix is not None:
            self.mix.set_gains({"1": (1.0, 0.0), "2": (0.0, 1.0), "both": (0.5, 0.5)}[which])
            self.engine.seek(self.engine.pos)

    def _matrix_request(self, action, args):
        folder, settings, project = self.folder, self.settings, self.project
        sid = args.get("source_id")
        if action == "gaps":
            self._run("matrix_gaps", lambda ctx: matrix_job.measure_master_gaps(ctx, folder, project, settings),
                      "Measuring gaps between Source 1 files")
        elif action == "modes":
            project["matrix_settings"]["blend_modes"] = args["modes"]
        elif action == "layer":
            project_store.source(project, sid)["layer"] = args["layer"]
        elif action == "crossover":
            project["matrix_settings"]["crossover"] = {"points_hz": args["points_hz"], "band_sources": args["band_sources"]}
        elif action == "gap_range":
            if self.timeline.selection:
                project["matrix_settings"].setdefault("gap_ranges", []).append(list(self.timeline.selection))
            else:
                QMessageBox.information(self, "Mix", "Shift+drag on the timeline over the stretch first.")
        elif action == "steady":
            ms = project["matrix_settings"]
            ms["steady_override"] = args["source_id"] is not None
            ms["steady_source"] = args["source_id"]
        elif action == "build":
            self._run("matrix_build", lambda ctx: matrix_job.build(ctx, folder, project, settings)["output"],
                      "Building the matrix")
            return
        project_store.save(folder, project)

    def _done_matrix_place(self, _):
        if self.mode == "lineup":
            self._show_lanes()
        self.status_label.setText("Placed automatically. Check it by ear, then pin where it is off.")

    def _done_matrix_track(self, drift):
        if self.mode == "lineup":
            self._show_lanes()
        self.status_label.setText(f"Drift followed: {drift.get('confident_pct')}% of windows locked on.")

    def _done_matrix_gaps(self, _):
        self._show_mix_panel()

    def _done_matrix_build(self, out):
        self.status_label.setText("Matrix built. Clean up and Tracks now play it.")
        self._set_mode("cleanup")
        self._load_audio(out)

    # Clean up: stages
    def _source_changed(self, sid):
        self.current_source = sid
        self._refresh_chain_list()
        if self.current_stage:
            self._select_stage(self.current_stage)

    def _select_stage(self, stage_id):
        self.current_stage = stage_id
        if not self.project:
            return
        if stage_id == "matrix":
            self._set_mode("lineup")
            self.lineup_tabs.setCurrentIndex(1)
            return
        module = stage_registry.by_id(stage_id)
        store = self._store_for(module)
        values = stage_registry.values(store, module)
        note = self.chain.errors.get(stage_id, "") if self.chain else ""
        self.cleanup.stage.show_stage(module.SPEC, values, note)
        if module.SPEC.id == "param_eq":
            self._sync_eq_handles(values)

    def _store_for(self, module):
        if module.SPEC.tier == "live":
            return self.project.setdefault("live", {})
        src = project_store.source(self.project, self.current_source)
        return src.setdefault("repair", {})

    def _param_changed(self, stage_id, key, value):
        if not self.project:
            return
        if not self._batch:
            self.undo.record(self.project)
        module = stage_registry.by_id(stage_id)
        store = self._store_for(module)
        store.setdefault(stage_id, {})[key] = value
        project_store.save(self.folder, self.project)
        if module.SPEC.tier == "live":
            if self.chain is not None:
                ctx = {"reference_fir": self.reference_firs.get("live")}
                self.engine.update_stage(self.project["live"], stage_id, self.project["sample_rate"], ctx)
            if key == "enabled":
                self._refresh_chain_list()
            if (stage_id == "problem_bands" and key.endswith("_mode") and value != "Off" and self.job is None
                    and not stage_problem_bands.measured(stage_registry.values(store, module), key[:-5])):
                self._measure_band_levels(stage_registry.values(store, module))
            if stage_id == "param_eq":
                if key.startswith("band") and not self._batch:
                    self.spectrum.selected = int(key[4:key.index("_")])
                self._sync_eq_handles(stage_registry.values(store, module))
        else:
            self.cleanup.chain_list.set_status(stage_id, "rendering")
            if key == "enabled":
                self._refresh_chain_list()
            if self.project.get("matrix") and stage_id == "speed":
                self.status_label.setText("Speed changes move this source's lineup pins: re-check it in Line up.")
            self.lane_audio.pop(self.current_source, None)
            self._schedule_repair()

    # parametric EQ on the spectrum
    def _sync_eq_handles(self, values):
        bands = [{"index": i, "type": values[f"band{i}_type"], "hz": float(values[f"band{i}_hz"]),
                  "gain": float(values[f"band{i}_gain_db"]), "q": float(values[f"band{i}_q"])}
                 for i in range(stage_param_eq.BAND_COUNT)]
        self.spectrum.set_bands(bands, bool(values.get("enabled")))
        if self.current_stage == "param_eq":
            self.cleanup.stage.set_group_titles([_band_title(b) for b in bands])

    def _eq_values(self):
        return stage_registry.values(self.project.get("live"), stage_param_eq)

    def _eq_set(self, i, fields, record=True):
        """Change one band's fields ({"type", "hz", "gain", "q"}) as one undo step, and show it."""
        if not self.project:
            return
        keys = {"type": f"band{i}_type", "hz": f"band{i}_hz", "gain": f"band{i}_gain_db", "q": f"band{i}_q"}
        if record:
            self.undo.record(self.project)
        self._batch = True
        try:
            for k, v in fields.items():
                self._param_changed("param_eq", keys[k], round(v, 3) if isinstance(v, float) else v)
        finally:
            self._batch = False
        self.spectrum.selected = i
        if self.current_stage == "param_eq":
            values = self._eq_values()
            for k in fields:
                self.cleanup.stage.set_value(keys[k], values[keys[k]])
            self.cleanup.stage.open_group(i)
        self._sync_eq_handles(self._eq_values())

    def _eq_dragged(self, idx, hz, gain):
        # one undo step per drag: the first move of a drag records it
        first = self._eq_drag != idx
        self._eq_drag = idx
        fields = {"hz": round(hz, 1)}
        if self._eq_values()[f"band{idx}_type"] not in ("Hi-pass", "Lo-pass", "Notch"):
            fields["gain"] = round(gain, 1)
        self._eq_set(idx, fields, record=first)

    def _eq_q(self, idx, q):
        # wheel ticks close together are one undo step
        now = time.monotonic()
        first = now - self._eq_wheel_at > 1.0
        self._eq_wheel_at = now
        self._eq_set(idx, {"q": q}, record=first)

    def _eq_selected(self, idx):
        self._eq_drag = None
        if self.current_stage != "param_eq":
            self._select_stage("param_eq")
        self.spectrum.selected = idx
        self.cleanup.stage.open_group(idx)
        self.spectrum.update()

    def _eq_group_opened(self, idx):
        if self.current_stage == "param_eq":
            self.spectrum.selected = idx
            self.spectrum.update()

    def _eq_added(self, hz, gain):
        values = self._eq_values()
        free = next((i for i in range(stage_param_eq.BAND_COUNT) if values[f"band{i}_type"] == "Off"), None)
        if free is None:
            self.status_label.setText("All 16 EQ bands are in use. Right-click a point to turn one off.")
            return
        if self.current_stage != "param_eq":
            self._select_stage("param_eq")
        self._eq_set(free, {"type": "Bell", "hz": round(hz, 1), "gain": round(gain, 1), "q": 1.0})
        if not values.get("enabled"):
            self._param_changed("param_eq", "enabled", True)
            self._select_stage("param_eq")
            self.cleanup.stage.open_group(free)

    def _stage_action(self, stage_id, action):
        sr = self.project["sample_rate"] if self.project else 0
        module = stage_registry.by_id(stage_id)
        values = stage_registry.values(self._store_for(module), module)
        if stage_id == "speed":
            src_audio = working_file.open_read(import_job.working_path(project_store.cache_dir(self.folder),
                                                                       self.current_source))
            if action == "detect_reference":
                ref = values.get("reference_file")
                if not ref:
                    QMessageBox.information(self, "Speed", "Choose a reference recording first.")
                    return

                def work(_ctx):
                    from aud_2_sbd.core import input_decode
                    r = input_decode.decode_to_array(ref, sr, 2)
                    return speed_estimate.from_reference(src_audio, sr, r, sr)
                self._run("speed", work, "Measuring speed against the reference")
            else:
                self._run("speed", lambda _ctx: speed_estimate.from_tuning(src_audio, sr), "Estimating tuning")
        elif stage_id == "azimuth":
            path = self._stage_input_path("azimuth")
            self._run("azimuth", lambda _ctx: stage_azimuth.detect(working_file.open_read(path), sr), "Measuring azimuth")
        elif stage_id == "noise":
            sel = self.timeline.selection
            if not sel:
                QMessageBox.information(self, "Noise", "Shift+drag on the timeline over a stretch that is only noise.")
                return
            self._param_changed("noise", "profile_start_s", round(sel[0], 3))
            self._param_changed("noise", "profile_end_s", round(sel[1], 3))
            self._select_stage("noise")
        elif stage_id == "reference_match":
            ref = values.get("reference_file")
            if not ref or not self.engine.length:
                QMessageBox.information(self, "Reference match", "Choose a reference recording, and wait for the render.")
                return
            proc = self.engine.processed

            def work(_ctx):
                from aud_2_sbd.core import input_decode
                r = input_decode.decode_to_array(ref, sr, 2)
                f, db = stage_reference_match.curve(proc, r, sr, sr, values)
                return stage_reference_match.fir(f, db, sr), f, db
            self._run("refmatch", work, "Measuring the reference curve")
        elif stage_id == "problem_bands":
            self._measure_band_levels(values)
        elif stage_id == "loudness":
            proc, live = self.engine.processed, copy.deepcopy(self.project.get("live"))
            ctx_fir = {"reference_fir": self.reference_firs.get("live")}
            self._run("loudness", lambda ctx: export_render.measure(proc, sr, live, ctx_fir, ctx.progress),
                      "Measuring loudness")

    def _measure_band_levels(self, values):
        if self.engine.processed is None:
            QMessageBox.information(self, "Problem bands", "Wait for the render, then Measure again.")
            return
        proc, sr = self.engine.processed, self.project["sample_rate"]
        self._run("bandlevels", lambda _ctx: analyze_bands.levels(proc, sr, values), "Measuring band levels")

    def _done_bandlevels(self, band_levels):
        """One undo step; the stage's thresholds follow the new levels at once."""
        self.undo.record(self.project)
        self._batch = True
        try:
            for k, v in analyze_bands.as_stage_values(band_levels).items():
                self._param_changed("problem_bands", k, v)
        finally:
            self._batch = False
        if self.current_stage == "problem_bands":
            self._select_stage("problem_bands")
        self.status_label.setText("Band levels measured. Problem bands now acts relative to this recording.")

    def _stage_input_path(self, stage_id):
        if self.repair_result:
            order = ["input"] + [m.SPEC.id for m in stage_registry.repair_stages(self.ai_build)]
            prev = "input"
            for sid in order[1:]:
                if sid == stage_id:
                    break
                if sid in self.repair_result["stages"]:
                    prev = sid
            return self.repair_result["stages"][prev]
        return str(import_job.working_path(project_store.cache_dir(self.folder), self.current_source))

    def _done_speed(self, result):
        QMessageBox.information(self, "Speed", f"{result['method']}: the source runs fast by {result['cents']:.1f} cents."
                                + ("" if "confidence" not in result else
                                   f"\nMatch {result['confidence']:.2f}, best other spot {result['uniqueness']:.2f}.")
                                + "\nThe slider is filled in. Nothing else changed.")
        self._param_changed("speed", "cents", round(result["cents"], 1))
        self._select_stage("speed")

    def _done_azimuth(self, delay):
        self._param_changed("azimuth", "delay_samples", round(float(delay), 2))
        self._select_stage("azimuth")

    def _done_refmatch(self, result):
        taps, f, db = result
        self.reference_firs["live"] = taps
        self.project.setdefault("reference_curve", {})["db_at"] = [[float(a), float(b)] for a, b in zip(f[::8], db[::8])]
        project_store.save(self.folder, self.project)
        self._rebuild_chain()
        self.status_label.setText("Reference curve measured. Reference match is ready.")

    def _done_loudness(self, lufs):
        if np.isfinite(lufs):
            self._param_changed("loudness", "measured_lufs", round(float(lufs), 1))
            if self.current_stage == "loudness":
                self._select_stage("loudness")

    # delta listen
    def _delta_toggled(self, stage_id, on):
        module = stage_registry.by_id(stage_id)
        self.delta = (stage_id, module.SPEC.tier) if on else None
        self._apply_delta()

    def _apply_delta(self):
        self.engine.delta_stage = None
        if self.delta is None:
            path = self._result_path()
            if path and self.mode != "lineup":
                self._load_audio(path)
            return
        sid, tier = self.delta
        if tier == "live":
            self.engine.delta_stage = sid
        elif self.repair_result and sid in self.repair_result["stages"]:
            before = working_file.open_read(self._stage_input_path(sid))
            after = working_file.open_read(self.repair_result["stages"][sid])
            self.engine.set_sources(playback_engine.DiffArray(before, after), self.engine.original,
                                    self.project["sample_rate"])

    def _toggle_delta_key(self):
        if self.current_stage and self.current_stage != "matrix":
            on = self.delta is None or self.delta[0] != self.current_stage
            self._delta_toggled(self.current_stage, on)

    # transport
    def play_pause(self):
        if not self.engine.length:
            return
        if self.engine.playing:
            self.engine.pause()
        else:
            try:
                self.engine.play()
            except Exception as e:  # noqa: BLE001 - no audio device is a message, not a crash
                QMessageBox.warning(self, "Playback", f"Could not open the audio device:\n{e}")
        self.transport.set_playing(self.engine.playing)

    def stop(self):
        self.engine.stop()
        self.transport.set_playing(False)

    def _seek(self, seconds):
        if self.project:
            self.engine.seek(int(seconds * self.project["sample_rate"]))
            self.timeline.set_playhead(seconds)

    def _loop_changed(self, loop):
        if not self.project:
            return
        sr = self.project["sample_rate"]
        if loop:
            self.engine.set_loop(int(loop[0] * sr), int(loop[1] * sr))
            self.transport.loop_btn.setChecked(True)
            self._preview()
        else:
            self.engine.set_loop(None, None)

    def _loop_toggled(self, on):
        if not on:
            self.engine.set_loop(None, None)
        elif self.timeline.loop:
            self._loop_changed(self.timeline.loop)

    def _ab_toggled(self, original):
        if original and self.engine.level_match:
            self.engine.update_ab_gain()
        self.engine.ab_original = original

    def play_span(self, start_s, seconds):
        """Play a stretch and stop after it (export's title check)."""
        self._seek(start_s)
        self.timeline.center_on(start_s)
        if not self.engine.playing:
            self.play_pause()
        self.stop_at = start_s + seconds

    def _tick(self):
        if not self.project or not self.engine.length:
            return
        sr = self.project["sample_rate"]
        pos = self.engine.pos / sr
        if self.stop_at is not None and pos >= self.stop_at:
            self.stop_at = None
            self.engine.pause()
        self.timeline.follow = self.engine.playing
        if self.engine.playing or abs(self.timeline.playhead - pos) > 1e-3:
            self.timeline.set_playhead(pos)
        self.transport.set_position(pos, self.engine.length / sr)
        self.transport.set_playing(self.engine.playing)
        note = self.engine.watchdog()
        if note:
            self.status_label.setText(note)
        if self.engine.last_error:
            self.status_label.setText(self.engine.last_error)
            self.engine.last_error = None
        if self.engine.playing:
            self.meters.update_from(self.engine.meter_out)
            if self.mode == "cleanup":
                self.spectrum.feed(self.engine.spectrum_in, self.engine.spectrum_out, sr)

    # tracks
    def add_marker(self):
        if not self.project:
            return
        self.undo.record(self.project)
        split_markers.add(self.project["markers"], self.engine.pos / self.project["sample_rate"])
        self._markers_changed()

    def _remove_marker(self, idx):
        self.undo.record(self.project)
        markers = self.project["markers"]
        m = markers[idx]
        if m.get("from_end"):
            # a marker made from a song end goes away with that end mark
            for src in self.project["sources"]:
                ends = src.get("track_ends") or []
                for k, t in enumerate(list(ends)):
                    v = t if src["id"] == 1 else lineup_job.to_timeline(self.project, src["id"], t)
                    if v is not None and abs(v - m["t"]) <= constants.TRACK_END_MERGE_S:
                        ends.pop(k)
                        break
            lineup_job.refresh_markers(self.project)
        else:
            split_markers.remove(markers, idx)
        self._markers_changed()

    def _marker_moved(self, idx, t):
        self.undo.record(self.project)
        m = self.project["markers"][idx]
        m.pop("from_end", None)            # moved by hand: it is the user's marker now
        split_markers.move(self.project["markers"], idx, t)
        self._markers_changed()

    def _markers_changed(self):
        split_markers.renumber(self.project["markers"])
        project_store.save(self.folder, self.project)
        self._refresh_tracks()
        self._refresh_overlays()

    def _refresh_tracks(self):
        if not self.project:
            return
        early = {}
        if self.project.get("matrix"):
            ends = lineup_job.song_ends(self.project)
            for i, m in enumerate(self.project["markers"]):
                for e in ends:
                    if abs(e["t"] - m["t"]) <= constants.TRACK_END_MERGE_S and e["early"]:
                        early[i] = e["early"]
        self.tracks.set_markers(self.project["markers"], self.project.get("splits_enabled"), early)

    def _splits_toggled(self, on):
        if self.project:
            self.project["splits_enabled"] = on
            project_store.save(self.folder, self.project)

    # undo
    def do_undo(self):
        if self.project and self.undo.undo(self.project):
            self._after_history()

    def do_redo(self):
        if self.project and self.undo.redo(self.project):
            self._after_history()

    def _after_history(self):
        project_store.save(self.folder, self.project)
        self._rebuild_chain()
        self._refresh_chain_list()
        if self.current_stage and self.current_stage != "matrix":
            self._select_stage(self.current_stage)
        self._sync_eq_handles(self._eq_values())
        self._markers_changed()
        if self.mode == "lineup":
            self._refresh_lineup()
        else:
            self._schedule_repair()

    # analysis
    def analyze(self):
        path = self._result_path() if self.project else None
        if not path:
            return
        sr = self.project["sample_rate"]
        pb = dict((self.project.get("live") or {}).get("problem_bands", {}))
        self._run("analyze", lambda ctx: analyze_job.run(ctx, path, sr, problem_band_values=pb), "Analyzing")

    def _done_analyze(self, report):
        self.report = report
        self.spectrum.markers = [r["hz"] for r in report.get("resonances", [])]
        d = AnalyzeDialog(report, self)
        d.apply_suggestion.connect(self._apply_suggestion)
        d.apply_all.connect(self._apply_all_suggestions)
        d.exec()

    def _apply_all_suggestions(self, suggestions):
        """Every suggestion as one undo step."""
        self._apply_suggestions(suggestions)
        self.status_label.setText(f"Applied {len(suggestions)} suggestions. One Undo reverses them all.")

    def _apply_suggestion(self, s):
        self._apply_suggestions([s])
        self.status_label.setText(f"Applied: {s['title']}")

    def _apply_suggestions(self, suggestions):
        """Apply suggestions as a single undo step."""
        self.undo.record(self.project)
        self._batch = True
        try:
            for s in suggestions:
                self._apply_one(s)
        finally:
            self._batch = False
        self._refresh_chain_list()

    def _apply_one(self, s):
        stage = s["stage"]
        changes = dict(s["changes"])
        notch = changes.pop("_add_notch", None)
        if notch:
            store = self.project.setdefault("live", {}).setdefault("param_eq", {})
            merged = stage_registry.values(self.project["live"], stage_param_eq)
            merged.update(store)
            idx = stage_param_eq.add_notch(merged, notch["hz"], notch["gain_db"], notch["q"])
            if idx is None:
                QMessageBox.information(self, "Parametric EQ", "All 16 bands are in use.")
                return
            store.update({k: merged[k] for k in (f"band{idx}_type", f"band{idx}_hz", f"band{idx}_gain_db", f"band{idx}_q")})
            store["enabled"] = True
            self._rebuild_chain()
        changes.setdefault("enabled", True)
        for k, v in changes.items():
            self._param_changed(stage, k, v)

    # matrix project creation
    def create_matrix(self):
        d = CreateMatrixDialog(self)
        if not d.exec():
            return
        v = d.values()
        folder = project_store.project_dir(v["name"])
        if project_store.exists(folder):
            QMessageBox.information(self, constants.APP_NAME, "A project with that name exists, opening it instead.")
            self._open(folder)
            return
        project = project_store.new_project(v["name"])
        project["matrix"] = True
        project["sources"][0]["type"] = v["sources"][0]["type"]
        for s in v["sources"][1:]:
            source_slots.add_slot(project, s["type"])
        project_store.save(folder, project)
        self.folder, self.project = folder, project

        def work(ctx):
            n = len(v["sources"])
            for i, s in enumerate(v["sources"], start=1):
                sub = job_runner.JobContext(on_progress=lambda f, i=i: ctx.progress((i - 1 + f) / n),
                                            on_status=ctx.status)
                import_job.run(sub, folder, project, i, s["paths"], "join")
        self._run("import", work, "Importing sources")

    # export
    def export(self):
        if not self.project:
            return
        if self.mode == "lineup":
            self._set_mode("tracks")
        total = self.engine.length / self.project["sample_rate"] if self.engine.length else 0.0
        d = ExportDialog(self.project, total, self)
        d.play_from.connect(self.play_span)
        d.stop_playback.connect(lambda: (self.engine.pause(), setattr(self, "stop_at", None)))
        if not d.exec():
            return
        self.undo.record(self.project)
        d.apply_to(self.project)
        project_store.save(self.folder, self.project)
        self._markers_changed()
        opts = d.values()
        name = project_store.safe_name(opts["name"])
        ext = ".flac" if opts["format"] == "FLAC" else ".wav"
        clash = [p for p in (self.folder / f"{name}{ext}", self.folder / name, self.folder / f"{name}.txt") if p.exists()]
        if clash:
            answer = QMessageBox.question(self, "Export", f"{name} already exists. Overwrite it?\n"
                                          "No lets you pick a new name.")
            if answer != QMessageBox.StandardButton.Yes:
                new, ok = QInputDialog.getText(self, "Export", "New output name", text=name + " 2")
                if not ok or not new:
                    return
                opts["name"] = new
            else:
                opts["overwrite"] = True
        project, folder, settings = self.project, self.folder, self.settings
        self._run("export", lambda ctx: export_job.run(ctx, folder, project, settings, opts), "Exporting")

    def _done_export(self, written):
        QMessageBox.information(self, "Export", "Written:\n" + "\n".join(str(p) for p in written))

    # presets and preferences
    def _fill_presets(self):
        self.preset_menu.clear()
        for name, preset in presets.all_presets().items():
            a = QAction(name, self)
            a.triggered.connect(lambda _=False, p=preset: self._load_preset(p))
            self.preset_menu.addAction(a)

    def _load_preset(self, preset):
        if not self.project:
            return
        self.undo.record(self.project)
        presets.apply(self.project, self.current_source, preset)
        project_store.save(self.folder, self.project)
        self._rebuild_chain()
        self._refresh_chain_list()
        self._schedule_repair()

    def save_preset(self):
        if not self.project:
            return
        name, ok = QInputDialog.getText(self, "Save preset", "Preset name")
        if ok and name:
            presets.save_user_preset(name, self.project, self.current_source)

    def preferences(self):
        cache = project_store.cache_dir(self.folder) if self.folder else None
        size = repair_cache.size_bytes(cache) / 1e9 if cache else 0.0
        d = PreferencesDialog(self.settings, playback_engine.list_devices(), size, self.ai_build, self)
        d.clear_cache.connect(lambda: self._clear_cache(cache))
        d.test_demucs.connect(lambda cfg: self._test_demucs(cfg, d))
        if d.exec():
            d.apply_to(self.settings)
            app_settings.save(self.settings)
            self.dark = themes.apply(self.app, self.settings["theme"])
            self.spectrum.dark = self.dark
            self.spectrum.update()
            self.timeline.update()
            self.engine.stop()
            self.engine.device = self.settings.get("audio_device")

    def _clear_cache(self, cache):
        if cache is None:
            return
        self.stop()
        repair_cache.clear(cache)
        QMessageBox.information(self, "Cache", "Cleared. Reopen the project to rebuild its working files.")

    def _test_demucs(self, cfg, dialog):
        dialog.test_result.setText("Running...")
        model = self.settings.get("demucs", {}).get("model", "htdemucs")
        self._demucs_dialog = dialog
        self._run("demucs_test", lambda _ctx: demucs_external.test(cfg["command"], cfg["env"], model),
                  "Testing external Demucs")

    def _done_demucs_test(self, r):
        text = (f"{'Worked' if r['ok'] else 'Failed'}: {r['seconds']:.1f} s for 10 s of audio "
                f"({r['speed_x']:.1f}x real time). Device: {r['device']}")
        if getattr(self, "_demucs_dialog", None):
            self._demucs_dialog.test_result.setText(text if r["ok"] else text + "\n" + r["log"][-400:])

    def closeEvent(self, e):
        self.engine.shutdown()
        if self.job:
            self.job[1].cancel()
        super().closeEvent(e)


def _scroll(widget):
    s = QScrollArea()
    s.setWidget(widget)
    s.setWidgetResizable(True)
    return s


def _band_title(b):
    """A band's toolbox title, so every band can be read without opening it."""
    if b["type"] == "Off":
        return f"Band {b['index'] + 1}: off"
    hz = f"{b['hz'] / 1000:.2f} kHz" if b["hz"] >= 1000 else f"{b['hz']:.0f} Hz"
    gain = "" if b["type"] in ("Hi-pass", "Lo-pass", "Notch") else f" {b['gain']:+.1f} dB"
    return f"Band {b['index'] + 1}: {b['type']} {hz}{gain} Q {b['q']:.2f}"
