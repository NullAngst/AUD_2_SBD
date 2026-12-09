"""Main window: waveform and matrix lanes on top, spectrum in the middle, chain on the left,
stage controls on the right, transport and meters at the bottom. Draws and calls jobs."""
import copy
from pathlib import Path

import numpy as np
from PyQt6.QtCore import QObject, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QAction, QKeySequence, QShortcut
from PyQt6.QtWidgets import (QFileDialog, QHBoxLayout, QInputDialog, QLabel, QMainWindow, QMessageBox, QProgressBar,
                             QPushButton, QScrollArea, QSplitter, QStatusBar, QTabWidget, QVBoxLayout, QWidget)

from aud_2_sbd import constants
from aud_2_sbd.core import (app_settings, export_render, live_chain, original_copy, presets, project_store,
                            repair_cache, source_slots, speed_estimate, split_markers, stage_azimuth,
                            stage_param_eq, stage_reference_match, stage_registry, stage_stems, waveform_peaks,
                            working_file, demucs_external)
from aud_2_sbd.core.undo_history import UndoHistory
from aud_2_sbd.jobs import (analyze_job, export_job, import_job, job_runner, matrix_job, playback_engine,
                            repair_job)
from aud_2_sbd.ui import themes
from aud_2_sbd.ui.analyze_dialog import AnalyzeDialog
from aud_2_sbd.ui.chain_list import ChainList, Legend
from aud_2_sbd.ui.create_matrix_dialog import CreateMatrixDialog
from aud_2_sbd.ui.export_dialog import ExportDialog
from aud_2_sbd.ui.import_dialog import ImportDialog
from aud_2_sbd.ui.matrix_lanes import MatrixLanes
from aud_2_sbd.ui.matrix_panel import MatrixPanel
from aud_2_sbd.ui.meters import Meters
from aud_2_sbd.ui.new_project_dialog import NewProjectDialog
from aud_2_sbd.ui.preferences_dialog import PreferencesDialog
from aud_2_sbd.ui.spectrum_view import SpectrumView
from aud_2_sbd.ui.split_panel import SplitPanel
from aud_2_sbd.ui.stage_panel import StagePanel
from aud_2_sbd.ui.tags_dialog import TagsDialog
from aud_2_sbd.ui.transport_bar import TransportBar
from aud_2_sbd.ui.waveform_view import WaveformView


class Bridge(QObject):
    progress = pyqtSignal(float)
    status = pyqtSignal(str)
    done = pyqtSignal(str, object)
    error = pyqtSignal(str, str)


