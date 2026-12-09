import pytest

from aud_2_sbd.core import split_markers, track_ends


def lane2(t):
    return 12.0 + t * 1.0175      # source 2 lined up: 12 s late, 1.75% fast


def test_guidelines_skip_sources_not_lined_up():
    g = track_ends.guidelines({1: [100.0], 2: [80.0], 3: [50.0]}, {2: lane2, 3: None})
    assert [(round(x["t"], 3), x["source"]) for x in g] == [(93.4, 2), (100.0, 1)]


def test_master_mark_wins_and_early_cut_is_flagged():
    # song 1: both mark it, source 2 cut 3 s early. song 2: only source 2 marked it.
    ends = track_ends.song_ends({1: [300.0, 900.0], 2: [(297.0 - 12) / 1.0175, (650.0 - 12) / 1.0175]},
                                {2: lane2})
    assert [round(e["t"], 3) for e in ends] == [300.0, 650.0, 900.0]
    assert ends[0]["early"] == [2] and ends[0]["spread_s"] == pytest.approx(3.0)
    assert ends[1]["sources"] == [2]


def test_without_master_the_latest_mark_is_the_song_end():
    ends = track_ends.song_ends({2: [100.0], 3: [104.0]}, {2: lambda t: t, 3: lambda t: t - 1.0})
    assert ends[0]["t"] == pytest.approx(103.0)


def test_markers_follow_song_ends_and_keep_titles_and_hand_markers():
    markers = []
    split_markers.add(markers, 0.5, "Intro")                       # placed by hand
    track_ends.sync_markers(markers, [{"t": 300.0}, {"t": 600.0}])
    markers[1]["title"] = "Second song"                            # typed on the marker at 300
    track_ends.sync_markers(markers, [{"t": 301.5}, {"t": 600.0}, {"t": 2.0}])
    ts = [(round(m["t"], 1), m["title"]) for m in markers]
    assert ts == [(0.5, "Intro"), (301.5, "Second song"), (600.0, "")]
    segs = split_markers.segments(markers, 900.0)
    assert [(a, b) for a, b, _, _ in segs] == [(0.5, 301.5), (301.5, 600.0), (600.0, 900.0)]
