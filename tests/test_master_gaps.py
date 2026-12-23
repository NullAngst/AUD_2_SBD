"""Source 1 in two files with audio missing between them (a power cut): a follower that kept
rolling measures the gap. Plus the edit rules that keep tape wobble and noise from becoming edits."""
import numpy as np

from aud_2_sbd import constants
from aud_2_sbd.core import dense_align, master_gaps
from tests.test_dense_align import SR, melody

SPEED = 1.012
MISSING = 30.0


def test_dense_gap_measure():
    show = melody(260, seed=9)
    a, b = show[:int(120 * SR)], show[int(150 * SR):]            # 30 s of the show missing in Source 1
    master = np.concatenate([a, b]).astype(np.float32)
    # the follower runs from show time 20 s to 240 s, fast by SPEED, in two files split at show time 100 s
    tau = np.arange(int((240 - 20) / SPEED * SR)) / SR
    follower = np.interp((20 + tau * SPEED) * SR, np.arange(len(show)), show).astype(np.float32)
    split = (100 - 20) / SPEED
    lengths = [split, len(follower) / SR - split]
    placements = [
        {"index": 0, "start": 20.0, "speed": SPEED, "score": 0.4, "next_best": 0.05},
        # the second file holds audio Source 1 never had, so its placement is doubtful
        {"index": 1, "start": 100.0 - MISSING, "speed": SPEED, "score": 0.08, "next_best": 0.05},
    ]
    gaps = master_gaps.measure_dense(master, [120.0, len(b) / SR], follower, lengths, placements)
    assert len(gaps) == 1 and gaps[0] is not None
    assert abs(gaps[0] - MISSING) < 0.05


def test_dense_gap_none_missing():
    show = melody(200, seed=4)
    master = show.astype(np.float32)
    follower = np.interp(np.arange(int(180 / SPEED * SR)) / SR * SPEED * SR + 10 * SR,
                         np.arange(len(show)), show).astype(np.float32)
    placements = [{"index": 0, "start": 10.0, "speed": SPEED, "score": 0.4, "next_best": 0.05}]
    gaps = master_gaps.measure_dense(master, [100.0, 100.0], follower, [len(follower) / SR], placements)
    assert gaps == [0.0]


def _rows(offset, q=3.0):
    t = np.arange(0, 200, 1.0)
    return np.stack([t, t * 1.02 + offset(t), np.full(len(t), q)], axis=1)


def test_wobble_is_not_an_edit():
    # a 0.15 s swell in tape speed over about ten seconds: smooth, so no cut
    rows = _rows(lambda t: 0.15 / (1 + np.exp(-(t - 100) / 2.0)))
    assert len(dense_align.split_segments(rows)) == 1


def test_real_edit_still_cuts():
    rows = _rows(lambda t: np.where(t > 100, 0.6, 0.0))
    assert len(dense_align.split_segments(rows)) == 2


def test_loose_matches_do_not_cut():
    # a step seen only through loose matches (a feedback jam) is not trusted
    rows = _rows(lambda t: np.where(t > 100, 0.4, 0.0))
    rows[(rows[:, 0] > 85) & (rows[:, 0] < 115), 2] = 1.5
    assert len(dense_align.split_segments(rows)) == 1


def _tour(gap_s, joins=12, wobble=0.0):
    """Source 1 in joins + 1 files with gap_s missing at the middle join, a follower in one-minute files."""
    n = joins + 1
    show = melody(60 * n + int(gap_s) + 20, seed=21)
    cut = 60 * (n // 2)
    master = np.concatenate([show[:cut * SR], show[int((cut + gap_s) * SR):int((60 * n + gap_s) * SR)]]).astype(np.float32)
    t = np.arange(int((60 * n + gap_s) / SPEED * SR)) / SR
    pos = t * SPEED + wobble * np.sin(2 * np.pi * t / 20)
    follower = np.interp(pos * SR, np.arange(len(show)), show).astype(np.float32)
    total = len(follower) / SR
    edges = np.append(np.arange(0, total - 20, 70.0), total)
    lengths = np.diff(edges)
    placements = []
    for i, (a, b) in enumerate(zip(edges, edges[1:])):
        u0, u1 = a * SPEED, b * SPEED
        inside = u1 > cut and u0 < cut + gap_s
        start = u0 if u0 < cut else u0 - gap_s
        placements.append({"index": i, "start": 5.0 if inside else start, "speed": SPEED,
                           "score": 0.05 if inside else 0.4, "next_best": 0.05})
    return master, [60.0] * n, follower, lengths, placements, n // 2 - 1


def test_clean_joins_stop_early():
    master, m_len, follower, f_len, places, _ = _tour(0.0)
    starts = np.concatenate([[0.0], np.cumsum(f_len)])
    preds = master_gaps.predictions(places, starts)
    for join in np.cumsum(m_len)[:-1]:
        gap, used = master_gaps.measure_join(master, follower, starts, preds, join, SPEED)
        assert gap == 0.0 and used <= 4 * constants.GAP_SCAN_FIRST_WINDOWS


def test_long_gap_with_a_wobbling_follower(tmp_path):
    missing = 200.0             # wider than the wide search: only the neighbours can place the files there
    master, m_len, follower, f_len, places, at = _tour(missing, wobble=0.004)
    cache = tmp_path / "gaps.json"
    gaps = master_gaps.measure_dense(master, m_len, follower, f_len, places, cache_file=cache)
    assert abs(gaps[at] - missing) < 0.015
    assert all(g == 0.0 for k, g in enumerate(gaps) if k != at)
    assert master_gaps.measure_dense(None, None, None, None, None, cache_file=cache) == gaps


def test_gap_inside_one_long_follower_file():
    missing = 200.0
    master, m_len, follower, f_len, _, at = _tour(missing, joins=3)
    places = [{"index": 0, "start": 0.0, "speed": SPEED, "score": 0.4, "next_best": 0.05}]
    gaps = master_gaps.measure_dense(master, m_len, follower, [sum(f_len)], places, workers=1)
    assert abs(gaps[at] - missing) < 0.05
