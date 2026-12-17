import numpy as np
import soundfile as sf
from mutagen.flac import FLAC

from aud_2_sbd.core import export_dither, info_txt, split_markers, tag_writer


def test_info_txt_follows_template():
    text = info_txt.render({"artist": "Band", "album": "Live", "notes": "Good tape."},
                           [{"venue": "Hall", "city": "Town", "region": "ST", "date": "June 1, 2000",
                             "tracks": [{"title": "Song One", "seconds": 233, "sha256": "ab" * 32,
                                         "lufs_in": -24.0, "lufs_out": -18.5, "lra": 6.2, "tp_in": -6.0,
                                         "tp_out": -1.0, "sources": "SBD 100%, AUD 80%"},
                                        {"title": "Song Two", "seconds": 75}]}],
                           "Digital, FLAC 16-bit / 44.1 kHz", "AUD tape -> AUD_2_SBD -> FLAC 16-bit / 44.1 kHz",
                           ["Output: FLAC, 16-bit, 44.1 kHz, TPDF dither"])
    lines = text.splitlines()
    assert lines[0] == "=" * 70
    assert lines[4] == "Artist...............: Band"
    assert "Lineage..............: AUD tape -> AUD_2_SBD -> FLAC 16-bit / 44.1 kHz" in text
    assert "Runtime..............: 00:05:08" in text
    assert "Disc 1: Hall, Town, ST, June 1, 2000" in text
    assert "01. Song One - 3:53" in text and "02. Song Two - 1:15" in text
    assert "  SHA256: " + "ab" * 32 in text
    assert "  Loudness: -24.0 LUFS -> -18.5 LUFS (gain +5.5 dB), LRA 6.2 LU" in text
    assert "  True peak: -6.00 dBTP -> -1.00 dBTP" in text
    assert "  Sources: SBD 100%, AUD 80%" in text
    assert text.index("Notes") > text.index("Tracklisting") and "Good tape." in text


def test_split_segments():
    markers = []
    split_markers.add(markers, 30.0, "B")
    split_markers.add(markers, 0.0, "A")
    segs = split_markers.segments(markers, 100.0)
    assert [(a, b, n, t) for a, b, n, t in segs] == [(0.0, 30.0, 1, "A"), (30.0, 100.0, 2, "B")]


def test_dither_16_bit_stays_in_range():
    rng = np.random.default_rng(0)
    y = export_dither.apply(np.ones((100, 2), dtype=np.float32), 16, rng)
    assert y.max() < 1.0


def test_tags_written(tmp_path):
    p = tmp_path / "x.flac"
    sf.write(p, np.zeros((100, 2), dtype=np.float32), 44100)
    tag_writer.write(p, {"artist": "Band", "title": "Song", "tracknumber": 3, "source": "AUD"})
    f = FLAC(p)
    assert f["ARTIST"] == ["Band"] and f["SOURCE"] == ["AUD"] and "AUD_2_SBD" in f["COMMENT"][0]
