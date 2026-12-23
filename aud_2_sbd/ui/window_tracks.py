"""The main window's part for Tracks and Export beyond the splits themselves: level and tone per track,
track points from files, the pre-show suggestion, track details, and where the loudness lands."""
import copy

from PyQt6.QtWidgets import QFileDialog, QMessageBox

from aud_2_sbd import constants
from aud_2_sbd.core import (export_master, export_render, preshow_trim, project_store, set_level, split_markers, stage_registry,
                            stage_release_eq, track_edit, track_points_import, working_file)
from aud_2_sbd.jobs import export_job, shape_job
from aud_2_sbd.ui.track_details_dialog import TrackDetailsDialog


class TracksPart:
    # ---- level, tone and width per track
    def _shape_changed(self, key, on):
        self.undo.record(self.project)
        self.project.setdefault("shape", {})[key] = on
        self._reshape()

    def _track_flag(self, idx, key, value):
        self.undo.record(self.project)
        m = self.project["markers"][idx]
        if value in (None, False):
            m.pop(key, None)
        else:
            m[key] = value
        project_store.save(self.folder, self.project)
        if key != "break":
            self._reshape()

    def _reshape(self):
        """Work out the per-track shaping again and play the result."""
        project_store.save(self.folder, self.project)
        base = self._base_path()
        if not base:
            return
        folder, project = self.folder, self.project
        if not shape_job.wanted(project, working_file.frames(base) / project["sample_rate"]):
            project["shape_report"] = []
            self._shaped(base, base)
            return
        self.run_job("shape", lambda ctx: (base, shape_job.run(ctx, folder, project, base)), "Matching level and tone")

    def _done_shape(self, result):
        self._shaped(*result)
        self.status_label.setText("Ready.")

    def _shaped(self, base, path):
        self.shaped = (str(base), str(path))
        project_store.save(self.folder, self.project)
        if self.step in (2, 3):
            self._show_result()
        self._refresh_shape()

    def _refresh_shape(self):
        rows = self.project.get("shape_report") or []
        s = shape_job.settings(self.project)
        note = ""
        marks = split_markers.segments(self.project.get("markers") or [], 1e9)
        quiet = [bool(m.get("quiet")) for m in sorted(self.project.get("markers") or [], key=lambda m: m["t"])]
        lufs = [r["lufs"] for r in rows if r.get("lufs") is not None]
        if len(lufs) > 1 and len(lufs) == len(quiet) and len(marks) == len(quiet):
            spread = set_level.spread(lufs, quiet)
            note = f"The songs spread {spread:.1f} LU."
            if not s["level"] and set_level.suggested(lufs, quiet):
                note += " That is a lot for one show: \"Even out level and tone\" would help here."
        toned = sum(1 for r in rows if r.get("tone"))
        if toned and not s["level"]:
            note += f" {toned} song{'s' if toned > 1 else ''} only one recording has {'are' if toned > 1 else 'is'} eased toward the blend's sound."
        self.tracks_page.set_shape(s, rows, note.strip(), blend=self._multi())

    # ---- track points and the pre-show
    def _load_points(self):
        path, _ = QFileDialog.getOpenFileName(self, "Load track points", str(self.folder),
                                              "Track points (*.kdenlive *.mlt *.cue *.txt);;All files (*)")
        if not path:
            return
        try:
            points = track_points_import.load(path)
        except (ValueError, OSError, SyntaxError) as e:
            QMessageBox.warning(self, constants.APP_NAME, f"Could not read track points from that file:\n{e}")
            return
        total = self.engine.length / self.project["sample_rate"] if self.engine.length else 0.0
        points = [p for p in points if p["t"] < total]
        if self.project.get("markers") and QMessageBox.question(
                self, "Load track points", f"Replace the {len(self.project['markers'])} splits there are with these {len(points)}?"
        ) != QMessageBox.StandardButton.Yes:
            return
        self.undo.record(self.project)
        self.project["markers"] = [{"t": p["t"], "title": p["title"], "number": None} for p in points]
        self.project["splits_enabled"] = True
        self._markers_changed()

    def _suggest_trim(self):
        """Offer to start later when one recording runs long before the show (Tracks page)."""
        at = None
        if not self._multi() and self.engine.processed is not None and not track_edit.edits(self.project["sources"][0]) \
                and not self.project.get("trim_asked"):
            at = preshow_trim.suggest(self.engine.processed, self.project["sample_rate"])
            self.project["trim_asked"] = at is None
        self.tracks_page.suggest_trim(at)

    def _trim_start(self, at):
        src, sr = self.project["sources"][0], self.project["sample_rate"]
        before = copy.deepcopy(src.get("edits") or [])
        self.undo.record(self.project)
        track_edit.add(src, {"kind": "cut", "start": 0.0, "end": track_edit.to_imported(src, at, sr), "fade_s": 0.0,
                             "in_s": constants.PRESHOW_FADE_S}, sr)
        self.project["trim_asked"] = True
        self.tracks_page.suggest_trim(None)
        self._edits_changed(src["id"], before)

    def _repairs_from_tracks(self):
        sel = self.tracks_page.listen.timeline.selection
        src, sr = self.project["sources"][0], self.project["sample_rate"]
        if self._multi() or not sel:
            self._repairs(src["id"])
        else:
            self._repairs(src["id"], *(track_edit.to_imported(src, t, sr) for t in sel))

    def _track_details(self, idx):
        m = self.project["markers"][idx]
        d = TrackDetailsDialog(m.get("title") or f"Track {idx + 1}", m, self)
        if d.exec():
            self.undo.record(self.project)
            tone = m.get("no_tone")
            d.apply_to(m)
            project_store.save(self.folder, self.project)
            if m.get("no_tone") != tone:
                self._reshape()

    # ---- release EQ and loudness
    def _release_eq_changed(self, key, value, final):
        if not self.project:
            return
        self._begin_edit(("release_eq", key))
        live = self.project.setdefault("live", {})
        live.setdefault("release_eq", {})[key] = value
        self._refresh_release_eq()
        if final:
            self.engine.update_stage(live, "release_eq", self.project["sample_rate"], {})
            self._refresh_chain_list()
            self._end_edit()
            self._refresh_cleanup_controls()

    def _refresh_release_eq(self):
        self.cleanup_page.eq.release.set_values(stage_registry.values(self.project.get("live"), stage_release_eq),
                                                export_job.all_finished(self.project))

    def _measure_release_eq(self):
        proc, sr = self.engine.processed, self.project["sample_rate"]
        if proc is None:
            return

        def keep(spectrum):
            self.project.setdefault("live", {}).setdefault("release_eq", {})["spectrum"] = spectrum
            self.engine.update_stage(self.project["live"], "release_eq", sr, {})
            project_store.save(self.folder, self.project)
            self._refresh_release_eq()
            self.status_label.setText("Measured. The curve is drawn; tick \"Use this curve\" to hear it.")
        self.run_job("release_eq", lambda ctx: stage_release_eq.measure(proc, sr, ctx.progress), "Measuring the whole show", keep)

    def _check_loudness(self, target):
        """Where the release really lands: the cleanup chain over the whole show, then the limiter guard."""
        path = self._result_path()
        form = self.export_page.form
        if not path or form is None:
            return
        project, folder = copy.deepcopy(self.project), self.folder
        sr = project["sample_rate"]

        def work(ctx):
            src = working_file.open_read(path)
            out = project_store.cache_dir(folder) / "export_check.npy"
            show = export_render.render(src, sr, project.get("live") or {}, out, progress=ctx.sub(0.0, 0.6))
            tracks = shape_job.tracks(project, src.shape[0] / sr)
            raised = shape_job.raises(project, len(tracks))
            ceiling = float(stage_registry.values(project.get("live"), stage_registry.by_id("loudness"))["ceiling_db"])
            plan = export_master.plan(show, sr, target, ceiling, [(t["start"], t["end"], r) for t, r in zip(tracks, raised)],
                                      progress=ctx.sub(0.6, 0.4))
            out.unlink(missing_ok=True)
            return plan, [t["title"] for t in tracks]

        def show(result):
            plan, titles = result
            lands = plan["measured"] + plan["gain_db"]
            text = f"Lands at {lands:.1f} LUFS, {plan['gain_db']:+.1f} dB."
            if export_master.settled(plan) and plan["held_by"] is not None:
                text += f" Held there by {titles[plan['held_by']]}: louder than that and the limiter works too hard."
            lowered = [titles[k] for k, d in enumerate(plan["track_db"]) if d]
            if lowered:
                text += f" Raised a little less than planned: {', '.join(lowered)}."
            if self.export_page.form is form:
                form.show_landing(text)
            self.status_label.setText("Ready.")
        self.run_job("loudness_check", work, "Measuring the whole release", show)