class MainWindow(QMainWindow):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.settings = app_settings.load()
        self.dark = themes.apply(app, self.settings.get("theme", "System"))
        self.ai_build = stage_stems.available()
        self.setWindowTitle(constants.APP_NAME + (" (AI)" if self.ai_build else ""))
        self.resize(1400, 900)
        self.project = None
        self.folder = None
        self.undo = UndoHistory()
        self.engine = playback_engine.PlaybackEngine()
        self.engine.device = self.settings.get("audio_device")
        self.chain = None
        self.repair_result = None
        self.report = None
        self.current_stage = None
        self.current_source = 1
        self.delta = None
        self.job = None
        self.reference_firs = {}
        self.bridge = Bridge()
        self.bridge.progress.connect(lambda f: self.progress.setValue(int(f * 1000)))
        self.bridge.status.connect(lambda s: self.status_label.setText(s))
        self.bridge.done.connect(self._job_done)
        self.bridge.error.connect(self._job_error)
        self._build_ui()
        self._build_menu()
        self._shortcuts()
        self.repair_timer = QTimer(self)
        self.repair_timer.setSingleShot(True)
        self.repair_timer.timeout.connect(self._render_repair)
        self.ui_timer = QTimer(self)
        self.ui_timer.timeout.connect(self._tick)
        self.ui_timer.start(33)

    # layout
    def _build_ui(self):
        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(4, 4, 4, 4)
        split = QSplitter(Qt.Orientation.Horizontal)
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        self.chain_list = ChainList()
        self.chain_list.stage_selected.connect(self._select_stage)
        self.chain_list.stage_toggled.connect(lambda sid, on: self._param_changed(sid, "enabled", on))
        self.chain_list.source_changed.connect(self._source_changed)
        ll.addWidget(self.chain_list, 1)
        ll.addWidget(Legend())
        analyze = QPushButton("Analyze")
        analyze.clicked.connect(self.analyze)
        ll.addWidget(analyze)
        split.addWidget(left)

        center = QWidget()
        cl = QVBoxLayout(center)
        cl.setContentsMargins(0, 0, 0, 0)
        self.waveform = WaveformView()
        self.waveform.dark = self.dark
        self.waveform.seek.connect(self._seek)
        self.waveform.loop_changed.connect(self._loop_changed)
        self.waveform.selection_changed.connect(lambda sel: None)
        self.waveform.marker_moved.connect(self._marker_moved)
        cl.addWidget(self.waveform, 2)
        self.lanes = MatrixLanes()
        self.lanes.dark = self.dark
        self.lanes.file_dragged.connect(self._file_dragged)
        cl.addWidget(self.lanes)
        self.spectrum = SpectrumView()
        self.spectrum.dark = self.dark
        self.spectrum.band_dragged.connect(self._eq_dragged)
        cl.addWidget(self.spectrum, 3)
        split.addWidget(center)

        self.tabs = QTabWidget()
        self.panel = StagePanel()
        self.panel.changed.connect(self._param_changed)
        self.panel.action.connect(self._stage_action)
        self.panel.delta_toggled.connect(self._delta_toggled)
        scroll = QScrollArea()
        scroll.setWidget(self.panel)
        scroll.setWidgetResizable(True)
        self.tabs.addTab(scroll, "Stage")
        self.splits = SplitPanel()
        self.splits.changed.connect(self._markers_changed)
        self.splits.add_at_playhead.connect(self.add_marker)
        self.splits.remove_marker.connect(self._remove_marker)
        self.splits.splits_toggled.connect(self._splits_toggled)
        self.tabs.addTab(self.splits, "Tracks")
        self.tabs.setMinimumWidth(380)
        split.addWidget(self.tabs)
        split.setSizes([240, 760, 400])
        root.addWidget(split, 1)

        self.transport = TransportBar()
        self.transport.play_pause.connect(self.play_pause)
        self.transport.stop.connect(self.stop)
        self.transport.loop_toggled.connect(self._loop_toggled)
        self.transport.ab_toggled.connect(self._ab_toggled)
        self.transport.bypass_toggled.connect(lambda v: setattr(self.engine, "bypass", v))
        self.transport.level_match_toggled.connect(lambda v: setattr(self.engine, "level_match", v))
        root.addWidget(self.transport)
        self.meters = Meters()
        root.addWidget(self.meters)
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
                               ("Create Matrix...", self.create_matrix, None), ("Tags and info file...", self.edit_tags, None),
                               ("Export...", self.export, "Ctrl+E"), ("Save preset...", self.save_preset, None)):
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
        for key, fn in (("Space", self.play_pause), ("B", lambda: self.transport.ab_btn.toggle()),
                        ("L", lambda: self.transport.loop_btn.toggle()), ("M", self.add_marker),
                        ("D", self._toggle_delta_key), ("P", self._pin_at_playhead)):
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
        self.undo = UndoHistory()
        self.chain_list.set_sources(self.project["sources"], self.project.get("matrix"))
        self.current_source = 1
        self._refresh_chain_list()
        self._rebuild_chain()
        self.splits.set_markers(self.project["markers"], self.project.get("splits_enabled"))
        self._update_lanes()
        self._render_repair()

    def _refresh_chain_list(self, statuses=None):
        if not self.project:
            return
        src = project_store.source(self.project, self.current_source)
        self.chain_list.rebuild(src.get("repair"), self.project.get("live"), statuses or {}, self.ai_build)

    # repair and playback sources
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
            # another job is running: render once it finishes, no message box for a knob turn
            self.repair_timer.setProperty("pending", True)
            return
        project = copy.deepcopy(self.project)
        folder, settings = self.folder, self.settings
        first = self.engine.pos if self.engine.length else None
        sid = self.current_source if project.get("matrix") else 1
        self._preview()
        self._run("repair", lambda ctx: (sid, repair_job.run(ctx, folder, project, sid, settings, first)),
                  "Rendering repair stages")

    def _preview(self):
        """Loop region (or 30 s at the playhead) through the repair stages in memory, heard right away."""
        if not self.project or not self.engine.length or self.project.get("matrix"):
            return
        sr = self.project["sample_rate"]
        start = self.engine.loop[0] / sr if self.engine.loop else self.engine.pos / sr
        secs = (self.engine.loop[1] - self.engine.loop[0]) / sr if self.engine.loop else constants.PREVIEW_SECONDS
        project, folder = copy.deepcopy(self.project), self.folder

        def work():
            try:
                arr = repair_job.preview(folder, project, 1, start, min(secs, 120.0), self.settings)
                self.engine.set_preview(int(start * sr), arr)
            except Exception:  # noqa: BLE001 - preview is best effort; the full render follows anyway
                pass
        job_runner.start(lambda ctx: work(), job_runner.JobContext())

    def _done_repair(self, result):
        sid, res = result
        self.repair_result = res
        statuses = {k: "cached" for k in res["stages"]}
        self._refresh_chain_list(statuses)
        if self.project.get("matrix"):
            out = matrix_job.output_path(self.project)
            if out:
                self._load_audio(out)
            elif sid == 1:
                self._load_audio(res["output"])
            self.status_label.setText("Repair render done.")
            return
        self._load_audio(res["output"])
        self.status_label.setText("Repair render done.")

    def _load_audio(self, path):
        sr = self.project["sample_rate"]
        processed = working_file.open_read(path)
        original = working_file.open_read(import_job.working_path(project_store.cache_dir(self.folder), 1))
        pos = self.engine.pos
        self.engine.set_sources(processed, original, sr)
        self.engine.seek(pos)
        if self.delta and self.delta[1] == "repair":
            self._apply_delta()
        mins, maxs = waveform_peaks.compute(processed)
        self.waveform.set_peaks(mins, maxs, processed.shape[0] / sr)
        self.waveform.joins = [r.get("start_frame", 0) / sr for r in self.project["sources"][0]["files"][1:]] \
            if not self.project.get("matrix") else []
        self.waveform.markers = self.project["markers"]
        self.waveform.update()

    def _rebuild_chain(self):
        if not self.project or not self.project.get("sample_rate"):
            return
        ctx = {"reference_fir": self.reference_firs.get("live")}
        self.chain = live_chain.build(self.project.get("live"), self.project["sample_rate"], ctx)
        self.engine.set_chain(self.chain)
        if self.chain.errors:
            self.status_label.setText("Some live stages are off: " + "; ".join(f"{k}: {v}" for k, v in self.chain.errors.items()))

    # stage selection and editing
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
            panel = MatrixPanel(self.project, self.dark)
            panel.request.connect(self._matrix_request)
            self.panel.show_widget(panel)
            self.tabs.setCurrentIndex(0)
            return
        module = stage_registry.by_id(stage_id)
        store = self._store_for(module)
        values = stage_registry.values(store, module)
        note = ""
        if self.chain and stage_id in self.chain.errors:
            note = self.chain.errors[stage_id]
        self.panel.show_stage(module.SPEC, values, note)
        if module.SPEC.id == "param_eq":
            self._sync_eq_handles(values)
        self.tabs.setCurrentIndex(0)

    def _store_for(self, module):
        if module.SPEC.tier == "live":
            return self.project.setdefault("live", {})
        src = project_store.source(self.project, self.current_source)
        return src.setdefault("repair", {})

    def _param_changed(self, stage_id, key, value):
        if not self.project:
            return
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
            if stage_id == "param_eq":
                self._sync_eq_handles(stage_registry.values(store, module))
        else:
            self.chain_list.set_status(stage_id, "rendering")
            if key == "enabled":
                self._refresh_chain_list()
            self._schedule_repair()

    def _sync_eq_handles(self, values):
        self.spectrum.eq_bands = [(i, values[f"band{i}_hz"], values[f"band{i}_gain_db"], values[f"band{i}_type"])
                                  for i in range(stage_param_eq.BAND_COUNT)]
        self.spectrum.update()

    def _eq_dragged(self, idx, hz, gain):
        self._param_changed("param_eq", f"band{idx}_hz", round(hz, 1))
        self._param_changed("param_eq", f"band{idx}_gain_db", round(gain, 1))
        if self.current_stage == "param_eq":
            self.panel.set_value(f"band{idx}_hz", round(hz, 1))
            self.panel.set_value(f"band{idx}_gain_db", round(gain, 1))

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

                def work(ctx):
                    from aud_2_sbd.core import input_decode
                    r = input_decode.decode_to_array(ref, sr, 2)
                    return speed_estimate.from_reference(src_audio, sr, r, sr)
                self._run("speed", work, "Measuring speed against the reference")
            else:
                self._run("speed", lambda ctx: speed_estimate.from_tuning(src_audio, sr), "Estimating tuning")
        elif stage_id == "azimuth":
            path = self._stage_input_path("azimuth")
            self._run("azimuth", lambda ctx: stage_azimuth.detect(working_file.open_read(path), sr), "Measuring azimuth")
        elif stage_id == "noise":
            sel = self.waveform.selection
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

            def work(ctx):
                from aud_2_sbd.core import input_decode
                r = input_decode.decode_to_array(ref, sr, 2)
                f, db = stage_reference_match.curve(proc, r, sr, sr, values)
                return stage_reference_match.fir(f, db, sr), f, db
            self._run("refmatch", work, "Measuring the reference curve")
        elif stage_id == "loudness":
            proc, live = self.engine.processed, copy.deepcopy(self.project.get("live"))
            ctx_fir = {"reference_fir": self.reference_firs.get("live")}
            self._run("loudness", lambda ctx: export_render.measure(proc, sr, live, ctx_fir, ctx.progress),
                      "Measuring loudness")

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
            out = (matrix_job.output_path(self.project) if self.project.get("matrix") else None) \
                or (self.repair_result or {}).get("output")
            if out:
                self._load_audio(out)
            return
        sid, tier = self.delta
        if tier == "live":
            self.engine.delta_stage = sid
        elif self.repair_result and sid in self.repair_result["stages"]:
            before = working_file.open_read(self._stage_input_path(sid))
            after = working_file.open_read(self.repair_result["stages"][sid])
            self.engine.processed = playback_engine.DiffArray(before, after)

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
        elif self.waveform.loop:
            self._loop_changed(self.waveform.loop)

    def _ab_toggled(self, original):
        if original and self.engine.level_match:
            self.engine.update_ab_gain()
        self.engine.ab_original = original

    def _tick(self):
        if not self.project or not self.engine.length:
            return
        sr = self.project["sample_rate"]
        pos = self.engine.pos / sr
        self.waveform.set_position(pos)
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
            self.spectrum.feed(self.engine.spectrum_in, self.engine.spectrum_out, sr)

    # markers
    def add_marker(self):
        if not self.project:
            return
        self.undo.record(self.project)
        split_markers.add(self.project["markers"], self.engine.pos / self.project["sample_rate"])
        self._markers_changed()

    def _remove_marker(self, idx):
        self.undo.record(self.project)
        split_markers.remove(self.project["markers"], idx)
        self._markers_changed()

    def _marker_moved(self, idx, t):
        self.undo.record(self.project)
        split_markers.move(self.project["markers"], idx, t)
        self._markers_changed()

    def _markers_changed(self):
        split_markers.renumber(self.project["markers"])
        project_store.save(self.folder, self.project)
        self.splits.set_markers(self.project["markers"], self.project.get("splits_enabled"))
        self.waveform.markers = self.project["markers"]
        self.waveform.update()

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
        if self.current_stage:
            self._select_stage(self.current_stage)
        self._markers_changed()
        self._schedule_repair()

    # analysis
    def analyze(self):
        if not self.engine.length:
            return
        path = matrix_job.output_path(self.project) if self.project.get("matrix") else None
        path = path or (self.repair_result or {}).get("output")
        if not path:
            return
        sr = self.project["sample_rate"]
        self._run("analyze", lambda ctx: analyze_job.run(ctx, path, sr), "Analyzing")

    def _done_analyze(self, report):
        self.report = report
        self.waveform.clips = report.get("clip_regions", [])
        self.waveform.dropouts = report.get("dropouts_long", [])
        self.waveform.update()
        self.spectrum.markers = [r["hz"] for r in report.get("resonances", [])]
        d = AnalyzeDialog(report, self)
        d.apply_suggestion.connect(self._apply_suggestion)
        d.exec()

    def _apply_suggestion(self, s):
        stage = s["stage"]
        changes = dict(s["changes"])
        notch = changes.pop("_add_notch", None)
        if notch:
            self.undo.record(self.project)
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
        self._refresh_chain_list()
        self.status_label.setText(f"Applied: {s['title']}")

    # matrix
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

    def _matrix_request(self, action, args):
        folder, settings = self.folder, self.settings
        project = self.project
        sid = args.get("source_id")
        if action == "place":
            self._run("matrix_place", lambda ctx: matrix_job.place(ctx, folder, project, sid, settings),
                      f"Placing Source {sid}")
        elif action == "track":
            self._run("matrix_track", lambda ctx: matrix_job.track(ctx, folder, project, sid, settings),
                      f"Tracking drift for Source {sid}")
        elif action == "confirm":
            if not project_store.source(project, sid).get("runs"):
                QMessageBox.information(self, "Matrix", "Place this source first.")
                return
            matrix_job.confirm(folder, project, sid)
            self._matrix_refresh()
        elif action == "reopen":
            source_slots.reopen(project, sid)
            project_store.save(folder, project)
            self._matrix_refresh()
        elif action == "pin":
            src = project_store.source(project, sid)
            src.setdefault("pins", []).append({"timeline_s": args["timeline_s"], "source_t": args["source_t"]})
            project_store.save(folder, project)
            self.status_label.setText("Pin added. Track drift again to apply it.")
        elif action == "clear_pins":
            project_store.source(project, sid)["pins"] = []
            project_store.save(folder, project)
        elif action == "gaps":
            self._run("matrix_gaps", lambda ctx: matrix_job.measure_master_gaps(ctx, folder, project, settings),
                      "Measuring gaps between Source 1 files")
        elif action == "modes":
            project["matrix_settings"]["blend_modes"] = args["modes"]
            project_store.save(folder, project)
        elif action == "layer":
            project_store.source(project, sid)["layer"] = args["layer"]
            project_store.save(folder, project)
        elif action == "crossover":
            project["matrix_settings"]["crossover"] = {"points_hz": args["points_hz"], "band_sources": args["band_sources"]}
            project_store.save(folder, project)
        elif action == "gap_range":
            if self.waveform.selection:
                project["matrix_settings"].setdefault("gap_ranges", []).append(list(self.waveform.selection))
                project_store.save(folder, project)
        elif action == "steady":
            ms = project["matrix_settings"]
            ms["steady_override"] = args["source_id"] is not None
            ms["steady_source"] = args["source_id"]
            project_store.save(folder, project)
        elif action == "build":
            self._run("matrix_build", lambda ctx: matrix_job.build(ctx, folder, project, settings)["output"],
                      "Building the matrix")

    def _matrix_refresh(self):
        self._update_lanes()
        if self.current_stage == "matrix":
            self._select_stage("matrix")

    def _done_matrix_place(self, _):
        self._matrix_refresh()
        self.status_label.setText("Placed. Check each file, drag any that landed wrong, then Track drift.")

    def _done_matrix_track(self, drift):
        self._matrix_refresh()
        self.status_label.setText(f"Drift tracked: {drift.get('confident_pct')}% of windows locked. Confirm when it looks right.")

    def _done_matrix_gaps(self, gaps):
        self._matrix_refresh()

    def _done_matrix_build(self, out):
        self._load_audio(out)
        self._matrix_refresh()
        self.status_label.setText("Matrix built.")

    def _file_dragged(self, sid, idx, start):
        src = project_store.source(self.project, sid)
        src.setdefault("overrides", {})[str(idx)] = start
        project_store.save(self.folder, self.project)
        self._matrix_request("place", {"source_id": sid})

    def _pin_at_playhead(self):
        if self.project and self.project.get("matrix"):
            self.status_label.setText(f"Playhead at {self.engine.pos / self.project['sample_rate']:.3f} s. "
                                      f"Enter it in the Matrix stage's sync pin fields.")

    def _update_lanes(self):
        if not self.project or not self.project.get("matrix"):
            self.lanes.set_data([], 1)
            return
        lanes = []
        end = 1.0
        master_runs = matrix_job.master_runs(self.project) if self.project["sources"][0]["files"] else []
        files = []
        for r in master_runs:
            t = r["knots_v"][0]
            for fi, length in zip(r["files"], r["file_lengths"]):
                files.append((fi, t, t + length, True))
                t += length
        lanes.append({"id": 1, "type": self.project["sources"][0]["type"], "files": files, "pins": []})
        for s in self.project["sources"][1:]:
            fl = [(p["index"], p["start"], p["end"], p.get("confident", True)) for p in s.get("placements") or []]
            lanes.append({"id": s["id"], "type": s["type"], "files": fl,
                          "pins": [p["timeline_s"] for p in s.get("pins", [])]})
        for lane in lanes:
            for _, a, b, _ in lane["files"]:
                end = max(end, b)
        self.lanes.set_data(lanes, end)

    # tags, export, presets, preferences
    def edit_tags(self):
        if not self.project:
            return
        d = TagsDialog(self.project, self)
        if d.exec():
            self.undo.record(self.project)
            d.apply_to(self.project)
            project_store.save(self.folder, self.project)

    def export(self):
        if not self.project:
            return
        d = ExportDialog(self.project, self)
        if not d.exec():
            return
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
            for w in (self.waveform, self.spectrum, self.lanes):
                w.dark = self.dark
                w.update()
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

        def work(ctx):
            return demucs_external.test(cfg["command"], cfg["env"], model)
        self._demucs_dialog = dialog
        self._run("demucs_test", work, "Testing external Demucs")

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
