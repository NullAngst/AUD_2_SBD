import numpy as np
import pytest

from aud_2_sbd.core import pin_match

SR = 22050


def pair(music, speed=1.0175, room=0.3):
    master = music(SR, 40, seed=11)
    tau = np.arange(int(36 / speed * SR)) / SR
    follower = np.stack([np.interp((speed * tau + 2.0) * SR, np.arange(len(master)), master[:, c]) for c in range(2)],
                        axis=1)
    rng = np.random.default_rng(4)
    follower += rng.standard_normal(follower.shape) * np.std(follower) * room
    return master, follower.astype(np.float32)


def truth_t2(t1, speed=1.0175):
    return (t1 - 2.0) / speed


def test_known_speed_pulls_a_sloppy_click_onto_the_hit(music):
    master, follower = pair(music)
    t1 = 20.0
    t2, sp, n = pin_match.refine(master, t1, follower, truth_t2(t1) + 0.012, SR, 1.0175)
    assert n >= 3 and t2 == pytest.approx(truth_t2(t1), abs=0.0005)


def test_first_pin_finds_the_speed_too(music):
    master, follower = pair(music)
    t1 = 15.0
    t2, sp, n = pin_match.refine(master, t1, follower, truth_t2(t1) - 0.008, SR, None)
    assert sp == pytest.approx(1.0175, abs=0.0013)
    assert t2 == pytest.approx(truth_t2(t1), abs=0.001)


def test_unrelated_audio_leaves_the_click_alone(music):
    master, _ = pair(music)
    other = music(SR, 40, seed=99)
    t2, _, n = pin_match.refine(master, 20.0, other, 17.0, SR, 1.0)
    assert t2 == 17.0 and n < 3
