"""The main window's part for sets of different shows: the song grid on Line up, measuring the pairs,
renames, pairing by hand, and building the set."""
from PyQt6.QtWidgets import QInputDialog

from aud_2_sbd.core import cache_manager, project_store, set_builder, track_coverage
from aud_2_sbd.jobs import beat_map_job, set_job, shape_job


class SetPart:
    def _show_lineup(self):
        """Line up shows the grid for different shows, the usual page otherwise."""
        if not set_job.is_set(self.project):
            self.lineup_page.set_project(self.project, self._blend_ready())
            return
        entries, _ = set_job.songs(self.project, everything=True)
        self.lineup_page.show_set(self.project, entries, beat_map_job.load_maps(self.folder),
                                  set_job.can_lower_vocal(self.settings), self._blend_ready())

    def _set_changed(self):
        self.undo.record(self.project)
        self._stale()
        self._show_lineup()

    def _match_songs(self):
        folder, project, settings = self.folder, self.project, self.settings

        def shown(_):
            project_store.save(folder, project)
            self.status_label.setText("Songs matched. Next puts the set together.")
            self._show_lineup()
        self.run_job("match", lambda ctx: set_job.measure(ctx, folder, project, settings), "Matching the songs", shown)

    def _match_again(self, key):
        entries, _ = set_job.songs(self.project, everything=True)
        e = next((x for x in entries if x["key"] == key), None)
        if e:
            beat_map_job.forget(self.folder, [set_builder.pair_id(e, sid) for sid in e["members"]])
            cache = project_store.cache_dir(self.folder) / "pairs"
            for p in cache.glob("*.json") if cache.exists() else []:
                p.unlink(missing_ok=True)
            self._match_songs()

    def _renames(self):
        s = set_builder.settings(self.project)
        text = "\n".join(f"{a} = {b}" for a, b in s["renames"])
        text, ok = QInputDialog.getMultiLineText(self, "Renames", "Titles that mean the same song, one per line: working title = title", text)
        if ok:
            pairs = [line.split("=", 1) for line in text.splitlines() if "=" in line]
            s["renames"] = [[a.strip(), b.strip()] for a, b in pairs if a.strip() and b.strip()]
            self._set_changed()

    def _pair_by_hand(self, key):
        """Say which song of another recording a row is."""
        entries, lists = set_job.songs(self.project, everything=True)
        e = next((x for x in entries if x["key"] == key), None)
        names = track_coverage.labels(self.project)
        choices = {f"{sid} ({names[sid]}): {song['title']}": f"{sid}:{i}" for sid, songs in lists.items()
                   if e and sid not in e["members"] for i, song in enumerate(songs)}
        if not choices:
            self.status_label.setText("Every recording already has a song in this row.")
            return
        pick, ok = QInputDialog.getItem(self, "Pair by hand", f"\"{e['title']}\" is the same song as", list(choices), 0, False)
        if ok:
            set_builder.settings(self.project)["same"][choices[pick]] = key
            self._set_changed()

    def _build_output(self, ctx, build):
        """Build a blend or a set, shape it, and drop the working files nothing plays from. build(ctx) gives a
        path; the first four fifths of the progress are its."""
        from aud_2_sbd.jobs.matrix_job import _Sub
        folder, project = self.folder, self.project
        project["matrix_settings"].pop("stale", None)
        out = build(_Sub(ctx, ctx.sub(0.0, 0.85)))
        cache_manager.tidy_blend(project_store.cache_dir(folder), out)
        return out, shape_job.run(_Sub(ctx, ctx.sub(0.85, 0.15)), folder, project, out)

    def build_set(self):
        folder, project, settings = self.folder, self.project, self.settings
        self.run_job("blend", lambda ctx: self._build_output(ctx, lambda c: set_job.build(c, folder, project, settings)["output"]),
                     "Putting the set together")
