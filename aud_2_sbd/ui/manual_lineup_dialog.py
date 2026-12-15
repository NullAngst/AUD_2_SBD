"""Fix by hand: Recording 1 over the recording being lined up, both playing through the current
pins, with sync pins, song-end marks and trim. For the stretch the automatic lineup cannot hear.

Keys: 1 / 2 pin track 1 / 2 at its cursor, Shift+1 / Shift+2 mark a song end, [ ] nudge the
cursor 1 ms, { } one sample, + - zoom, Z fit, Space play.

Uses the main window's engine, jobs and undo (win)."""
import numpy as np
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtWidgets import (QButtonGroup, QDialog, QHBoxLayout, QLabel, QMessageBox, QPushButton, QScrollArea,
                             QSplitter, QVBoxLayout)

from aud_2_sbd import constants
from aud_2_sbd.core import lane_mix, pin_match, project_store, run_map, source_slots, sync_pins, waveform_pyramid
from aud_2_sbd.jobs import lineup_job, matrix_job
from aud_2_sbd.ui.lineup_panel import LineupPanel
from aud_2_sbd.ui.time_text import clock
from aud_2_sbd.ui.timeline_view import TimelineView


class ManualLineupDialog(QDialog):
    def __init__(self, win, source_id):
        super().__init__(win)
        self.win = win
        self.setWindowTitle("Fix by hand")
        self.resize(1400, 820)
        self.track2 = source_id
        self.cursors = {0: None, 1: None}
        self.active_lane = 0
        self.match_on = True
        self.lane_audio = {}
        self.mix = None
        lay = QVBoxLayout(self)
        split = QSplitter(Qt.Orientation.Horizontal)
        left = QSplitter(Qt.Orientation.Vertical)
        self.timeline = TimelineView()
        self.timeline.lane_clicked.connect(self._lane_clicked)
        self.timeline.pin_moved.connect(self._pin_moved)
        self.timeline.seek.connect(self._seek)
        left.addWidget(self.timeline)
        split.addWidget(left)
        self.panel = LineupPanel()
        self.panel.request.connect(self._request)
        scroll = QScrollArea()
        scroll.setWidget(self.panel)
        scroll.setWidgetResizable(True)
        scroll.setMinimumWidth(380)
        split.addWidget(scroll)
        split.setSizes([1000, 400])
        lay.addWidget(split, 1)
        row = QHBoxLayout()
        self.play = QPushButton("Play")
        self.play.clicked.connect(self._play_pause)
        row.addWidget(self.play)
        self.time = QLabel("")
        row.addWidget(self.time)
        row.addStretch(1)
        group = QButtonGroup(self)
        for label, key in (("Track 1", "1"), ("Track 2", "2"), ("Both", "both")):
            b = QPushButton(label)
            b.setCheckable(True)
            b.setChecked(key == "both")
            b.clicked.connect(lambda _=False, k=key: self._solo(k))
            group.addButton(b)
            row.addWidget(b)
        fit = QPushButton("Fit")
        fit.clicked.connect(self.timeline.zoom_to_fit)
        row.addWidget(fit)
        done = QPushButton("Done")
        done.clicked.connect(self.accept)
        row.addWidget(done)
        lay.addLayout(row)
        self.status = QLabel("Click a lane on a hit, press 1 or 2 to pin it there.")
        lay.addWidget(self.status)
        keys = (("Space", self._play_pause), ("1", lambda: self._request("pin", {"lane": 1})),
                ("2", lambda: self._request("pin", {"lane": 2})),
                ("Shift+1", lambda: self._request("end", {"lane": 1})), ("!", lambda: self._request("end", {"lane": 1})),
                ("Shift+2", lambda: self._request("end", {"lane": 2})), ("@", lambda: self._request("end", {"lane": 2})),
                ("[", lambda: self._request("nudge", {"amount": -1.0})),
                ("]", lambda: self._request("nudge", {"amount": 1.0})),
                ("{", lambda: self._request("nudge", {"amount": "-s"})),
                ("}", lambda: self._request("nudge", {"amount": "+s"})),
                ("+", lambda: self.timeline.zoom(0.5)), ("=", lambda: self.timeline.zoom(0.5)),
                ("-", lambda: self.timeline.zoom(2.0)), ("Z", self.timeline.zoom_to_fit))
        for key, fn in keys:
            QShortcut(QKeySequence(key), self, activated=fn)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(33)
        self._load_lanes()

    @property
    def project(self):
        return self.win.project

    # lanes
    def _load_lanes(self):
        ids = [1, self.track2]
        folder, project, settings = self.win.folder, self.win.project, self.win.settings

        def work(ctx):
            out = {}
            for k, sid in enumerate(ids):
                ctx.status(f"Preparing Recording {sid}")
                audio, path = matrix_job.source_audio(ctx, folder, project, sid, settings,
                                                      sub=lambda f, k=k: ctx.progress((k + f * 0.7) / len(ids)))
                pyr = waveform_pyramid.Pyramid.build(audio, self.win.pyramid_cache(path))
                out[sid] = (str(path), audio, pyr)
            return out
        self.win.run_job("lanes", work, "Preparing the lanes", on_done=self._lanes_ready)

    def _lanes_ready(self, out):
        for sid, (path, audio, pyr) in out.items():
            self.lane_audio[sid] = (path, audio, pyr)
        self._show_lanes()

    def _runs(self, sid):
        return lineup_job.runs_for(self.project, sid)

    def _show_lanes(self):
        if 1 not in self.lane_audio or self.track2 not in self.lane_audio:
            return
        sr = self.project["sample_rate"]
        a1, a2 = self.lane_audio[1][1], self.lane_audio[self.track2][1]
        r1, r2 = self._runs(1), self._runs(self.track2)
        total = max(run_map.end_time(r1, a1.shape[0] / sr), run_map.end_time(r2, a2.shape[0] / sr), 1.0)
        self.timeline.set_lanes([self._lane(1, 0), self._lane(self.track2, 1)], total)
        self.mix = lane_mix.LaneMix(sr, int(total * sr))
        self.mix.add(a1, r1)
        self.mix.add(a2, r2)
        self.mix.set_gains((0.5, 0.5))
        self.win.engine.set_sources(self.mix, None, sr)
        self.win.engine.set_chain(None)
        self.win.engine.seek(0)
        self.panel.set_sources(self.project["sources"], self.track2)
        self._refresh()

    def _lane(self, sid, index):
        src = project_store.source(self.project, sid)
        sr = self.project["sample_rate"]
        runs = self._runs(sid)
        state = project_store.source(self.project, self.track2).get("lineup") or sync_pins.new_state()
        if index == 0:
            def src_t(v):
                return float(run_map.to_source(runs, np.array([v]))[0]) if runs else v
            pins = [(src_t(p["t1"]), i + 1, p["t2"] is not None) for i, p in enumerate(state.get("pairs", []))
                    if p["t1"] is not None]
            info = ["Track 1, the timeline", f"Recording 1 ({src['type']})"]
            cursor = None if self.cursors[0] is None else src_t(self.cursors[0])
            ends = [src_t(t) for t in src.get("track_ends", [])]
        else:
            pins = [(p["t2"], i + 1, p["t1"] is not None) for i, p in enumerate(state["pairs"]) if p["t2"] is not None]
            info = [f"Recording {sid} ({src['type']})", "Locked" if src.get("confirmed") else "Not locked"]
            cursor = self.cursors[1]
            ends = list(src.get("track_ends", []))
        trim = src.get("trim") or {}
        return {"name": f"{index + 1}. {src['type']}", "info": info, "pyramid": self.lane_audio[sid][2], "sr": sr,
                "runs": runs, "cursor": cursor, "pins": pins, "ends": ends,
                "trim": (trim.get("start"), trim.get("end")) if trim and index == 1 else None,
                "active": self.active_lane == index}

    def _refresh(self):
        src2 = project_store.source(self.project, self.track2)
        st = lineup_job.state(src2)
        res = lineup_job.solve(self.project, self.track2) if sync_pins.complete_pairs(st) else \
            {"pairs": 0, "segments": [], "problems": [], "runs": []}
        open_ = sync_pins.open_pair(st)
        if open_ is not None and not res["problems"]:
            res["problems"] = [f"Pin {open_[0] + 1} still needs its track {open_[1]} side"]
        project_store.save(self.win.folder, self.project)
        if 1 in self.lane_audio and self.track2 in self.lane_audio:
            self.timeline.lanes = [self._lane(1, 0), self._lane(self.track2, 1)]
            if self.mix is not None:
                self.mix.set_runs(0, self._runs(1))
                self.mix.set_runs(1, self._runs(self.track2))
                self.win.engine.seek(self.win.engine.pos)
        self.panel.set_sources(self.project["sources"], self.track2)
        self.panel.show_result(src2, res, lambda t: clock(t, ms=True))
        self.timeline.update()

    # input
    def _seek(self, t):
        self.win.engine.seek(int(t * self.project["sample_rate"]))
        self.timeline.set_playhead(t)

    def _lane_clicked(self, lane, t, t_src):
        self.active_lane = lane
        sid = 1 if lane == 0 else self.track2
        runs = self._runs(sid)
        if not np.isfinite(t_src):
            self.status.setText("That spot is outside this recording.")
            return
        v = float(run_map.to_timeline(runs, np.array([t_src]))[0]) if runs else t_src
        self.cursors[lane] = v if lane == 0 else t_src
        if np.isfinite(v):
            self._seek(v)
        self._refresh()

    def _pin_moved(self, lane, index, t_src):
        st = lineup_job.state(project_store.source(self.project, self.track2))
        on_lane = [i for i, p in enumerate(st["pairs"]) if p[f"t{lane + 1}"] is not None]
        if index >= len(on_lane):
            return
        self.win.undo.record(self.project)
        if lane == 0:
            runs = self._runs(1)
            t_src = float(run_map.to_timeline(runs, np.array([t_src]))[0]) if runs else t_src
        sync_pins.move_pin(st, on_lane[index], lane + 1, t_src)
        self._refresh()

    def _request(self, action, args):
        src2 = project_store.source(self.project, self.track2)
        st = lineup_job.state(src2)
        sr = self.project["sample_rate"]
        if action == "pick":
            if args.get("source_id") and args["source_id"] != self.track2:
                self.track2 = args["source_id"]
                self.cursors[1] = None
                self._load_lanes()
            return
        if action == "match":
            self.match_on = args["on"]
        elif action in ("pin", "end"):
            t = self.cursors[args["lane"] - 1]
            if t is None:
                self.status.setText(f"Click lane {args['lane']} first, on the hit you want.")
                return
            self.win.undo.record(self.project)
            if action == "pin":
                i = sync_pins.add_pin(st, args["lane"], t)
                pair = st["pairs"][i]
                if self.match_on and pair["t1"] is not None and pair["t2"] is not None:
                    self._match_pin(st, i)
            else:
                lineup_job.add_song_end(self.project, 1 if args["lane"] == 1 else self.track2, t)
            self._refresh()
        elif action == "nudge":
            lane = self.active_lane
            if self.cursors[lane] is None:
                return
            step = args["amount"] / 1000 if isinstance(args["amount"], float) else \
                (1 if args["amount"] == "+s" else -1) / sr
            self.cursors[lane] = max(0.0, self.cursors[lane] + step)
            self._refresh()
        elif action in ("goto_pin", "move_pin", "delete_pin"):
            i = args["index"]
            if i >= len(st["pairs"]):
                return
            pair = st["pairs"][i]
            if action == "goto_pin":
                self.cursors = {0: pair["t1"], 1: pair["t2"]}
                if pair["t1"] is not None:
                    self._seek(pair["t1"])
                    self.timeline.center_on(pair["t1"])
            else:
                self.win.undo.record(self.project)
                if action == "move_pin":
                    for lane in (1, 2):
                        if self.cursors[lane - 1] is not None:
                            sync_pins.move_pin(st, i, lane, self.cursors[lane - 1])
                else:
                    del st["pairs"][i]
            self._refresh()
        elif action == "trim":
            self.win.undo.record(self.project)
            if args["which"] == "clear":
                lineup_job.set_trim(self.project, self.track2, start="clear", end="clear")
            elif self.cursors[1] is None:
                self.status.setText("Click lane 2 where the show starts or ends first.")
                return
            else:
                lineup_job.set_trim(self.project, self.track2, **{args["which"]: self.cursors[1]})
            self._refresh()
        elif action == "auto_place":
            folder, project, settings, sid = self.win.folder, self.project, self.win.settings, self.track2
            self.win.run_job("matrix_place", lambda ctx: matrix_job.place(ctx, folder, project, sid, settings),
                             f"Placing Recording {sid}", on_done=lambda _: self._show_lanes())
        elif action == "auto_drift":
            if not src2.get("runs"):
                QMessageBox.information(self, "Line up", "Add a sync pin pair (or use Auto place) first.")
                return
            folder, project, settings, sid = self.win.folder, self.project, self.win.settings, self.track2
            self.win.run_job("matrix_track", lambda ctx: lineup_job.auto_drift(ctx, folder, project, sid, settings),
                             f"Lining up Recording {sid}", on_done=lambda _: self._show_lanes())
        elif action == "lock":
            if not src2.get("runs"):
                QMessageBox.information(self, "Line up", "Line this recording up first.")
                return
            lineup_job.lock(self.win.folder, self.project, self.track2)
            self._refresh()
        elif action == "reopen":
            source_slots.reopen(self.project, self.track2)
            project_store.save(self.win.folder, self.project)
            self._refresh()

    def _match_pin(self, st, i):
        """Move track 2's side of pair i to where the music best matches track 1's side."""
        sr = self.project["sample_rate"]
        pair = st["pairs"][i]
        others = [(p["t1"], p["t2"]) for k, p in enumerate(st["pairs"])
                  if k != i and p["t1"] is not None and p["t2"] is not None]
        speed = None
        if others:
            near = min(others, key=lambda p: abs(p[1] - pair["t2"]))
            far = [p for p in others if p is not near]
            ref = min(far, key=lambda p: abs(p[1] - pair["t2"])) if far else None
            if ref and abs(ref[1] - near[1]) > 1.0:
                speed = (ref[0] - near[0]) / (ref[1] - near[1])
            else:
                speed = lineup_job.default_speed(project_store.source(self.project, self.track2))
        r1 = self._runs(1)
        t1_src = float(run_map.to_source(r1, np.array([pair["t1"]]))[0]) if r1 else pair["t1"]
        t2, sp, n = pin_match.refine(self.lane_audio[1][1], t1_src, self.lane_audio[self.track2][1], pair["t2"],
                                     sr, speed)
        if n < constants.PIN_MATCH_MIN_WINDOWS:
            self.status.setText(f"Pin {i + 1}: the music here did not match clearly, so the pin stays where you "
                                "clicked. Listen and nudge if needed, or pin a louder spot.")
            return
        moved = (t2 - pair["t2"]) * 1000
        pair["t2"] = t2
        self.cursors[1] = t2
        if speed is None and sp:
            st["speed_hint"] = sp
        self.status.setText(f"Pin {i + 1}: track 2 side moved {moved:+.1f} ms to match track 1 ({n} windows agree).")

    # playback
    def _solo(self, which):
        if self.mix is not None:
            self.mix.set_gains({"1": (1.0, 0.0), "2": (0.0, 1.0), "both": (0.5, 0.5)}[which])
            self.win.engine.seek(self.win.engine.pos)

    def _play_pause(self):
        self.win.play_pause()

    def _tick(self):
        eng = self.win.engine
        if not eng.length or not self.project:
            return
        sr = self.project["sample_rate"]
        pos = eng.pos / sr
        self.timeline.follow = eng.playing
        if eng.playing:
            self.timeline.set_playhead(pos)
        self.time.setText(f"{clock(pos, ms=True)} / {clock(eng.length / sr)}")
        self.play.setText("Pause" if eng.playing else "Play")

    def done(self, r):
        self.timer.stop()
        self.win.engine.pause()
        super().done(r)
