"""Crowd between songs neither matches nor counts against the lineup; an edit inside music is still found."""
import numpy as np
from scipy import signal

from aud_2_sbd.core import dense_align, stretch_class
from tests.test_dense_align import SR, melody


def _crowd(seconds, seed):
    x = np.random.default_rng(seed).normal(0, 1, int(seconds * SR))
    x = signal.sosfilt(signal.butter(2, (400, 2500), "bandpass", fs=SR, output="sos"), x)
    return x / np.abs(x).max()


def _show(seed_crowd, cut=None):
    """Three songs with 20 s of crowd after each. cut: seconds taken out of the second song."""
    parts = []
    for k in range(3):
        song = melody(80, seed=30 + k)
        if cut and k == 1:
            song = np.concatenate([song[:40 * SR], song[int((40 + cut) * SR):]])
        parts += [song, _crowd(20, seed_crowd + k) * np.abs(song).max() * 0.6]
    return np.concatenate(parts).astype(np.float32)


def test_labels():
    s = stretch_class.classify(_show(100))
    assert all(s.is_music(u) for u in (10, 40, 70, 110, 150, 230))
    assert not any(s.is_music(u) for u in (86, 90, 186, 286))
    assert 0.7 < s.crowd_minutes() < 1.2


def test_confidence_counts_music_only_and_edits_survive():
    ref, mov = _show(100), _show(200, cut=2.0)
    n = len(mov) / SR
    runs = [{"files": [0], "file_lengths": [n], "knots_t": [0.0, n], "knots_v": [0.3, n + 0.3]}]
    stretch = stretch_class.classify(ref)
    segs, spans, cuts, rows = dense_align.align(ref, mov, runs, stretch=stretch)
    assert len(cuts) == 1 and abs(cuts[0]["skipped"] - 2.0) < 0.05
    assert dense_align.confidence(rows, segs, spans, stretch=stretch) > 0.93
    assert dense_align.confidence(rows, segs, spans) < 0.9
