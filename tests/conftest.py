"""Shared fixtures: synthetic signals only, nothing copyrighted in the repo."""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture
def sr():
    return 44100


def music_like(sr, seconds, seed=0):
    """Onset-rich test signal: decaying tone bursts and noise hits at random times, in stereo."""
    rng = np.random.default_rng(seed)
    n = int(seconds * sr)
    x = np.zeros(n)
    t = np.arange(int(0.4 * sr)) / sr
    for start in np.sort(rng.uniform(0, seconds - 0.5, int(seconds * 4))):
        f = rng.choice([110, 147, 196, 220, 294, 330, 440, 587, 880])
        burst = np.sin(2 * np.pi * f * t) * np.exp(-t * rng.uniform(4, 12))
        burst += rng.standard_normal(len(t)) * np.exp(-t * 40) * 0.3
        s = int(start * sr)
        x[s:s + len(t)] += burst * rng.uniform(0.2, 0.6)
    x /= np.max(np.abs(x)) * 1.25
    x += rng.standard_normal(n) * 1e-4      # tape or mic noise floor, so the gaps are not digital silence
    stereo = np.stack([x, np.roll(x, 3) * 0.9], axis=1)
    return stereo.astype(np.float32)


@pytest.fixture
def music():
    return music_like


@pytest.fixture
def home(tmp_path, monkeypatch):
    """Projects and cache in a temporary folder."""
    from aud_2_sbd import constants
    monkeypatch.setattr(constants, "PROJECTS_ROOT", tmp_path / "projects")
    monkeypatch.setattr(constants, "CACHE_ROOT", tmp_path / "cache")
    return tmp_path
