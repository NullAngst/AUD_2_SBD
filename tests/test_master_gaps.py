"""Source 1 in two files with audio missing between them (a power cut): a follower that kept
rolling measures the gap. Plus the edit rules that keep tape wobble and noise from becoming edits."""
import numpy as np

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
