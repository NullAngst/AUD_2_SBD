import numpy as np
import pytest

from aud_2_sbd.core import export_adjusted, sync_pins


def mapped(result, t):
    for r in result["runs"]:
        if r["knots_t"][0] <= t <= r["knots_t"][-1]:
            return float(np.interp(t, r["knots_t"], r["knots_v"]))
    return None


def test_pins_pair_up_in_either_order():
    s = sync_pins.new_state()
    assert sync_pins.add_pin(s, 1, 10.0) == 0
    assert sync_pins.open_pair(s) == (0, 2)
    assert sync_pins.add_pin(s, 2, 12.0) == 0
    assert sync_pins.add_pin(s, 2, 100.0) == 1      # track 2 first this time
    assert sync_pins.add_pin(s, 1, 98.2) == 1
    assert sync_pins.open_pair(s) is None


def test_one_pair_is_an_offset_with_the_auto_speed():
    s = sync_pins.new_state()
    sync_pins.add_pin(s, 1, 30.0)
    sync_pins.add_pin(s, 2, 20.0)
    res = sync_pins.solve(s, 600.0, default_speed=1.01)
    assert mapped(res, 20.0) == pytest.approx(30.0)
    assert mapped(res, 120.0) == pytest.approx(30.0 + 100 * 1.01)


def test_a_start_pin_and_a_late_pin_give_the_overall_speed():
    s = sync_pins.new_state()
    sync_pins.add_pin(s, 1, 5.0)
    sync_pins.add_pin(s, 2, 2.0)
    sync_pins.add_pin(s, 1, 5.0 + 7000 * 1.0175)
    sync_pins.add_pin(s, 2, 7002.0)
    res = sync_pins.solve(s, 7010.0)
    assert res["segments"][0]["speed"] == pytest.approx(1.0175)
    assert mapped(res, 3502.0) == pytest.approx(5.0 + 3500 * 1.0175)
    assert not res["problems"]


def test_each_new_pair_bends_the_map_through_it():
    s = sync_pins.new_state()
    for t2, t1 in ((0.0, 10.0), (1000.0, 1010.6), (2000.0, 2011.0)):
        sync_pins.add_pin(s, 2, t2)
        sync_pins.add_pin(s, 1, t1)
    res = sync_pins.solve(s, 2500.0)
    for t2, t1 in ((0.0, 10.0), (1000.0, 1010.6), (2000.0, 2011.0)):
        assert mapped(res, t2) == pytest.approx(t1)
    assert [round(seg["speed"], 4) for seg in res["segments"]] == [1.0006, 1.0004]


def test_crossed_pins_are_reported_not_used():
    s = sync_pins.new_state()
    for t2, t1 in ((0.0, 10.0), (100.0, 5.0), (200.0, 210.0)):
        sync_pins.add_pin(s, 2, t2)
        sync_pins.add_pin(s, 1, t1)
    res = sync_pins.solve(s, 300.0)
    assert any("cross" in p for p in res["problems"])
    assert res["pairs"] == 1


def test_a_tape_flip_breaks_the_map_at_the_file_boundary():
    # track 2 is two files; 40 s of the show is missing between them
    s = sync_pins.new_state()
    for t2, t1 in ((100.0, 100.0), (1700.0, 1700.0), (1900.0, 1940.0), (3000.0, 3040.0)):
        sync_pins.add_pin(s, 2, t2)
        sync_pins.add_pin(s, 1, t1)
    res = sync_pins.solve(s, 3600.0, file_lengths=[1800.0, 1800.0])
    assert len(res["runs"]) == 2
    assert res["runs"][0]["knots_t"][-1] == pytest.approx(1800.0)
    assert res["runs"][1]["knots_t"][0] == pytest.approx(1800.0)
    assert mapped(res, 1799.0) == pytest.approx(1799.0)
    assert mapped(res, 1801.0) == pytest.approx(1841.0)
    spans = export_adjusted.file_spans(res["runs"], 1)
    assert spans[0] == (0, 1800) and spans[1] == (1840, 3640)


def test_source_audio_before_the_timeline_is_dropped():
    s = sync_pins.new_state()
    sync_pins.add_pin(s, 1, 2.0)
    sync_pins.add_pin(s, 2, 30.0)        # track 2 started 28 s earlier
    res = sync_pins.solve(s, 100.0)
    r = res["runs"][0]
    assert r["knots_v"][0] == 0.0 and r["knots_t"][0] == pytest.approx(28.0)


def test_remove_pin_and_open_pair_message():
    s = sync_pins.new_state()
    sync_pins.add_pin(s, 1, 10.0)
    sync_pins.add_pin(s, 2, 12.0)
    sync_pins.remove_pin(s, 0, 2)
    assert sync_pins.open_pair(s) == (0, 2)
    assert any("track 2" in p for p in sync_pins.solve(s, 50.0)["problems"])
    sync_pins.remove_pin(s, 0, 1)
    assert s["pairs"] == []
