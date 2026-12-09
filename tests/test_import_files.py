from aud_2_sbd.core import import_files


def test_natural_sort():
    names = ["d1t10.flac", "d1t2.flac", "d1t1.flac"]
    assert [p for p in import_files.natural_sort(names)] == ["d1t1.flac", "d1t2.flac", "d1t10.flac"]


def test_disc_track_from_name():
    assert import_files.disc_track_from_name("show_d2t05.flac") == (2, 5)
    assert import_files.disc_track_from_name("random.flac") == (None, None)
