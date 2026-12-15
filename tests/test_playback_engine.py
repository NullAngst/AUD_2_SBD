"""Playback engine without an audio device: the test drives the callback the way PortAudio would."""
import time

import numpy as np

from aud_2_sbd.jobs import playback_engine

SR = 44100
BLOCK = 2048


class Doubler:
    """A stand-in live chain."""
    stages = []

    def process(self, block, delta_stage=None, bypass=False):
        return block if bypass else block * 2.0

    def reset(self):
        pass

    def update_stage(self, *args, **kwargs):
        pass


def run(engine, seconds):
    out = np.zeros((BLOCK, 2), np.float32)
    got = []
    for _ in range(int(seconds * SR / BLOCK)):
        deadline = time.monotonic() + 0.2
        while engine._queued < BLOCK and engine.playing and time.monotonic() < deadline:
            time.sleep(0.001)
        engine._callback(out, BLOCK, None, None)
        got.append(out.copy())
    return np.concatenate(got)


def make_engine(seconds=5.0):
    t = np.arange(int(seconds * SR)) / SR
    tone = (0.1 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)
    audio = np.stack([tone, tone], axis=1)
    e = playback_engine.PlaybackEngine()
    e.set_sources(audio, audio, SR)
    e.set_chain(Doubler())
    e._start_thread()
    e._playing = True
    return e, audio


def test_plays_through_the_chain_and_tracks_position():
    e, audio = make_engine()
    out = run(e, 1.0)
    assert np.allclose(out[BLOCK:3 * BLOCK], audio[BLOCK:3 * BLOCK] * 2.0, atol=1e-6)
    assert abs(e.pos - len(out)) <= BLOCK
    e.shutdown()


def test_seek_and_bypass_take_effect():
    e, audio = make_engine()
    run(e, 0.5)
    e.seek(3 * SR)
    e.bypass = True
    out = run(e, 0.3)
    nz = out[np.abs(out[:, 0]) > 0]
    assert np.abs(nz).max() <= 0.1 + 1e-6            # bypassed: original level
    assert e.pos >= 3 * SR
    e.shutdown()


def test_stops_at_the_end():
    e, _ = make_engine(1.0)
    run(e, 1.5)
    assert not e.playing
    e.shutdown()


def test_bad_audio_never_reaches_the_speakers():
    e, audio = make_engine()
    audio[:SR] = np.nan
    out = run(e, 0.5)
    assert np.all(np.isfinite(out))
    e.shutdown()


def test_a_broken_chain_pauses_instead_of_killing_the_stream(tmp_path, monkeypatch):
    from aud_2_sbd import constants
    monkeypatch.setattr(constants, "PLAYBACK_LOG", tmp_path / "playback.log")

    class Broken(Doubler):
        def process(self, block, delta_stage=None, bypass=False):
            raise RuntimeError("plugin fell over")

    e, _ = make_engine()
    e.set_chain(Broken())
    run(e, 0.3)
    assert not e.playing
    assert e.last_error and "plugin fell over" in (tmp_path / "playback.log").read_text()
    e.shutdown()


def test_whole_cleanup_delta_is_silent_when_nothing_changes(sr, music):
    """With repairs that change nothing and only Loudness live, "what is removed" is silence."""
    from aud_2_sbd.core import live_chain
    from aud_2_sbd.jobs import playback_engine
    x = music(sr, 4) * 0.2
    eng = playback_engine.PlaybackEngine()
    eng.set_sources(x.copy(), x.copy(), sr)
    eng.set_chain(live_chain.build({"rumble": {"enabled": False}, "loudness": {"enabled": False}}, sr))
    eng.delta_stage = live_chain.ALL
    eng._playing = True
    blocks = []
    while len(blocks) < 20 and eng._render_one():
        blocks.append(eng._queue[-1][2])
    eng._playing = False
    assert blocks
    assert np.abs(np.concatenate(blocks)).max() < 1e-3
