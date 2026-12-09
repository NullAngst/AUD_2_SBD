import pytest

from aud_2_sbd.core import project_store, sync_pins
from aud_2_sbd.jobs import lineup_job

SR = 44100


def project():
    p = project_store.new_project("x")
    p["sample_rate"] = SR
    p["matrix"] = True
    p.setdefault("matrix_settings", {})
    p["sources"][0]["files"] = [{"frames": 600 * SR}]
    s2 = project_store.new_source(2, "AUD")
    s2["files"] = [{"frames": 300 * SR}, {"frames": 300 * SR}]
    p["sources"].append(s2)
    return p


def test_pins_become_runs_and_trim_applies():
    p = project()
    src = p["sources"][1]
    st = lineup_job.state(src)
    for t1, t2 in ((15.0, 3.0), (515.0, 3.0 + 500 / 1.0175)):
        sync_pins.add_pin(st, 1, t1)
        sync_pins.add_pin(st, 2, t2)
    res = lineup_job.solve(p, 2)
    assert res["pairs"] == 2 and not src["confirmed"]
    assert lineup_job.to_timeline(p, 2, 3.0) == pytest.approx(15.0)
    lineup_job.set_trim(p, 2, start=2.0)
    assert src["runs"][0]["knots_t"][0] == 2.0


def test_song_ends_feed_split_markers():
    p = project()
    src = p["sources"][1]
    st = lineup_job.state(src)
    sync_pins.add_pin(st, 1, 10.0)
    sync_pins.add_pin(st, 2, 0.0)
    lineup_job.solve(p, 2)
    lineup_job.add_song_end(p, 1, 240.0)
    lineup_job.add_song_end(p, 2, 228.0)       # 238 on the timeline: cut 2 s early
    lineup_job.add_song_end(p, 2, 400.0)       # only source 2 marked this one
    assert [round(m["t"], 1) for m in p["markers"]] == [240.0, 410.0]
    ends = lineup_job.song_ends(p)
    assert ends[0]["early"] == [2]
