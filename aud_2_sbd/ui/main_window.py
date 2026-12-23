"""Main window: five steps across the top (Add audio, Line up, Clean up, Tracks, Export), one page
per step, Back and Next at the bottom.

Owns the project, the jobs, playback and undo; the pages draw and emit what the user did. Clean up
and Tracks play what is heard: the repair output, or the built blend for several recordings, with the
per-track shaping on it. What belongs to one feature sits in its own part: window_recordings.py,
window_set.py and window_tracks.py.
"""
import copy
import time
from pathlib import Path

import numpy as np
from PyQt6.QtCore import QObject, QTimer, pyqtSignal
from PyQt6.QtGui import QAction, QKeySequence, QShortcut
from PyQt6.QtWidgets import (QFileDialog, QHBoxLayout, QInputDialog, QLabel, QMainWindow, QMessageBox,
                             QProgressBar, QPushButton, QStackedWidget, QStatusBar, QVBoxLayout, QWidget)

from aud_2_sbd import constants
from aud_2_sbd.core import (analyze_bands, app_settings, cache_manager, demucs_external, eq_response, export_render, goal_controls,
                            live_chain, original_copy, presets, project_store, repair_cache, safe_filename, source_slots,
                            speed_estimate, split_markers, stage_azimuth, stage_graphic_eq, stage_param_eq,
                            stage_problem_bands, stage_reference_match, stage_registry, stage_stems, waveform_pyramid,
                            working_file)
from aud_2_sbd.core.undo_history import UndoHistory
from aud_2_sbd.jobs import analyze_job, card_job, export_job, import_job, job_runner, lineup_job, matrix_job
from aud_2_sbd.jobs import playback_engine, repair_job, set_job, shape_job, template_job
from aud_2_sbd.ui import themes
from aud_2_sbd.ui.add_files_dialog import AddFilesDialog
from aud_2_sbd.ui.analyze_dialog import AnalyzeDialog
from aud_2_sbd.ui.eq_curve import FREQS
from aud_2_sbd.ui.manual_lineup_dialog import ManualLineupDialog
from aud_2_sbd.ui.page_add import AddPage, media_in
from aud_2_sbd.ui.page_cleanup import CleanupPage
from aud_2_sbd.ui.page_export import ExportPage
from aud_2_sbd.ui.page_lineup import LineupPage
from aud_2_sbd.ui.page_tracks import TracksPage
from aud_2_sbd.ui.paste_titles_dialog import PasteTitlesDialog
from aud_2_sbd.ui.preferences_dialog import PreferencesDialog
from aud_2_sbd.ui.step_bar import STEPS, StepBar
from aud_2_sbd.ui.window_recordings import RecordingsPart
from aud_2_sbd.ui.window_set import SetPart
from aud_2_sbd.ui.window_tracks import TracksPart

ADD, LINEUP, CLEANUP, TRACKS, EXPORT = range(5)


class Bridge(QObject):
    progress = pyqtSignal(float)
    status = pyqtSignal(str)
    done = pyqtSignal(str, object)
    error = pyqtSignal(str, str)
    pyramid = pyqtSignal(str, object)        # audio path, Pyramid


