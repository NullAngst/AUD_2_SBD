"""The main window's part for what is said and done about each recording: the cards on Add audio, repairs,
song lists, names by matching, and pitch per file. Mixed into MainWindow (ui/main_window.py), which owns
the project, the jobs and undo."""
import copy

from PyQt6.QtWidgets import QInputDialog, QMessageBox

from aud_2_sbd import constants
from aud_2_sbd.core import (matrix_place, project_store, recording_card, source_slots, stage_registry, stage_speed, track_edit,
                            working_file)
from aud_2_sbd.jobs import card_job, import_job, names_job, pitch_job, repair_job, set_job
from aud_2_sbd.ui.pitch_dialog import PitchDialog
from aud_2_sbd.ui.repairs_dialog import RepairsDialog
from aud_2_sbd.ui.songs_dialog import SongsDialog


class RecordingsPart:
    def _measure_cards_if_needed(self):
        """Recordings from an older project, or with files added, get their card in the background."""
        p = self.project
        if p and self.job is None and any(s.get("files") and not s.get("card") for s in p["sources"]):
            folder = self.folder
            self.run_job("cards", lambda ctx: card_job.run(ctx, folder, p), "Measuring the recordings")

    def _done_cards(self, _ids):
        self.status_label.setText("Ready.")
        if self.step == 0:
            self.add_page.show_project(self.project)

    def _recording_edited(self, sid, key, value):
        """A field on a recording's card changed."""
        if not self.project:
            return
        src = project_store.source(self.project, sid)
        repair = src.setdefault("repair", {})
        now = {"declip": lambda: bool(stage_registry.values(repair, stage_registry.by_id("declip")).get("enabled")),
               "pilot_filter": lambda: bool(stage_registry.values(repair, stage_registry.by_id("pilot")).get("enabled")),
               "label": lambda: src.get("label") or ""}.get(key, lambda: src.get(key))()
        if now == value:
            return
        self.undo.record(self.project)
        if key == "label":
            source_slots.set_label(src, value)
        elif key in ("declip", "pilot_filter"):
            repair.setdefault("declip" if key == "declip" else "pilot", {})["enabled"] = value
            if key == "declip":
                repair["declip"].setdefault("method", "Flat tops")
        else:
            src[key] = value
        if key == "other_show":
            source_slots_changed(self.project)
        project_store.save(self.folder, self.project)
        if key in ("declip", "pilot_filter"):
            self._recording_audio_changed(sid, same_length=True)
        elif key in ("label", "other_show", "layer_weight") and self._multi():
            self._stale()
        if key in ("show_date", "other_show", "label"):
            self.add_page.show_project(self.project)
        self._refresh_steps()

    def _recording_audio_changed(self, sid, same_length):
        """A recording sounds different from now on: render again, or line up again when its length changed."""
        if self._multi():
            if not same_length:
                pitch_job.forget_lineup(self.project, sid)
            self._stale()
        else:
            self._schedule_repair()

    # ---- repairs
    def _repairs(self, sid, start=None, end=None):
        """start, end: times on the waveform of what plays, for a project with one recording."""
        src = project_store.source(self.project, sid)
        path = import_job.working_path(project_store.cache_dir(self.folder), sid)
        if not path.exists():
            return
        sr, audio = self.project["sample_rate"], working_file.open_read(path)
        before = copy.deepcopy(src.get("edits") or [])
        self.undo.record(self.project)
        d = RepairsDialog(src, sr, lambda a, b: track_edit.quietest(audio, sr, a, b), start, end, self)
        d.exec()
        if d.changed:
            self._edits_changed(sid, before)

    def _edits_changed(self, sid, before):
        """Move the track marks with the audio and render again. before: the edits there were."""
        src = project_store.source(self.project, sid)
        if not self._multi():
            old, sr = dict(src, edits=before), self.project["sample_rate"]
            values = stage_registry.values(src.get("repair"), stage_speed)
            ratio = stage_speed.ratio(values) if values.get("enabled") else 1.0
            kept = []
            for m in sorted(self.project.get("markers") or [], key=lambda m: m["t"]):
                t = track_edit.map_time(src, track_edit.to_imported(old, m["t"] / ratio, sr), sr) * ratio
                if not kept or t - kept[-1]["t"] > 0.5:
                    kept.append(dict(m, t=t))
            self.project["markers"] = kept
            self._refresh_tracks()
        project_store.save(self.folder, self.project)
        self._recording_audio_changed(sid, same_length=False)
        self._refresh_steps()

    # ---- songs and names
    def _songs(self, sid):
        src = project_store.source(self.project, sid)
        d = SongsDialog(src, names_job.songs_of(self.project, sid), names_job.reference_for(self.project, sid) is not None, self)
        self._songs_dialog = d
        d.find_names.connect(lambda: self._find_names(sid, d))
        if not d.exec():
            self._songs_dialog = None
            return
        self._songs_dialog = None
        self._take_songs(sid, d.songs())

    def _find_names(self, sid, dialog):
        folder, project, settings = self.folder, self.project, self.settings
        dialog.message.setText("Matching. This takes a few minutes for a whole show.")
        self.run_job("names", lambda ctx: names_job.run(ctx, folder, project, sid, settings), "Finding the songs",
                     lambda r: self._songs_dialog and self._songs_dialog.set_songs(r["songs"], r["note"]))

    def _take_songs(self, sid, songs):
        """OK in the song list: the set uses it as it is; otherwise it becomes the track marks."""
        self.undo.record(self.project)
        src = project_store.source(self.project, sid)
        src["songs"] = songs
        if set_job.is_set(self.project):
            self._stale()
            self._show_lineup()
        else:
            runs = None
            ms = self.project.get("matrix_settings") or {}
            if self._multi():
                ids = ms.get("final_sources") or []
                runs = ms["final_runs"][ids.index(sid)] if sid in ids and ms.get("final_runs") else None
                if runs is None:
                    project_store.save(self.folder, self.project)
                    return
            old = {m.get("title"): m for m in self.project.get("markers") or []}
            marks = []
            for s in songs:
                t = matrix_place.map_time(runs, s["from"]) if runs else s["from"]
                if t is not None:
                    marks.append(dict(old.get(s["title"]) or {"number": None}, t=float(t), title=s["title"], verified=False))
            if marks:
                self.project["markers"], self.project["splits_enabled"] = marks, True
                self._markers_changed()
        project_store.save(self.folder, self.project)

    # ---- pitch per file
    def _pitch(self, sid):
        folder, project, settings = self.folder, self.project, self.settings

        def show(result):
            names, rows = result
            d = PitchDialog(project_store.source(project, sid), names, rows, self)
            if d.exec():
                self.undo.record(self.project)
                pitch_job.apply(self.project, sid, d.cents())
                self._stale()
                self.status_label.setText("Corrections taken. Line up again to use them.")
        self.run_job("pitch", lambda ctx: pitch_job.run(ctx, folder, project, sid, settings), "Measuring pitch file by file", show)

    # ---- another recording
    def _ask_recording(self):
        """(label, other show?) for a recording that is added to an open project, or None."""
        kind, ok = QInputDialog.getItem(self, "Add another recording", "What is it? Pick one or type your own.", constants.SOURCE_LABELS, 0, True)
        if not ok:
            return None
        which, ok = QInputDialog.getItem(self, "Add another recording", "Is it from", ["the same show", "a different show"], 0, False)
        return (kind, which == "a different show") if ok else None

    def _suggest_lead(self):
        """After import: say so when another recording would do better in front."""
        srcs = self.project["sources"]
        best = recording_card.suggested_lead(srcs) if len(srcs) > 1 else None
        if best and best != srcs[0]["id"]:
            self.status_label.setText(f"Going by its condition, Recording {best} would do better in front. See Add audio.")

    def _original_path(self):
        """What "Original" plays: Recording 1 as imported, with its repairs, so both run in step."""
        try:
            return repair_job.input_path(self.folder, self.project, 1)
        except (KeyError, OSError):
            return import_job.working_path(project_store.cache_dir(self.folder), 1)


def source_slots_changed(project):
    """Same show or different show was switched: what was built for the other way does not apply."""
    ms = project["matrix_settings"]
    for k in ("coverage", "set_songs", "set_report", "output"):
        ms.pop(k, None)
    if not set_job.is_set(project):
        project["markers"] = [m for m in project.get("markers") or [] if not m.get("set_key")]
    ms["stale"] = True


def warn(parent, text):
    QMessageBox.information(parent, constants.APP_NAME, text)
