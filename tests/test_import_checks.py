"""What import looks for: steps between split lossy files, the pilot tone, cards, dates, names, track lists."""
import numpy as np
from scipy import signal

from aud_2_sbd import constants
from aud_2_sbd.core import (date_check, join_files, pilot_tone, preshow_trim, recording_card, source_slots, track_names,
                            track_points_import, working_file)

SR = 44100


def _memmap(path, x):
    arr, tmp = working_file.create(path, len(x), 2)
    arr[:] = x
    return working_file.finish(arr, tmp, path)


def _sine(seconds, hz=220.0, level=0.3):
    t = np.arange(int(seconds * SR)) / SR
    return (level * np.sin(2 * np.pi * hz * t))[:, None].repeat(2, 1).astype(np.float32)


def test_a_step_between_lossy_files_is_smoothed(tmp_path):
    x = _sine(2)
    a, b = x[:SR].copy(), x[SR:] + 0.08                     # the second half sits a step higher
    b[4000:] -= 0.08
    b[:4000] -= np.linspace(0, 0.08, 4000, dtype=np.float32)[:, None]
    y, starts, healed = join_files.join([a, b], tmp_path / "j.npy", 2, SR, [True, True])
    assert healed == 1 and starts == [0, SR] and len(y) == 2 * SR
    normal = np.abs(np.diff(x[:, 0])).max()
    assert np.abs(np.diff(y[SR - 100:SR + 100, 0])).max() < 1.3 * normal
    y, _, healed = join_files.join([a, b], tmp_path / "k.npy", 2, SR, [False, True])
    assert healed == 0 and np.array_equal(y, np.concatenate([a, b]))
    y, _, healed = join_files.join([x[:SR], x[SR:]], tmp_path / "c.npy", 2, SR, [True, True])
    assert healed == 0 and np.array_equal(y, x)


def test_pilot_tone(tmp_path):
    noise = np.random.default_rng(0).standard_normal((8 * SR, 2)) * 0.05
    music = signal.sosfilt(signal.butter(6, 16000, fs=SR, output="sos"), noise, axis=0).astype(np.float32)
    t = np.arange(len(music)) / SR
    with_tone = (music + 0.004 * np.sin(2 * np.pi * 19000 * t)[:, None]).astype(np.float32)
    assert not pilot_tone.detect(music, SR)["found"]
    found = pilot_tone.detect(with_tone, SR)
    assert found["found"] and found["db"] >= constants.PILOT_MIN_DB
    y = pilot_tone.remove(_memmap(tmp_path / "x.npy", with_tone), tmp_path / "y.npy", SR)
    assert not pilot_tone.detect(y, SR)["found"]
    f, before = signal.welch(with_tone[:, 0], SR, nperseg=4096)
    _, after = signal.welch(y[:, 0], SR, nperseg=4096)
    keep = (f > 50) & (f < 15000)
    assert np.abs(10 * np.log10(after[keep] / before[keep])).max() < 0.1
    assert after[np.argmin(np.abs(f - 19000))] < before[np.argmin(np.abs(f - 19000))] * 1e-6


def _music(seed=0, seconds=70):
    from tests.conftest import music_like
    x = music_like(SR, seconds, seed)
    rng = np.random.default_rng(seed + 50)
    air = signal.sosfilt(signal.butter(2, 3000, "highpass", fs=SR, output="sos"), rng.standard_normal((len(x), 2)), axis=0) * 0.02
    side = signal.sosfilt(signal.butter(2, 200, "highpass", fs=SR, output="sos"), rng.standard_normal(len(x))) * 0.03
    swell = (0.35 + 0.65 * (np.sin(2 * np.pi * np.arange(len(x)) / SR / 17) > 0))[:, None]     # loud and quiet stretches
    return ((x * 0.6 + air + np.stack([side, -side], 1)) * swell).astype(np.float32)


def test_cards_name_what_is_wrong():
    x = _music()
    made = {
        "clean": x,
        "clipped": np.clip(x, -0.18, 0.18),
        "thin": np.repeat(x.mean(axis=1, keepdims=True), 2, axis=1),
        "muffled": signal.sosfilt(signal.butter(4, 3000, fs=SR, output="sos"), x, axis=0).astype(np.float32),
        "quiet": x * 0.05,
    }
    env = np.sqrt(signal.sosfiltfilt(signal.butter(1, 20, fs=SR, output="sos"), (x ** 2).mean(axis=1)).clip(1e-8))
    made["squashed"] = np.tanh(x / env[:, None] * 0.7).astype(np.float32) * 0.5
    cards = {k: {"id": i, "type": "AUD", "card": recording_card.measure(v, SR)} for i, (k, v) in enumerate(made.items(), 1)}
    others = [cards["clean"]["card"]] * 2
    assert recording_card.signs(cards["clean"], others) == []
    assert recording_card.summary(cards["clean"], others) == "clean and open"
    for k in ("clipped", "thin", "muffled", "quiet", "squashed"):
        assert k in recording_card.signs(cards[k], others), k
    assert recording_card.weight(cards["clipped"], others) == 0.55 and recording_card.weight(cards["quiet"], others) == 0.9
    assert recording_card.suggested_lead([cards["muffled"], cards["clean"]]) == cards["clean"]["id"]
    board = dict(cards["quiet"], type="SBD")
    assert recording_card.suggested_lead([cards["clean"], board]) == board["id"]
    ear = dict(cards["thin"], label="IEM (in-ear feed)")
    assert recording_card.weight(ear) == 1.0 and recording_card.summary(ear).startswith("in-ear feed, dry")