class MainWindow(RecordingsPart, SetPart, TracksPart, QMainWindow):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.settings = app_settings.load()
        self.dark = themes.apply(app, self.settings.get("theme", "System"))
        self.ai_build = stage_stems.available()
        self.setWindowTitle(constants.APP_NAME + (" (AI)" if self.ai_build else ""))
        self.resize(1440, 920)
        self.project = None
        self.folder = None
        self.undo = UndoHistory()
        self.engine = playback_engine.PlaybackEngine()
        self.engine.device = self.settings.get("audio_device")
        self.chain = None
        self.repair_result = None
        self.result_path = None
        self.current_stage = None
        self.current_source = 1
        self.delta = None
        self.job = None
        self.queue = []                      # jobs that wait for the running one: (name, fn, label, on_done)
        self.shaped = None                   # (audio it was made from, audio with the per-track shaping)
        self.on_done = {}
        self.reference_firs = {}
        self.pyramids = {}
        self.step = ADD
        self.stop_at = None
        self._batch = False
        self._editing = None                 # (what, since) of the drag in progress: one undo step per drag
        self._eq_wheel_at = 0.0
        self.graphic_measurer = eq_response.GraphicMeasurer()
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
        self.curve_timer = QTimer(self)
        self.curve_timer.setSingleShot(True)
        self.curve_timer.timeout.connect(self._update_graphic_curve)
        self.ui_timer = QTimer(self)
        self.ui_timer.timeout.connect(self._tick)
        self.ui_timer.start(33)
        self._go(ADD)

    # ------------------------------------------------------------------ layout
    def _build_ui(self):
        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(16, 10, 16, 10)
        bar = QHBoxLayout()
        name = QLabel(constants.APP_NAME)
        name.setStyleSheet("font-size: 17px; font-weight: 700;")
        bar.addWidget(name)
        self.project_label = QLabel("No project open")
        self.project_label.setEnabled(False)
        bar.addWidget(self.project_label)
        bar.addStretch(1)
        for label, fn in (("Undo", self.do_undo), ("Redo", self.do_redo), ("New project", self.new_project),
                          ("Open project", self.open_project), ("Settings", self.preferences)):
            b = QPushButton(label)
            b.setMinimumHeight(34)
            b.clicked.connect(fn)
            bar.addWidget(b)
        root.addLayout(bar)
        self.steps = StepBar()
        self.steps.step_clicked.connect(self._go)
        root.addWidget(self.steps)

        self.pages = QStackedWidget()
        self.add_page = AddPage()
        self.add_page.start.connect(self._start_project)
        self.add_page.add_disc.connect(self.add_files)
        self.add_page.add_recording.connect(self.add_recording)
        self.add_page.edited.connect(self._recording_edited)
        self.add_page.repairs.connect(self._repairs)
        self.add_page.songs.connect(self._songs)
        self.add_page.pitch.connect(self._pitch)
        self.lineup_page = LineupPage()
        self.lineup_page.auto_lineup.connect(self.auto_lineup)
        self.lineup_page.build_blend.connect(self.build_blend)
        self.lineup_page.fix_by_hand.connect(self.fix_by_hand)
        self.lineup_page.play_at.connect(self._play_at)
        self.lineup_page.steady_changed.connect(self._steady_changed)
        self.lineup_page.layer_changed.connect(self._layer_changed)
        self.lineup_page.layer_mode.connect(self._layer_mode)
        sp = self.lineup_page.set_panel
        sp.measure.connect(self._match_songs)
        sp.changed.connect(self._set_changed)
        sp.songs.connect(self._songs)
        sp.renames.connect(self._renames)
        sp.pair_by_hand.connect(self._pair_by_hand)
        sp.measure_again.connect(self._match_again)
        self.cleanup_page = CleanupPage()
        cp = self.cleanup_page
        cp.suggest.clicked.connect(self.suggest)
        cp.goals.changed.connect(self._goal_changed)
        cp.eq.graphic.changed.connect(self._graphic_changed)
        cp.eq.parametric.band_changed.connect(self._eq_band_changed)
        cp.eq.parametric.add_band.connect(lambda: self._eq_added(1000.0, 0.0))
        cp.eq.flat.clicked.connect(self._eq_flat)
        cp.eq.release.changed.connect(self._release_eq_changed)
        cp.eq.release.measure.connect(self._measure_release_eq)
        graph = cp.eq.parametric.graph
        graph.dark = self.dark
        graph.band_dragged.connect(self._eq_dragged)
        graph.band_q.connect(self._eq_q)
        graph.band_added.connect(self._eq_added)
        graph.band_off.connect(lambda i: self._eq_set(i, {"type": "Off"}))
        cp.chain.chain_list.stage_selected.connect(self._select_stage)
        cp.chain.chain_list.stage_toggled.connect(lambda sid, on: self._param_changed(sid, "enabled", on))
        cp.chain.chain_list.source_changed.connect(self._source_changed)
        cp.chain.analyze.clicked.connect(self.analyze)
        cp.chain.stage.changed.connect(self._param_changed)
        cp.chain.stage.action.connect(self._stage_action)
        cp.chain.stage.delta_toggled.connect(self._delta_toggled)
        self.tracks_page = TracksPage()
        tp = self.tracks_page
        tp.add_split.connect(self.add_marker)
        tp.remove_split.connect(self._remove_marker)
        tp.title_changed.connect(self._title_changed)
        tp.hear_split.connect(lambda t: self.play_span(max(t - 3.0, 0.0), 6.0))
        tp.paste_titles.connect(self._paste_titles)
        tp.splits_toggled.connect(self._splits_toggled)
        tp.load_points.connect(self._load_points)
        tp.trim_start.connect(self._trim_start)
        tp.repairs.connect(self._repairs_from_tracks)
        tp.details.connect(self._track_details)
        tp.flag_changed.connect(self._track_flag)
        tp.shape_changed.connect(self._shape_changed)
        for listen in (cp.listen, tp.listen):
            listen.play_pause.connect(self.play_pause)
            listen.loop_toggled.connect(self._loop_toggled)
            listen.timeline.seek.connect(self._seek)
            listen.timeline.lane_clicked.connect(lambda _lane, t, _ts: self._seek(t))
            listen.timeline.loop_changed.connect(self._loop_changed)
            listen.timeline.marker_moved.connect(self._marker_moved)
        cp.listen.compare.connect(self._ab_toggled)
        cp.listen.removed_toggled.connect(self._removed_toggled)
        self.export_page = ExportPage()
        self.export_page.play_from.connect(self.play_span)
        self.export_page.stop_playback.connect(lambda: (self.engine.pause(), setattr(self, "stop_at", None)))
        self.export_page.export.connect(self.export)
        self.export_page.check_loudness.connect(self._check_loudness)
        for p in (self.add_page, self.lineup_page, self.cleanup_page, self.tracks_page, self.export_page):
            self.pages.addWidget(p)
        root.addWidget(self.pages, 1)

        nav = QHBoxLayout()
        self.back = QPushButton("Back")
        self.back.setMinimumSize(110, 42)
        self.back.clicked.connect(lambda: self._go(self._prev_step()))
        self.next = QPushButton("Next")
        self.next.setMinimumSize(200, 42)
        self.next.setDefault(True)
        self.next.clicked.connect(self._next)
        nav.addWidget(self.back)
        nav.addStretch(1)
        nav.addWidget(self.next)
        root.addLayout(nav)
        self.setCentralWidget(central)

        sb = QStatusBar()
        self.status_label = QLabel("Start by adding your recording.")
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
        for label, fn, key in (("New project", self.new_project, "Ctrl+N"), ("Open project...", self.open_project, "Ctrl+O"),
                               ("Add files to a recording (next disc)...", self.add_files, "Ctrl+Shift+I"),
                               ("Export...", lambda: self._go(EXPORT), "Ctrl+E"),
                               ("Apply template...", self.apply_template, None),
                               ("Export template...", self.export_template, None),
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
                               ("Settings...", self.preferences, None)):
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
        keys = (("Space", self.play_pause), ("B", self._toggle_ab), ("L", self._toggle_loop),
                ("M", self.add_marker), ("D", self._toggle_removed), ("Home", lambda: self._seek(0.0)),
                ("+", lambda: self._timeline().zoom(0.5)), ("=", lambda: self._timeline().zoom(0.5)),
                ("-", lambda: self._timeline().zoom(2.0)), ("Z", lambda: self._timeline().zoom_to_fit()))
        for key, fn in keys:
            QShortcut(QKeySequence(key), self, activated=fn)

    def _timeline(self):
        return (self.tracks_page if self.step == TRACKS else self.cleanup_page).listen.timeline

    def pyramid_cache(self, path):
        p = Path(path)
        st = p.stat()
        return project_store.cache_dir(self.folder) / "peaks" / f"{p.stem}_{st.st_size}_{int(st.st_mtime)}.npz"

    # ------------------------------------------------------------------ jobs
    def run_job(self, name, fn, label, on_done=None):
        """Start a job, or put it in line behind the one that is running. One job of a kind at a time."""
        if self.job is not None:
            if name == self.job[0] or name in [q[0] for q in self.queue]:
                QMessageBox.information(self, constants.APP_NAME, "That is already running or in line. Cancel stops it.")
                return False
            self.queue.append((name, fn, label, on_done))
            self.status_label.setText(f"{label}: waiting for the running job to finish.")
            return True
        ctx = job_runner.JobContext(on_progress=self.bridge.progress.emit, on_status=self.bridge.status.emit)
        self.job = (name, ctx)
        if on_done:
            self.on_done[name] = on_done
        self.status_label.setText(label)
        self.progress.setValue(0)
        job_runner.start(fn, ctx, on_done=lambda r: self.bridge.done.emit(name, r),
                         on_error=lambda msg: self.bridge.error.emit(name, msg), name=label, heavy=True)
        return True

    def _next_in_line(self):
        if self.job is None and self.queue:
            self.run_job(*self.queue.pop(0))

    def _cancel_job(self):
        self.queue.clear()
        if self.job:
            self.job[1].cancel()

    def _job_error(self, name, msg):
        self.job = None
        self.on_done.pop(name, None)
        self.progress.setValue(0)
        self.status_label.setText(f"{name} stopped: {msg}")
        if msg != "Cancelled":
            QMessageBox.warning(self, constants.APP_NAME, f"{name} failed:\n{msg}")
        self._next_in_line()

    def _job_done(self, name, result):
        self.job = None
        self.progress.setValue(1000)
        handler = self.on_done.pop(name, None) or getattr(self, f"_done_{name}", None)
        if handler:
            handler(result)
        if self.repair_timer.property("pending"):
            self.repair_timer.setProperty("pending", False)
            self.repair_timer.start(50)
        self._next_in_line()

    # ------------------------------------------------------------------ steps
    def _multi(self):
        return bool(self.project and len(self.project["sources"]) > 1)

    def _blend_ready(self):
        return bool(self.project and matrix_job.output_path(self.project)
                    and not self.project.get("matrix_settings", {}).get("stale"))

    def _prev_step(self):
        s = self.step - 1
        if s == LINEUP and not self._multi():
            s = ADD
        return max(s, ADD)

    def _next_step(self):
        s = self.step + 1
        if s == LINEUP and not self._multi():
            s = CLEANUP
        return min(s, EXPORT)

    def _next(self):
        if self.step == ADD and not self.project:
            problem = self.add_page.try_start()
            if problem:
                QMessageBox.information(self, "Add audio", problem)
            return
        if self.step == LINEUP and not self._blend_ready():
            if set_job.is_set(self.project):
                self.build_set()
            elif any(not s.get("runs") for s in self.project["sources"][1:]):
                self.auto_lineup()
            else:
                self.build_blend()
            return
        if self.step == EXPORT:
            self.export_page._export()
            return
        self._go(self._next_step())

    def _go(self, step):
        if step != ADD and not self.project:
            step = ADD
        if step in (CLEANUP, TRACKS, EXPORT) and self._multi() and not matrix_job.output_path(self.project):
            QMessageBox.information(self, "Line up", "Line the recordings up first: Line up builds the blend that "
                                    "Clean up works on.")
            step = LINEUP
        self.step = step
        self.pages.setCurrentIndex(step)
        if step == LINEUP:
            self._show_lineup()
        elif step in (CLEANUP, TRACKS):
            self._show_result()
            self._refresh_tracks()
            self._refresh_shape()
            if step == TRACKS:
                self._suggest_trim()
            QTimer.singleShot(0, lambda: self._timeline().zoom_to_fit())
        elif step == EXPORT:
            sr = self.project["sample_rate"]
            self.export_page.set_project(self.project, self.engine.length / sr if self.engine.length else 0.0,
                                         self.folder)
        elif step == ADD:
            if self.project:
                self.add_page.show_project(self.project)
        self._refresh_steps()

    def _refresh_steps(self):
        p = self.project
        n = len(p["sources"]) if p else 0
        notes = [f"{n} recording{'s' if n != 1 else ''}" if p else "Start here",
                 ("Lined up" if self._blend_ready() else "To do") if self._multi() else "Not needed",
                 goal_controls.summary(p.get("goals")) or "Sliders and A/B" if p else "",
                 f"{len(p.get('markers') or []) or 1} track{'s' if len(p.get('markers') or []) > 1 else ''}" if p else "",
                 "Tags and files"]
        skipped = set() if self._multi() else {LINEUP}
        self.steps.set_state(self.step, [str(x)[:40] for x in notes], skipped)
        self.back.setVisible(self.step != ADD)
        if self.step == ADD and not self.project:
            self.next.setText("Import and continue")
        elif self.step == EXPORT:
            self.next.setText(self.export_page.label)
        elif self.step == LINEUP and not self._blend_ready():
            self.next.setText("Put the set together" if set_job.is_set(self.project) else "Line up and build the blend")
        else:
            self.next.setText(f"Next: {STEPS[self._next_step()]}")

    # ------------------------------------------------------------------ project lifecycle
    def new_project(self):
        self.stop()
        self.project, self.folder, self.repair_result, self.shaped = None, None, None, None
        self.project_label.setText("No project open")
        self.add_page.new_project()
        self._go(ADD)

    def _start_project(self, name, recordings):
        folder = project_store.project_dir(name)
        if project_store.exists(folder):
            QMessageBox.information(self, constants.APP_NAME, "A project with that name exists, opening it instead.")
            self._open(folder)
            return
        project = project_store.new_project(name)
        for i, rec in enumerate(recordings):
            src = project["sources"][0] if i == 0 else source_slots.add_slot(project, source_slots.type_of_label(rec["label"]))
            source_slots.set_label(src, rec["label"])
            src["other_show"] = bool(i and rec.get("other_show"))
            if i:
                src["preset"] = rec.get("preset") or ""
        if len(recordings) > 1:
            project["matrix"] = True
        if recordings[0].get("preset") in presets.BUILT_IN:
            presets.apply_built_in(project, 1, recordings[0]["preset"])
            project["sources"][0]["preset"] = recordings[0]["preset"]
        project_store.save(folder, project)
        self.folder, self.project = folder, project
        cache_manager.remember(project_store.cache_dir(folder), folder)

        def work(ctx):
            n = len(recordings) + 0.3
            for i, rec in enumerate(recordings, start=1):
                sub = job_runner.JobContext(on_progress=lambda f, i=i: ctx.progress((i - 1 + f) / n),
                                            on_status=ctx.status)
                sub._cancel = ctx._cancel
                import_job.run(sub, folder, project, i, rec["paths"], rec["mode"])
            card_job.run(matrix_job._Sub(ctx, ctx.sub(len(recordings) / n, 0.3 / n)), folder, project)
        self.run_job("import", work, "Importing")

    def _done_import(self, _):
        self._after_open()
        self._go(LINEUP if self._multi() else CLEANUP)
        self._suggest_lead()
        if cache_manager.is_low():
            self.status_label.setText(f"Only {cache_manager.free_gb():.0f} GB free on this disk. Settings shows what other projects' "
                                      "working files take.")

    def add_files(self, source_id=None):
        """More files for a recording already in the project: CD 2 of a set, a second tape."""
        if not self.project:
            QMessageBox.information(self, constants.APP_NAME, "Open or create a project first.")
            return
        paths, _ = QFileDialog.getOpenFileNames(self, "Add files (next disc)")
        if not paths:
            return
        nxt = {s["id"]: import_job.next_disc(s) for s in self.project["sources"]}
        d = AddFilesDialog(paths, self.project, nxt, self)
        if source_id:
            i = d.source.findData(source_id) if hasattr(d, "source") else -1
            if i >= 0:
                d.source.setCurrentIndex(i)
        if not d.exec():
            return
        v = d.values()
        self.stop()
        self.undo.record(self.project)
        folder, project = self.folder, self.project
        self.run_job("add_files", lambda ctx: import_job.append(ctx, folder, project, v["source_id"], v["paths"],
                                                                 v["mode"], v["disc"]), f"Adding disc {v['disc']}")

    def _done_add_files(self, _):
        self.status_label.setText("Files added after the existing audio.")
        self.repair_result = None
        self._after_open()
        self._go(self.step)

    def add_recording(self):
        """Another recording of the same show into an open project: it becomes a blend."""
        paths, _ = QFileDialog.getOpenFileNames(self, "Choose the files of the other recording")
        if not paths:
            return
        files = media_in(paths)
        answer = self._ask_recording()
        if answer is None:
            return
        self.undo.record(self.project)
        src = source_slots.add_slot(self.project, source_slots.type_of_label(answer[0]))
        source_slots.set_label(src, answer[0])
        src["other_show"] = answer[1]
        self.project["matrix"] = True
        self.project["matrix_settings"]["stale"] = True
        mode = "tracks" if len(files) > 4 else "join"          # that many files are songs, not sets or tape sides
        project_store.save(self.folder, self.project)
        folder, project, sid = self.folder, self.project, src["id"]
        self.run_job("add_files", lambda ctx: import_job.run(ctx, folder, project, sid, files, mode),
                     f"Importing Recording {sid}")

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
        cache_manager.remember(project_store.cache_dir(folder), folder)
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
            self.run_job("rebuild", lambda ctx: self._rebuild_working(ctx, missing), "Rebuilding working files")
            return
        self._after_open()
        self._go(CLEANUP if not self._multi() or matrix_job.output_path(self.project) else LINEUP)

    # ------------------------------------------------------------------ templates
    def export_template(self):
        if not self.project:
            return
        folder = QFileDialog.getExistingDirectory(self, "Save the template in", str(self.folder))
        if not folder:
            return
        path = template_job.export(self.folder, self.project, folder)
        self.status_label.setText(f"Template saved: {path}")

    def apply_template(self):
        """Load the recordings first (same order as the template's), then apply."""
        if not self.project:
            QMessageBox.information(self, constants.APP_NAME, "Start a project and add its recordings first, in "
                                    "the same order as the template's, then apply the template.")
            return
        path, _ = QFileDialog.getOpenFileName(self, "Apply template", str(self.folder),
                                              "AUD_2_SBD templates (*.json)")
        if not path:
            return
        try:
            template, problems, notes = template_job.preview(path, self.project)
        except (ValueError, OSError) as e:
            QMessageBox.warning(self, constants.APP_NAME, str(e))
            return
        if problems:
            QMessageBox.warning(self, constants.APP_NAME, "This template does not fit the project:\n\n"
                                + "\n".join(problems))
            return
        msg = f"Apply \"{template.get('title', '')}\"? It replaces the lineup, cleanup, track marks, tags " \
              f"and export settings of this project."
        if notes:
            msg += "\n\n" + "\n".join(notes)
        if QMessageBox.question(self, constants.APP_NAME, msg) != QMessageBox.StandardButton.Yes:
            return
        folder, project, settings = self.folder, self.project, self.settings
        self.run_job("template", lambda ctx: template_job.apply(ctx, folder, project, template, settings),
                     "Applying the template", self._done_template)

    def _done_template(self, out):
        project_store.save(self.folder, self.project)
        self._after_open()
        self._show_lineup()
        self._refresh_steps()
        n = len(out.get("rechecked") or [])
        self.status_label.setText("Template applied" + (f"; {n} recording(s) lined up again" if n else "") + ".")
        self._go(CLEANUP)

    def _rebuild_working(self, ctx, ids):
        for sid in ids:
            src = project_store.source(self.project, sid)
            folder = project_store.source_folder(self.folder, self.project, sid)
            paths = [folder / r["original"] for r in src["files"]]
            import_job.run(ctx, self.folder, self.project, sid, paths, src.get("import_mode", "join"))

    def _done_rebuild(self, _):
        self._after_open()
        self._go(CLEANUP if not self._multi() or matrix_job.output_path(self.project) else LINEUP)

    def _after_open(self):
        app_settings.add_recent(self.settings, self.folder)
        app_settings.save(self.settings)
        self.setWindowTitle(f"{self.project['name']} - {constants.APP_NAME}")
        self.project_label.setText(self.project["name"])
        self.undo = UndoHistory()
        self.pyramids = {}
        self.shaped = None
        self.current_source = 1
        cp = self.cleanup_page
        cp.chain.chain_list.set_sources(self.project["sources"], self.project.get("matrix"))
        self._refresh_chain_list()
        self._rebuild_chain()
        self._refresh_cleanup_controls()
        self._refresh_tracks()
        self._refresh_release_eq()
        self._render_repair()

    def _refresh_chain_list(self, statuses=None):
        if not self.project:
            return
        src = project_store.source(self.project, self.current_source)
        self.cleanup_page.chain.chain_list.rebuild(src.get("repair"), self.project.get("live"), statuses or {},
                                                    self.ai_build)

    # ------------------------------------------------------------------ what is heard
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
        first = self.engine.pos if self.engine.length else None
        sid = self.current_source if project.get("matrix") else 1
        self._preview()
        def work(ctx):
            res = repair_job.run(matrix_job._Sub(ctx, ctx.sub(0.0, 0.85)), folder, project, sid, settings, first)
            base = matrix_job.output_path(project) if project.get("matrix") else res["output"]
            shaped = shape_job.run(matrix_job._Sub(ctx, ctx.sub(0.85, 0.15)), folder, project, base) if base else None
            return sid, res, (base, shaped), project.get("shape_report")
        self.run_job("repair", work, "Rendering")

    def _preview(self):
        """Loop region (or 30 s at the playhead) through the repair stages in memory, heard right away."""
        if not self.project or not self.engine.length or self.project.get("matrix"):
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
        _sid, res, shaped, rows = result
        self.repair_result = res
        self.shaped = tuple(map(str, shaped)) if shaped[0] else None
        self.project["shape_report"] = rows or []
        self._refresh_chain_list({k: "cached" for k in res["stages"]})
        self.status_label.setText("Ready.")
        if self.step in (CLEANUP, TRACKS):
            self._show_result()
            self._refresh_shape()
        self._measure_bands_if_needed()
        self._measure_cards_if_needed()

    def _result_path(self):
        """What is heard: the finished audio with its per-track shaping, if there is any."""
        base = self._base_path()
        if base and self.shaped and self.shaped[0] == str(base) and Path(self.shaped[1]).exists():
            return self.shaped[1]
        return base

    def _base_path(self):
        if self.project.get("matrix"):
            out = matrix_job.output_path(self.project)
            if out:
                return out
            return None
        return self.repair_result["output"] if self.repair_result else None

    def _show_result(self):
        if not self.project:
            return
        path = self._result_path()
        self.engine.set_chain(self.chain)
        if not path:
            for listen in (self.cleanup_page.listen, self.tracks_page.listen):
                listen.timeline.set_lanes([{"name": "Result", "info": ["Rendering..."], "pyramid": None,
                                            "sr": self.project["sample_rate"], "runs": None}], 1.0)
            return
        self._load_audio(path)

    def _load_audio(self, path):
        sr = self.project["sample_rate"]
        processed = working_file.open_read(path)
        original = working_file.open_read(self._original_path())
        pos = self.engine.pos
        self.result_path = str(path)
        self.engine.set_sources(processed, original, sr)
        self.engine.set_chain(self.chain)
        self.engine.seek(min(pos, max(processed.shape[0] - 1, 0)))
        self._apply_delta()
        lane = {"name": "Blend" if self.project.get("matrix") else "Result",
                "info": ["What you hear", f"{processed.shape[0] / sr / 60:.1f} min"],
                "pyramid": self.pyramids.get(str(path)), "sr": sr, "runs": None, "active": True}
        for listen in (self.cleanup_page.listen, self.tracks_page.listen):
            listen.timeline.set_lanes([dict(lane)], processed.shape[0] / sr)
        self._refresh_overlays()
        if lane["pyramid"] is None:
            cache = self.pyramid_cache(path)

            def work(_ctx):
                self.bridge.pyramid.emit(str(path), waveform_pyramid.Pyramid.build(processed, cache))
            job_runner.start(work, job_runner.JobContext())

    def _pyramid_ready(self, path, pyr):
        self.pyramids[path] = pyr
        if path == self.result_path:
            for listen in (self.cleanup_page.listen, self.tracks_page.listen):
                if listen.timeline.lanes:
                    listen.timeline.update_lane(0, pyramid=pyr)

    def _rebuild_chain(self):
        if not self.project or not self.project.get("sample_rate"):
            return
        ctx = {"reference_fir": self.reference_firs.get("live")}
        self.chain = live_chain.build(self.project.get("live"), self.project["sample_rate"], ctx)
        self.engine.set_chain(self.chain)
        if self.chain.errors:
            self.status_label.setText("Some stages are off: " + "; ".join(f"{k}: {v}" for k, v in self.chain.errors.items()))

    # ------------------------------------------------------------------ Line up
    def auto_lineup(self):
        """Place and line up every recording against Recording 1, lock them, then build the blend."""
        if not self._multi():
            return
        folder, project, settings = self.folder, self.project, self.settings

        def work(ctx):
            todo = project["sources"][1:]
            for k, src in enumerate(todo):
                sub = job_runner.JobContext(on_progress=lambda f, k=k: ctx.progress((k + f) / (len(todo) + 1)),
                                            on_status=ctx.status)
                sub._cancel = ctx._cancel
                ctx.status(f"Placing Recording {src['id']}")
                matrix_job.place_with_gaps(sub, folder, project, src["id"], settings)
                lineup_job.auto_drift(sub, folder, project, src["id"], settings)
                matrix_job.confirm(folder, project, src["id"])
            ctx.status("Building the blend")
            sub = job_runner.JobContext(on_progress=lambda f: ctx.progress((len(todo) + f) / (len(todo) + 1)),
                                        on_status=ctx.status)
            sub._cancel = ctx._cancel
            return self._build_output(sub, lambda c: matrix_job.build(c, folder, project, settings)["output"])
        self.run_job("blend", work, "Lining up across the whole show")

    def build_blend(self):
        folder, project, settings = self.folder, self.project, self.settings

        if set_job.is_set(project):
            self.build_set()
            return
        self.run_job("blend", lambda ctx: self._build_output(
            ctx, lambda c: matrix_job.build(c, folder, project, settings)["output"]), "Building the blend")

    def _done_blend(self, out):
        self.shaped = (str(out[0]), str(out[1]))
        project_store.save(self.folder, self.project)
        is_set = set_job.is_set(self.project)
        self.status_label.setText("The set is together. Clean up works on it." if is_set else
                                  "Lined up and blended. Clean up works on the blend.")
        self._show_lineup()
        self._refresh_tracks()
        self._refresh_steps()
        if self.step == LINEUP:
            self._go(CLEANUP)

    def _stale(self):
        self.project.setdefault("matrix_settings", {})["stale"] = True
        project_store.save(self.folder, self.project)
        self.lineup_page.blend_state.setText("The blend needs building (Next builds it too).")
        self._refresh_steps()

    def _steady_changed(self, sid):
        if not self.project:
            return
        self.undo.record(self.project)
        ms = self.project["matrix_settings"]
        ms["steady_override"] = sid is not None
        ms["steady_source"] = sid
        self._stale()

    def _layer_changed(self, key, value, final):
        if not self.project:
            return
        self._begin_edit(("layer", key))
        for s in self.project["sources"][1:]:
            lay = s.setdefault("layer", {})
            lay["room_db" if key == "level_db" and lay.get("mode") == "room" else key] = float(value)
        if final:
            self._end_edit()
            self._stale()

    def _layer_mode(self, mode):
        if not self.project:
            return
        self.undo.record(self.project)
        for s in self.project["sources"][1:]:
            s.setdefault("layer", {}).update(mode=mode, enabled=True)
        self._stale()
        self._show_lineup()

    def fix_by_hand(self, source_id):
        d = ManualLineupDialog(self, source_id)
        d.exec()
        self._stale()
        self._show_lineup()
        if self.result_path:
            self._show_result()

    def _play_at(self, t):
        if not matrix_job.output_path(self.project):
            QMessageBox.information(self, "Line up", "Build the blend first, then Play here plays it.")
            return
        self._show_result()
        self.play_span(t, 12.0)

    # ------------------------------------------------------------------ Clean up: goal sliders and EQ
    def _begin_edit(self, what):
        """First change of a drag records one undo step; the rest of the drag joins it."""
        if self._editing != what:
            self.undo.record(self.project)
            self._editing = what

    def _end_edit(self):
        self._editing = None
        project_store.save(self.folder, self.project)

    def _goal_changed(self, key, value, final):
        if not self.project:
            return
        self._begin_edit(("goal", key))
        goals = self.project.setdefault("goals", {})
        goals[key] = float(value)
        repair_changed = False
        for (tier, stage), changes in goal_controls.stage_changes(key, value, goals).items():
            if tier == "live":
                self.project.setdefault("live", {}).setdefault(stage, {}).update(changes)
                self.engine.update_stage(self.project["live"], stage, self.project["sample_rate"],
                                         {"reference_fir": self.reference_firs.get("live")})
            else:
                src = project_store.source(self.project, self.current_source)
                src.setdefault("repair", {}).setdefault(stage, {}).update(changes)
                repair_changed = True
        if final:
            self._end_edit()
            if repair_changed:
                self._schedule_repair()
            self._measure_bands_if_needed()
            self._refresh_cleanup_controls()
            self._refresh_steps()

    def _refresh_cleanup_controls(self):
        if not self.project:
            return
        live = self.project.get("live") or {}
        repair = project_store.source(self.project, self.current_source).get("repair") or {}
        goals = self.project.get("goals") or {}
        custom = {k for k, v in goals.items() if goal_controls.is_custom(k, v, live, repair)}
        self.cleanup_page.goals.set_values(goals, custom)
        eq_on = bool((live.get("release_eq") or {}).get("enabled"))
        changed = ", ".join(x for x in (goal_controls.summary(goals), "release EQ" if eq_on else "") if x)
        self.cleanup_page.listen.note.setText("Changed: " + (changed or
                                                             "nothing yet, so Cleaned sounds exactly like Original."))
        self.cleanup_page.eq.graphic.set_values(stage_registry.values(live, stage_graphic_eq))
        self._sync_eq_handles(self._eq_values())
        self.curve_timer.start(10)

    def _graphic_changed(self, key, value, final):
        if not self.project:
            return
        self._begin_edit(("graphic", key))
        store = self.project.setdefault("live", {}).setdefault("graphic_eq", {})
        store[key] = round(float(value), 2)
        store["enabled"] = any(abs(store.get(f"g_{stage_graphic_eq.key(h)}", 0.0)) >= 0.05
                               for h in stage_graphic_eq.BANDS)
        self.engine.update_stage(self.project["live"], "graphic_eq", self.project["sample_rate"], {})
        self.curve_timer.start(120)
        if final:
            self._end_edit()

    def _update_graphic_curve(self):
        if not self.project:
            return
        values = stage_registry.values(self.project.get("live"), stage_graphic_eq)
        curve = self.graphic_measurer.curve(values, FREQS, self.project["sample_rate"])
        self.cleanup_page.eq.graphic.curve.set_curve(curve, "" if curve is not None else
                                                     "LSP Plugins not found: no curve, the faders still work.")

    def _eq_flat(self):
        if not self.project:
            return
        self.undo.record(self.project)
        live = self.project.setdefault("live", {})
        if self.cleanup_page.eq.showing_graphic():
            live["graphic_eq"] = {"enabled": False}
            self.engine.update_stage(live, "graphic_eq", self.project["sample_rate"], {})
        else:
            store = live.setdefault("param_eq", {})
            for i in range(stage_param_eq.BAND_COUNT):
                store[f"band{i}_type"] = "Off"
            self.engine.update_stage(live, "param_eq", self.project["sample_rate"], {})
        project_store.save(self.folder, self.project)
        self._refresh_cleanup_controls()

    def _sync_eq_handles(self, values):
        bands = [{"index": i, "type": values[f"band{i}_type"], "hz": float(values[f"band{i}_hz"]),
                  "gain": float(values[f"band{i}_gain_db"]), "q": float(values[f"band{i}_q"])}
                 for i in range(stage_param_eq.BAND_COUNT)]
        self.cleanup_page.eq.parametric.set_bands(bands, bool(values.get("enabled")))
        if self.current_stage == "param_eq":
            self.cleanup_page.chain.stage.set_group_titles([_band_title(b) for b in bands])

    def _eq_values(self):
        return stage_registry.values(self.project.get("live") if self.project else {}, stage_param_eq)

    def _eq_set(self, i, fields, record=True):
        """Change one band's fields ({"type", "hz", "gain", "q"}), and show it."""
        if not self.project:
            return
        keys = {"type": f"band{i}_type", "hz": f"band{i}_hz", "gain": f"band{i}_gain_db", "q": f"band{i}_q"}
        if record:
            self.undo.record(self.project)
        store = self.project.setdefault("live", {}).setdefault("param_eq", {})
        for k, v in fields.items():
            store[keys[k]] = round(v, 3) if isinstance(v, float) else v
        store["enabled"] = True
        self.engine.update_stage(self.project["live"], "param_eq", self.project["sample_rate"], {})
        project_store.save(self.folder, self.project)
        self.cleanup_page.eq.parametric.graph.selected = i
        self._sync_eq_handles(self._eq_values())

    def _eq_band_changed(self, i, fields, final):
        first = self._editing != ("eq", i, tuple(fields))
        self._editing = None if final else ("eq", i, tuple(fields))
        self._eq_set(i, fields, record=first)

    def _eq_dragged(self, idx, hz, gain):
        first = self._editing != ("eqdrag", idx)
        self._editing = ("eqdrag", idx)
        fields = {"hz": round(hz, 1)}
        if self._eq_values()[f"band{idx}_type"] not in ("Hi-pass", "Lo-pass", "Notch"):
            fields["gain"] = round(gain, 1)
        self._eq_set(idx, fields, record=first)

    def _eq_q(self, idx, q):
        now = time.monotonic()
        first = now - self._eq_wheel_at > 1.0
        self._eq_wheel_at = now
        self._eq_set(idx, {"q": q}, record=first)

    def _eq_added(self, hz, gain):
        values = self._eq_values()
        free = next((i for i in range(stage_param_eq.BAND_COUNT) if values[f"band{i}_type"] == "Off"), None)
        if free is None:
            self.status_label.setText("All 16 EQ bands are in use. Right-click a point to turn one off.")
            return
        self._eq_set(free, {"type": "Bell", "hz": round(hz, 1), "gain": round(gain, 1), "q": 1.0})

    # ------------------------------------------------------------------ Clean up: full chain
    def _source_changed(self, sid):
        self.current_source = sid
        self._refresh_chain_list()
        if self.current_stage:
            self._select_stage(self.current_stage)

    def _select_stage(self, stage_id):
        self.current_stage = stage_id
        if not self.project or stage_id == "matrix":
            if stage_id == "matrix":
                self._go(LINEUP)
            return
        module = stage_registry.by_id(stage_id)
        values = stage_registry.values(self._store_for(module), module)
        note = self.chain.errors.get(stage_id, "") if self.chain else ""
        self.cleanup_page.chain.stage.show_stage(module.SPEC, values, note)
        if stage_id == "param_eq":
            self._sync_eq_handles(values)

    def _store_for(self, module):
        if module.SPEC.tier == "live":
            return self.project.setdefault("live", {})
        return project_store.source(self.project, self.current_source).setdefault("repair", {})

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
            self.engine.update_stage(self.project["live"], stage_id, self.project["sample_rate"],
                                     {"reference_fir": self.reference_firs.get("live")})
            if key == "enabled":
                self._refresh_chain_list()
            if stage_id == "problem_bands" and key.endswith("_mode"):
                self._measure_bands_if_needed()
        else:
            self.cleanup_page.chain.chain_list.set_status(stage_id, "rendering")
            if key == "enabled":
                self._refresh_chain_list()
            self._schedule_repair()
        if not self._batch:
            self._refresh_cleanup_controls()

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
                self.run_job("speed", work, "Measuring speed against the reference")
            else:
                self.run_job("speed", lambda _ctx: speed_estimate.from_tuning(src_audio, sr), "Estimating tuning")
        elif stage_id == "azimuth":
            path = self._stage_input_path("azimuth")
            self.run_job("azimuth", lambda _ctx: stage_azimuth.detect(working_file.open_read(path), sr),
                         "Measuring azimuth")
        elif stage_id == "noise":
            sel = self.cleanup_page.listen.timeline.selection
            if not sel:
                QMessageBox.information(self, "Noise", "Shift+drag on the waveform over a stretch that is only noise.")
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
            self.run_job("refmatch", work, "Measuring the reference curve")
        elif stage_id == "problem_bands":
            self._measure_band_levels(values)
        elif stage_id == "loudness":
            proc, live = self.engine.processed, copy.deepcopy(self.project.get("live"))
            ctx_fir = {"reference_fir": self.reference_firs.get("live")}
            self.run_job("loudness", lambda ctx: export_render.measure(proc, sr, live, ctx_fir, ctx.progress),
                         "Measuring loudness")

    def _measure_bands_if_needed(self):
        """Problem bands acts relative to the recording's own band levels: measure them the first time
        a band mode is on (a goal slider, a preset or the full chain)."""
        if not self.project or self.engine.processed is None or self.job is not None:
            return
        values = stage_registry.values(self.project.get("live"), stage_problem_bands)
        wants = [b for b in ("bass", "mud", "harsh", "air") if values[f"{b}_mode"] != "Off"]
        if values.get("enabled") and wants and not all(stage_problem_bands.measured(values, b) for b in wants):
            self._measure_band_levels(values)

    def _measure_band_levels(self, values):
        if self.engine.processed is None:
            QMessageBox.information(self, "Problem bands", "Wait for the render, then Measure again.")
            return
        proc, sr = self.engine.processed, self.project["sample_rate"]
        self.run_job("bandlevels", lambda _ctx: analyze_bands.levels(proc, sr, values), "Measuring band levels")

    def _done_bandlevels(self, band_levels):
        store = self.project.setdefault("live", {}).setdefault("problem_bands", {})
        store.update(analyze_bands.as_stage_values(band_levels))
        project_store.save(self.folder, self.project)
        self.engine.update_stage(self.project["live"], "problem_bands", self.project["sample_rate"], {})
        if self.current_stage == "problem_bands":
            self._select_stage("problem_bands")
        self.status_label.setText("Band levels measured: the band sliders now act relative to this recording.")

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

    # ------------------------------------------------------------------ listening
    def _delta_toggled(self, stage_id, on):
        module = stage_registry.by_id(stage_id)
        self.delta = (stage_id, module.SPEC.tier) if on else None
        listen = self.cleanup_page.listen
        listen.removed.blockSignals(True)
        listen.removed.setChecked(False)
        listen.removed.blockSignals(False)
        self._apply_delta()

    def _removed_toggled(self, on):
        self.delta = (live_chain.ALL, "all") if on else None
        self._apply_delta()

    def _toggle_removed(self):
        self.cleanup_page.listen.removed.toggle()

    def _apply_delta(self):
        self.engine.delta_stage = None
        if self.delta is None:
            return
        sid, tier = self.delta
        if tier in ("live", "all"):
            self.engine.delta_stage = sid
        elif self.repair_result and sid in self.repair_result["stages"]:
            before = working_file.open_read(self._stage_input_path(sid))
            after = working_file.open_read(self.repair_result["stages"][sid])
            self.engine.set_sources(playback_engine.DiffArray(before, after), self.engine.original,
                                    self.project["sample_rate"])

    def _ab_toggled(self, original):
        if original and self.engine.level_match:
            self.engine.update_ab_gain()
        self.engine.ab_original = original

    def _toggle_ab(self):
        listen = self.cleanup_page.listen
        (listen.cleaned if listen.original.isChecked() else listen.original).setChecked(True)

    def _toggle_loop(self):
        (self.tracks_page if self.step == TRACKS else self.cleanup_page).listen.loop.toggle()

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

    def stop(self):
        self.engine.stop()

    def _seek(self, seconds):
        if self.project:
            self.engine.seek(int(seconds * self.project["sample_rate"]))
            for listen in (self.cleanup_page.listen, self.tracks_page.listen):
                listen.timeline.set_playhead(seconds)

    def _loop_changed(self, loop):
        if not self.project:
            return
        sr = self.project["sample_rate"]
        if loop:
            self.engine.set_loop(int(loop[0] * sr), int(loop[1] * sr))
            self._preview()
        else:
            self.engine.set_loop(None, None)

    def _loop_toggled(self, on):
        tl = self._timeline()
        if not on:
            self.engine.set_loop(None, None)
        elif tl.loop:
            self._loop_changed(tl.loop)

    def play_span(self, start_s, seconds):
        self._seek(start_s)
        self._timeline().center_on(start_s)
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
        for listen in (self.cleanup_page.listen, self.tracks_page.listen):
            if not listen.isVisible():
                continue
            listen.timeline.follow = self.engine.playing
            if self.engine.playing or abs(listen.timeline.playhead - pos) > 1e-3:
                listen.timeline.set_playhead(pos)
            listen.set_position(pos, self.engine.length / sr)
            listen.set_playing(self.engine.playing)
            if self.engine.playing:
                listen.meters.update_from(self.engine.meter_out)
        note = self.engine.watchdog()
        if note:
            self.status_label.setText(note)
        if self.engine.last_error:
            self.status_label.setText(self.engine.last_error)
            self.engine.last_error = None
        graph = self.cleanup_page.eq.parametric.graph
        if self.engine.playing and graph.isVisible():
            graph.feed(self.engine.spectrum_in, self.engine.spectrum_out, sr)

    # ------------------------------------------------------------------ tracks
    def add_marker(self):
        if not self.project:
            return
        self.undo.record(self.project)
        split_markers.add(self.project["markers"], self.engine.pos / self.project["sample_rate"])
        self.project["splits_enabled"] = True
        self._markers_changed()

    def _remove_marker(self, idx):
        self.undo.record(self.project)
        markers = self.project["markers"]
        m = markers[idx]
        if m.get("from_end"):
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
        m.pop("from_end", None)
        split_markers.move(self.project["markers"], idx, t)
        self._markers_changed()

    def _title_changed(self, idx, title):
        self.undo.record(self.project)
        markers = self.project.setdefault("markers", [])
        if idx < 0:
            markers.append({"t": 0.0, "title": title, "number": None})
        else:
            markers[idx]["title"] = title
            markers[idx]["verified"] = False
        self._markers_changed()

    def _paste_titles(self):
        total = self.engine.length / self.project["sample_rate"] if self.engine.length else 0.0
        segs = split_markers.segments(self.project.get("markers") or [], total) if total else []
        d = PasteTitlesDialog(len(segs), self)
        if not d.exec():
            return
        titles = d.titles()
        self.undo.record(self.project)
        markers = self.project.setdefault("markers", [])
        order = sorted(range(len(markers)), key=lambda i: markers[i]["t"])
        lead = not markers or markers[order[0]]["t"] > 1.0
        if lead and titles:
            markers.append({"t": 0.0, "title": titles[0], "number": None})
            titles = titles[1:]
        for i, title in zip(order, titles):
            markers[i]["title"] = title
            markers[i]["verified"] = False
        self._markers_changed()

    def _markers_changed(self):
        split_markers.renumber(self.project["markers"])
        project_store.save(self.folder, self.project)
        self._refresh_tracks()
        base = self._base_path()
        if base and self.job is None and shape_job.settings(self.project)["level"]:
            self._reshape()                      # the tracks changed, so their levels do too
        self._refresh_overlays()
        self._refresh_steps()

    def _refresh_tracks(self):
        if not self.project:
            return
        total = self.engine.length / self.project["sample_rate"] if self.engine.length else 0.0
        self.tracks_page.set_markers(self.project.get("markers") or [], total, self.project.get("splits_enabled"))

    def _refresh_overlays(self):
        for listen in (self.cleanup_page.listen, self.tracks_page.listen):
            listen.timeline.markers = self.project.get("markers", [])
            listen.timeline.update()

    def _splits_toggled(self, on):
        if self.project:
            self.project["splits_enabled"] = on
            project_store.save(self.folder, self.project)

    # ------------------------------------------------------------------ undo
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
        self._refresh_cleanup_controls()
        self._markers_changed()
        self._refresh_release_eq()
        if self.step == LINEUP:
            self._show_lineup()
        else:
            self._schedule_repair()

    # ------------------------------------------------------------------ analysis
    def suggest(self):
        """Analyze what is heard and set the goal sliders from it, as one undo step."""
        path = self._result_path() if self.project else None
        if not path:
            QMessageBox.information(self, "Suggest settings", "Wait for the render to finish first.")
            return
        sr = self.project["sample_rate"]
        pb = dict((self.project.get("live") or {}).get("problem_bands", {}))
        self.run_job("analyze", lambda ctx: analyze_job.run(ctx, path, sr, problem_band_values=pb), "Analyzing",
                     on_done=self._apply_suggested_goals)

    def _apply_suggested_goals(self, report):
        from aud_2_sbd.core import suggest_settings
        goals = goal_controls.from_suggestions(suggest_settings.suggest(report))
        if not goals:
            self.status_label.setText("Nothing to suggest: the recording already sits close to the target.")
            return
        self.undo.record(self.project)
        store = self.project.setdefault("live", {}).setdefault("problem_bands", {})
        store.update(report.get("band_levels_values", {}))
        self._editing = ("suggest",)
        for key, value in goals.items():
            self._goal_changed(key, value, True)
            self._editing = ("suggest",)
        self._editing = None
        self.status_label.setText(f"Suggested: {goal_controls.summary(goals)}. One Undo takes it back.")

    def analyze(self):
        path = self._result_path() if self.project else None
        if not path:
            return
        sr = self.project["sample_rate"]
        pb = dict((self.project.get("live") or {}).get("problem_bands", {}))
        self.run_job("analyze", lambda ctx: analyze_job.run(ctx, path, sr, problem_band_values=pb), "Analyzing")

    def _done_analyze(self, report):
        self.cleanup_page.eq.parametric.graph.markers = [r["hz"] for r in report.get("resonances", [])]
        d = AnalyzeDialog(report, self)
        d.apply_suggestion.connect(lambda s: self._apply_suggestions([s]))
        d.apply_all.connect(self._apply_suggestions)
        d.exec()

    def _apply_suggestions(self, suggestions):
        self.undo.record(self.project)
        self._batch = True
        try:
            for s in suggestions:
                self._apply_one(s)
        finally:
            self._batch = False
        self._refresh_chain_list()
        self._refresh_cleanup_controls()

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

    # ------------------------------------------------------------------ export
    def export(self):
        form = self.export_page.form
        if not self.project or form is None:
            return
        self.undo.record(self.project)
        form.apply_to(self.project)
        project_store.save(self.folder, self.project)
        self._markers_changed()
        opts = form.values()
        name = safe_filename.clean(opts["name"])
        ext = ".flac" if opts["format"] == "FLAC" or opts["discs"] else ".wav"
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
        self.run_job("export", lambda ctx: export_job.run(ctx, folder, project, settings, opts), "Exporting")

    def _done_export(self, written):
        shown = [str(p) for p in written[:14]] + ([f"and {len(written) - 14} more"] if len(written) > 14 else [])
        QMessageBox.information(self, "Export", "Written:\n" + "\n".join(shown))
        self._refresh_release_eq()

    # ------------------------------------------------------------------ presets and settings
    def _fill_presets(self):
        self.preset_menu.clear()
        for name, preset in presets.all_presets().items():
            a = QAction(name, self)
            a.triggered.connect(lambda _=False, n=name, p=preset: self._load_preset(n, p))
            self.preset_menu.addAction(a)

    def _load_preset(self, name, preset):
        if not self.project:
            return
        self.undo.record(self.project)
        if name in presets.BUILT_IN:
            presets.apply_built_in(self.project, self.current_source, name)
        else:
            presets.apply(self.project, self.current_source, preset)
        project_store.save(self.folder, self.project)
        self._rebuild_chain()
        self._refresh_chain_list()
        self._refresh_cleanup_controls()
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
        d = PreferencesDialog(self.settings, playback_engine.list_devices(), size, self.ai_build, self, cache)
        d.clear_cache.connect(lambda: self._clear_cache(cache))
        d.test_demucs.connect(lambda cfg: self._test_demucs(cfg, d))
        if d.exec():
            d.apply_to(self.settings)
            app_settings.save(self.settings)
            self.dark = themes.apply(self.app, self.settings["theme"])
            for w in (self.cleanup_page.eq.parametric.graph, self.cleanup_page.eq.graphic.curve, self.cleanup_page.eq.release.curve,
                      self.lineup_page.drift):
                w.dark = self.dark
                w.update()
            for listen in (self.cleanup_page.listen, self.tracks_page.listen):
                listen.timeline.update()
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
        self.run_job("demucs_test", lambda _ctx: demucs_external.test(cfg["command"], cfg["env"], model),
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


def _band_title(b):
    """A band's title in the full chain, so every band can be read without opening it."""
    if b["type"] == "Off":
        return f"Band {b['index'] + 1}: off"
    hz = f"{b['hz'] / 1000:.2f} kHz" if b["hz"] >= 1000 else f"{b['hz']:.0f} Hz"
    gain = "" if b["type"] in ("Hi-pass", "Lo-pass", "Notch") else f" {b['gain']:+.1f} dB"
    return f"Band {b['index'] + 1}: {b['type']} {hz}{gain} Q {b['q']:.2f}"
