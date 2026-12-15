"""Dense alignment against a known answer: a follower with tape wobble, an edit (3 s of the show
missing, with a short blank where the camera paused) and a placement that starts half a second off
with no idea of the edit. The tracker must find the edit at the blank and follow the wobble."""
import numpy as np
from scipy import signal

from aud_2_sbd.core import dense_align

SR = 8000
SPEED = 1.012
EDIT_AT = 100.0          # follower time of the edit
MISSING = 3.0            # seconds of the show the follower lacks
BLANK = 1.0


def master_time(tau):
    """Where follower time tau is in the master (the truth)."""
    m = SPEED * tau + 0.006 * np.sin(2 * np.pi * tau / 30.0)
    return np.where(tau >= EDIT_AT + BLANK, m - SPEED * BLANK + MISSING, m)


def melody(seconds, seed=5):
    """Two voices of notes with harmonics over three octaves, plus drum hits: enough pitch movement
    to line up by, like a band."""
    rng = np.random.default_rng(seed)
    n = int(seconds * SR)
    x = np.zeros(n)
    for voice in range(2):
        pos = 0
        while pos < n:
            dur = int(rng.uniform(0.15, 0.6) * SR)
            f0 = 110 * 2 ** (rng.integers(0, 36) / 12)
            t = np.arange(dur) / SR
            note = sum(np.sin(2 * np.pi * f0 * h * t) / h for h in range(1, 5) if f0 * h < 3800)
            x[pos:pos + dur] += (note * np.exp(-t * 3) * rng.uniform(0.3, 0.7))[:n - pos]
            pos += dur
    for hit in np.sort(rng.uniform(0, seconds, int(seconds * 2))):
        a = int(hit * SR)
        k = min(int(0.08 * SR), n - a)
        x[a:a + k] += rng.standard_normal(k) * np.exp(-np.arange(k) / (0.02 * SR)) * 0.5
    return x / np.abs(x).max() * 0.8


def make_pair(music):
    master = melody(260)
    tau = np.arange(int(220 * SR)) / SR
    follower = np.interp(master_time(tau) * SR, np.arange(len(master)), master)
    blank = (tau >= EDIT_AT) & (tau < EDIT_AT + BLANK)
    follower[blank] = 0.0
    # far mic: a room tail and some noise, so the waveforms stop agreeing in phase
    rng = np.random.default_rng(2)
    tail = rng.standard_normal(int(0.4 * SR)) * np.exp(-np.arange(int(0.4 * SR)) / (0.08 * SR))
    tail[0] = 4.0
    wet = signal.fftconvolve(follower, tail / np.abs(tail).sum() * 3, mode="full")[:len(follower)]
    wet += rng.standard_normal(len(wet)) * 0.01
    wet[blank] = rng.standard_normal(blank.sum()) * 1e-5
    return master.astype(np.float32), wet.astype(np.float32)


def test_finds_edit_and_follows_wobble(music):
    master, follower = make_pair(music)
    length = len(follower) / SR
    runs = [{"files": [0], "file_lengths": [length], "knots_t": [0.0, length],
             "knots_v": [0.5, 0.5 + SPEED * length]}]          # off by 0.5 s, no wobble, no edit
    segs, spans, cuts, rows = dense_align.align(master, follower, runs)
    assert len(cuts) == 1
    cut = cuts[0]
    assert cut["kind"] == "source" and cut["how"] == "blank"
    assert abs(cut["at"] - EDIT_AT) < 0.1
    assert abs(cut["skipped"] - (MISSING - SPEED * BLANK)) < 0.05
    out = dense_align.to_runs(segs, spans, [0.0], [length])
    tau = np.arange(10.0, length - 10.0, 0.5)
    tau = tau[np.abs(tau - EDIT_AT) > 3.0]
    est = np.array([next(np.interp(x, r["knots_t"], r["knots_v"]) for r in out
                         if r["knots_t"][0] <= x <= r["knots_t"][-1]) for x in tau])
    err = est - master_time(tau)
    # matching by spectrum lines up on where the sound's energy is; the synthetic room tail puts
    # that a little after the direct sound, a constant the wobble must not disturb
    assert abs(np.median(err)) < 0.015
    assert np.percentile(np.abs(err - np.median(err)), 95) < 0.015     # on the real show this was 7 ms
    assert dense_align.confidence(rows, segs, spans) > 0.6


def test_join_step_is_split_at_the_join():
    t = np.arange(0, 200, 2.5)
    u = t * 1.01 + np.where(t > 100, 0.032, 0.0)
    rows = np.stack([t, u, np.full(len(t), 3.0)], axis=1)
    segs = dense_align.split_segments(rows, joins=[100.0])
    assert len(segs) == 2
    assert dense_align.split_segments(rows, joins=[]) and len(dense_align.split_segments(rows, joins=[])) == 1