def test_dates():
    assert date_check.readings("2001-06-15 Hall") == [{"2001-06-15"}]
    assert date_check.readings("Hall 15.06.2001") == [{"2001-06-15"}]
    assert date_check.readings("06-15-2001") == [{"2001-06-15"}] and date_check.readings("20010615") == [{"2001-06-15"}]
    assert date_check.ambiguous("05-06-2001") == [["2001-05-06", "2001-06-05"]]
    assert date_check.mismatches("2001-06-15", [("folder", "Hall 2001-06-16")]) == [("folder", ["2001-06-16"])]
    assert not date_check.mismatches("2001-06-05", [("folder", "Hall 05-06-2001")])
    project = {"name": "p", "tags": {"date": "2001-06-15"}, "sources": [
        {"id": 1, "files": [{"original": "a.flac", "folder": "Band 2001-06-16 Hall"}]},
        {"id": 2, "files": [{"original": "b.flac", "folder": "x"}], "show_date": "2001-06-14"}]}
    text = " ".join(date_check.warnings(project))
    assert "2001-06-16" in text and "marked as the same show" in text


def test_labels_drive_the_rules():
    src = {"type": "AUD", "layer": {}}
    source_slots.set_label(src, "IEM (in-ear feed)")
    assert src["type"] == "SBD"
    source_slots.set_label(src, "AUD-board (open mics mixed at a desk)")
    assert src["type"] == "AUD" and src["label"].startswith("AUD-board")
    source_slots.set_label(src, "someone's phone")
    assert src["type"] == "Other"


def test_track_points(tmp_path):
    (tmp_path / "a.cue").write_text('PERFORMER "X"\nFILE "a.wav" WAVE\n  TRACK 01 AUDIO\n    TITLE "One"\n    INDEX 01 00:00:00\n'
                                    '  TRACK 02 AUDIO\n    TITLE "Two"\n    INDEX 00 03:58:00\n    INDEX 01 04:00:37\n')
    points = track_points_import.load(tmp_path / "a.cue")
    assert points[0] == {"t": 0.0, "title": "One"} and abs(points[1]["t"] - (240 + 37 / 75)) < 1e-6
    (tmp_path / "l.txt").write_text("0.000000\t0.000000\tOne\n\\\t100\t200\n61.500000\t70.0\tTwo\n")
    assert track_points_import.load(tmp_path / "l.txt") == [{"t": 0.0, "title": "One"}, {"t": 61.5, "title": "Two"}]
    (tmp_path / "p.kdenlive").write_text(
        '<mlt><profile frame_rate_num="30" frame_rate_den="1"/>'
        '<producer id="chain0"><property name="resource">/home/someone/music/01 One.flac</property></producer>'
        '<producer id="chain1"><property name="resource">/home/someone/music/02. Two.flac</property></producer>'
        '<playlist id="main_bin"><entry producer="chain0"/></playlist>'
        '<playlist id="playlist0"><entry producer="chain0" in="00:00:00.000" out="00:00:09.967"/><blank length="00:00:02.000"/>'
        '<entry producer="chain1" in="0" out="149"/></playlist></mlt>')
    points = track_points_import.load(tmp_path / "p.kdenlive")
    assert [p["title"] for p in points] == ["One", "Two"]
    assert points[0]["t"] == 0.0 and abs(points[1]["t"] - 12.0) < 1 / 30
    assert "someone" not in str(points)


def test_preshow(tmp_path):
    rng = np.random.default_rng(0)
    x = rng.standard_normal((600 * 1000, 2)).astype(np.float32) * 0.02
    x[210 * 1000:] *= 6
    found = preshow_trim.suggest(x, 1000)
    assert found is not None and abs(found - 210) <= 15
    assert preshow_trim.suggest(x[210 * 1000:], 1000) is None


def _song(seed, seconds=40):
    rng = np.random.default_rng(seed)
    n = int(seconds * 22050)
    x, t = np.zeros(n), np.arange(22050) / 22050
    scale = rng.permutation(12)[:5]
    for i in range(seconds - 1):
        for semis in rng.choice(scale, 3):
            f = 130.8 * 2 ** (semis / 12) * rng.choice([1, 2])
            x[i * 22050:(i + 1) * 22050] += sum(np.sin(2 * np.pi * f * k * t) / k for k in (1, 2, 3)) * np.exp(-t) * 0.1
    return (x + rng.normal(0, 0.003, n)).astype(np.float32)


def test_names_by_matching():
    from aud_2_sbd.core import song_locator
    songs = [_song(s) for s in range(1, 5)]
    titled = [(f"Song {i + 1}", song_locator.features(x)) for i, x in enumerate(songs)]
    rng = np.random.default_rng(9)
    pieces = [song_locator.features((songs[i] * 0.5 + rng.normal(0, 0.01, len(songs[i]))).astype(np.float32)) for i in (2, 0, 3)]
    pieces.append(song_locator.features(_song(77)))
    names = track_names.name_pieces(pieces, titled)
    assert [n["title"] for n in names[:3]] == ["Song 3", "Song 1", "Song 4"]
    assert names[3]["title"] == ""
    show = song_locator.features(np.concatenate([_song(50, 10)] + songs[:3]))
    found = track_names.split_long(show, titled[:3], 130.0)
    assert [f["title"] for f in found] == ["Song 1", "Song 2", "Song 3"]
    assert abs(found[1]["start"] - 50) < 3 and found[0]["end"] == found[1]["start"]
