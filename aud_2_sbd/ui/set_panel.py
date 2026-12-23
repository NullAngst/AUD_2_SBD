"""Line up for different shows: a grid with a row per song and a column per recording.

A cell shows how much of the song matches the lead and how closely. The lead of each song is picked in
its row; the rest are candidates for layers. The panel only shows and reports; the main window measures
(jobs/beat_map_job.py) and builds (jobs/set_job.py).
"""
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QHBoxLayout, QHeaderView, QLabel, QPushButton,
                             QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from aud_2_sbd import constants
from aud_2_sbd.core import set_builder, song_pair, track_coverage

VERDICTS = {"use": "✓", "listen": "?", "no": "✗"}
FLAGS = (("playback", "Playback", "Played over the PA: one recording only, copies would blur it"),
         ("own_version", "Own version", "Another arrangement (piano instead of the full band): kept out of the others' layers"),
         ("skip", "Leave out", "Not in the set"))


class SetPanel(QWidget):
    measure = pyqtSignal()
    changed = pyqtSignal()                       # a setting changed: the set needs building
    songs = pyqtSignal(int)                      # open a recording's song list
    renames = pyqtSignal()
    pair_by_hand = pyqtSignal(str)               # song key
    measure_again = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.note = QLabel("")
        self.note.setWordWrap(True)
        lay.addWidget(self.note)
        top = QHBoxLayout()
        self.match = QPushButton("Match the songs")
        self.match.setMinimumHeight(36)
        self.match.setToolTip("Finds how each song lies on its lead, beat by beat. What is already measured is kept.")
        self.match.clicked.connect(self.measure)
        top.addWidget(self.match)
        self.lists = QComboBox()
        self.lists.setMinimumWidth(220)
        self.lists.activated.connect(self._open_list)
        top.addWidget(self.lists)
        names = QPushButton("Renames")
        names.setToolTip("Titles that mean the same song, for working titles and spellings")
        names.clicked.connect(self.renames)
        top.addWidget(names)
        top.addStretch(1)
        top.addWidget(QLabel("Running order"))
        self.order = QComboBox()
        for value, label in set_builder.ORDERS:
            self.order.addItem(label, value)
        self.order.currentIndexChanged.connect(self._order_changed)
        top.addWidget(self.order)
        for text, step in (("Up", -1), ("Down", 1)):
            b = QPushButton(text)
            b.setToolTip("Moves the selected song; the order becomes your own")
            b.clicked.connect(lambda _=False, s=step: self._move(s))
            top.addWidget(b)
        lay.addLayout(top)
        self.table = QTableWidget(0, 0)
        self.table.verticalHeader().setVisible(False)
        self.table.itemChanged.connect(self._ticked)
        lay.addWidget(self.table, 1)
        row = QHBoxLayout()
        row.addWidget(QLabel("The other nights go"))
        self.mode = QComboBox()
        self.mode.addItem("under the lead", "under")
        self.mode.addItem("around the lead, as its room", "room")
        self.mode.currentIndexChanged.connect(lambda _: self._set("mode", self.mode.currentData()))
        row.addWidget(self.mode)
        self.levels = []
        for i in range(3):
            s = QDoubleSpinBox()
            s.setRange(-30, 0)
            s.setSingleStep(0.5)
            s.setSuffix(" dB")
            s.setKeyboardTracking(False)
            s.setAccessibleName(f"Level of layer {i + 1}")
            s.valueChanged.connect(self._levels_changed)
            row.addWidget(s)
            self.levels.append(s)
        self.room = QDoubleSpinBox()
        self.room.setRange(-20, 0)
        self.room.setSingleStep(0.5)
        self.room.setSuffix(" dB")
        self.room.setKeyboardTracking(False)
        self.room.setAccessibleName("Level of the room")
        self.room.valueChanged.connect(lambda v: self._set("room_db", v))
        row.addWidget(self.room)
        self.vocal = QCheckBox("Turn its singer down in the centre")
        self.vocal.toggled.connect(lambda on: self._set("lower_vocal", on))
        row.addWidget(self.vocal)
        row.addStretch(1)
        again = QPushButton("Measure the selected song again")
        again.clicked.connect(lambda: self._selected() and self.measure_again.emit(self._selected()))
        row.addWidget(again)
        by_hand = QPushButton("Pair by hand")
        by_hand.setToolTip("Say which song of another recording the selected one is")
        by_hand.clicked.connect(lambda: self._selected() and self.pair_by_hand.emit(self._selected()))
        row.addWidget(by_hand)
        lay.addLayout(row)
        self.project, self.entries, self.filling = None, [], False

    def show_set(self, project, entries, maps, can_lower_vocal):
        """entries: set_builder rows (left-out songs included). maps: measured pairs by pair id."""
        self.filling = True
        self.project, self.entries = project, entries
        s = set_builder.settings(project)
        names = {src["id"]: track_coverage.short_label(src) for src in project["sources"]}
        ids = [src["id"] for src in project["sources"]]
        self.lists.clear()
        self.lists.addItem("Songs of...", None)
        for sid in ids:
            self.lists.addItem(f"Songs of Recording {sid} ({names[sid]})", sid)
        self.order.setCurrentIndex(max(self.order.findData(s["order"]), 0))
        self.mode.setCurrentIndex(max(self.mode.findData(s["mode"]), 0))
        room = s["mode"] == "room"
        for spin, v in zip(self.levels, s["levels_db"]):
            spin.setValue(float(v))
        for spin in self.levels:
            spin.setVisible(not room)
        self.room.setValue(float(s.get("room_db") or constants.ROOM_LEVEL_DB))
        self.room.setVisible(room)
        self.vocal.setVisible(room)
        self.vocal.setChecked(bool(s["lower_vocal"]) and can_lower_vocal)
        self.vocal.setEnabled(can_lower_vocal)
        self.vocal.setToolTip("Two singers from two nights clash. This separates the voice first, which takes about as long as the show or "
                              "longer." if can_lower_vocal else "Needs the AI build, or your own Demucs set in Settings.")
        self.table.clear()
        self.table.setColumnCount(2 + len(ids) + len(FLAGS))
        self.table.setHorizontalHeaderLabels(["Song", "Lead"] + [f"{sid}: {names[sid]}" for sid in ids] + [f[1] for f in FLAGS])
        self.table.setRowCount(len(entries))
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for r, e in enumerate(entries):
            title = QTableWidgetItem(e["title"])
            title.setFlags(title.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.table.setItem(r, 0, title)
            lead = QComboBox()
            for sid in e["members"]:
                lead.addItem(f"{sid}: {names[sid]}", sid)
            lead.setCurrentIndex(lead.findData(e["lead"]))
            lead.currentIndexChanged.connect(lambda _, k=e["key"], w=lead: self._song(k, "lead", w.currentData()))
            self.table.setCellWidget(r, 1, lead)
            for c, sid in enumerate(ids):
                item = self._cell(e, sid, maps.get(set_builder.pair_id(e, sid)))
                self.table.setItem(r, 2 + c, item)
            for c, (key, _label, tip) in enumerate(FLAGS):
                item = QTableWidgetItem("")
                item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsSelectable)
                item.setCheckState(Qt.CheckState.Checked if e.get(key) else Qt.CheckState.Unchecked)
                item.setData(Qt.ItemDataRole.UserRole, (e["key"], key))
                item.setToolTip(tip)
                self.table.setItem(r, 2 + len(ids) + c, item)
        lone = [e["title"] for e in entries if len(e["members"]) == 1]
        self.note.setText("Different shows in this project, so it is put together song by song. Pick who leads each song; the others fill in "
                          "around it." + (f" Only one recording has: {', '.join(lone)}." if lone else ""))
        self.filling = False

    def _cell(self, e, sid, pair):
        if sid not in e["members"]:
            text, tip = "", "Did not play it"
        elif sid == e["lead"]:
            text, tip = "lead", ""
        elif sid not in set_builder.candidates(e):
            text, tip = "not used", "Playback and songs in their own version use one recording"
        elif pair is None:
            text, tip = "not measured", "Press Match the songs"
        else:
            verdict, why = song_pair.verdict(pair)
            acc = f", {pair['p90_ms']:g} ms" if pair.get("p90_ms") is not None else ""
            text = f"{VERDICTS[verdict]} {100 * pair['coverage']:.0f}%{acc}"
            tip = why + (f". Pitch {pair['cents']:+.1f} cents" if abs(pair.get("cents", 0)) >= 0.5 else "") + \
                (f". {pair['error']}" if pair.get("error") else "")
        item = QTableWidgetItem(text)
        item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        item.setToolTip(tip)
        return item

    def _selected(self):
        r = self.table.currentRow()
        return self.entries[r]["key"] if 0 <= r < len(self.entries) else ""

    def _open_list(self, _index):
        sid = self.lists.currentData()
        self.lists.setCurrentIndex(0)
        if sid is not None:
            self.songs.emit(sid)

    def _set(self, key, value):
        if not self.filling and self.project is not None:
            set_builder.settings(self.project)[key] = value
            self.changed.emit()

    def _levels_changed(self, _):
        self._set("levels_db", [s.value() for s in self.levels])

    def _song(self, key, field, value):
        if not self.filling:
            set_builder.settings(self.project)["songs"].setdefault(key, {})[field] = value
            self.changed.emit()

    def _ticked(self, item):
        what = item.data(Qt.ItemDataRole.UserRole)
        if what and not self.filling:
            self._song(what[0], what[1], item.checkState() == Qt.CheckState.Checked)

    def _order_changed(self, _):
        if not self.filling and self.order.currentData() == "manual":
            set_builder.settings(self.project)["order_list"] = [e["key"] for e in self.entries]
        self._set("order", self.order.currentData())

    def _move(self, step):
        r = self.table.currentRow()
        if not 0 <= r < len(self.entries) or not 0 <= r + step < len(self.entries):
            return
        keys = [e["key"] for e in self.entries]
        keys[r], keys[r + step] = keys[r + step], keys[r]
        s = set_builder.settings(self.project)
        s["order"], s["order_list"] = "manual", keys
        self.changed.emit()
        self.table.setCurrentCell(r + step, 0)
