"""Pitch per file: shifted copies come back within 2 cents, a doubtful one is flagged, and the Speed
stage gives each file its own ratio."""
import numpy as np
import soxr

from aud_2_sbd.core import pitch_offset, stage_speed, working_file

SR = 22050


def _tune(seed, seconds=40, root=110.0):
    """Chords from a scale with overtones: partials where instruments have them."""
    rng = np.random.default_rng(seed)
    n = int(seconds * SR)
    x = np.zeros(n)
    t = np.arange(SR) / SR
    for i in range(int(seconds) - 1):
        for semis in rng.choice([0, 2, 4, 5, 7, 9, 11, 12, 14, 16], 3, replace=False):
            f = root * 2 ** (semis / 12)
            note = sum(np.sin(2 * np.pi * f * k * t) / k for k in range(1, 9)) * np.exp(-1.5 * t)
            x[i * SR:(i + 1) * SR] += note * 0.1
    x += rng.normal(0, 0.004, n)
    return np.stack([x, x], 1).astype(np.float32)


def _sharp(x, cents):
    """The same music running fast by that many cents."""
    return soxr.resample(x, SR * 2 ** (cents / 1200), SR, quality="VHQ")


def test_shifted_files_come_back():
    songs = [_tune(1), _tune(2), _tune(3)]
    shifts = [-25.0, 15.0, 14.0]
    files = [(_sharp(x, c), SR) for x, c in zip(songs, shifts)]
    rows = pitch_offset.measure_files(files, [(x, SR) for x in songs])
    for row, want in zip(rows, shifts):
        assert abs(row["cents"] - want) < 2.0 and row["confidence"] > 0.6
    # without a partner, against the A440 grid Source 1 sits on
    grid = float(np.median([pitch_offset.grid_offset(pitch_offset.partials(pitch_offset.to_rate(x, SR)))[0] for x in songs]))
    alone = pitch_offset.measure_files(files, [None] * 3, own_grid=grid)
    for row, want in zip(alone, shifts):
        assert abs(row["cents"] - want) < 4.0


def test_a_wrong_match_is_flagged():
    assert pitch_offset.check_against_neighbours([2.0, 60.0, 3.0], [0.8, 0.2, 0.7]) == ["ok", "check", "ok"]
    songs = [_tune(1), _tune(2), _tune(4, root=116.0)]
    noise = np.random.default_rng(5).normal(0, 0.1, songs[0].shape).astype(np.float32)
    rows = pitch_offset.measure_files([(songs[0], SR), (songs[1], SR), (songs[2], SR)],
                                      [(songs[0], SR), (noise, SR), (songs[2], SR)])
    assert rows[0]["flag"] == "ok" and rows[1]["confidence"] < 0.4


def test_digital_gets_one_offset_tape_keeps_its_own():
    use, _ = pitch_offset.settle([1.0, 2.0, 1.5], [0.8] * 3, "Handheld recorder")
    assert use == [0.0] * 3
    use, _ = pitch_offset.settle([-8.0, -7.0, -9.0], [0.8] * 3, "Handheld recorder")
    assert use == [-8.0] * 3
    use, flags = pitch_offset.settle([-3.0, -5.0, 26.0], [0.8] * 3, "Cassette")
    assert use == [-3.0, -5.0, -3.0] and flags[2] == "median"


def test_speed_stage_per_file(tmp_path):
    x = _tune(7, 12)
    arr, tmp = working_file.create(tmp_path / "in.npy", len(x), 2)
    arr[:] = x
    working_file.finish(arr, tmp, tmp_path / "in.npy")
    half = len(x) // 2
    params = {"cents": 0.0, "file_cents": [100.0, 0.0]}
    y = stage_speed.render(tmp_path / "in.npy", tmp_path / "out.npy", SR, params,
                           {"file_frames": [half, len(x) - half]})
    first = int(round(half * 2 ** (100 / 1200)))
    assert len(y) == first + len(x) - half
    assert np.array_equal(y[first:], x[half:])
    p = pitch_offset.pairwise(pitch_offset.partials(pitch_offset.to_rate(x[:half], SR)),
                              pitch_offset.partials(pitch_offset.to_rate(y[:first], SR)))
    assert abs(p[0] + 100) < 2.0
