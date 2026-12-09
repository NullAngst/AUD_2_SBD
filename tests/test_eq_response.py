"""The EQ drawing must match the sound: measured curves come from LSP itself, and the formula
fallback stays close where it is used."""
import os

import numpy as np
import pytest

from aud_2_sbd.core import eq_response, lsp_plugin_loader

need_lsp = pytest.mark.skipif(not lsp_plugin_loader.available() and not os.environ.get("CI_REQUIRE_LSP"),
                              reason="LSP Plugins not installed")
FREQS = np.geomspace(20, 20000, 300)


def test_formula_bell_peaks_where_set():
    db = eq_response.band_db("Bell", 1000, 6.0, 2.0, FREQS, 48000)
    assert FREQS[np.argmax(db)] == pytest.approx(1000, rel=0.03) and db.max() == pytest.approx(6.0, abs=0.1)
    narrow = eq_response.band_db("Bell", 1000, 6.0, 8.0, FREQS, 48000)
    assert np.sum(narrow > 3) < np.sum(db > 3)        # higher Q, narrower bell


@need_lsp
def test_measured_curves_follow_every_setting():
    m = eq_response.Measurer()
    wide = m.band_db("Bell", 1000, 6.0, 1.0, FREQS, 48000)
    narrow = m.band_db("Bell", 1000, 6.0, 8.0, FREQS, 48000)
    assert not m.failed
    assert wide.max() == pytest.approx(6.0, abs=0.2) and narrow.max() == pytest.approx(6.0, abs=0.3)
    assert np.sum(narrow > 3) < np.sum(wide > 3) / 3
    cut = m.band_db("Hi-pass", 100, 0.0, 0.7, FREQS, 48000)
    assert cut[0] < -20 and abs(cut[-1]) < 0.5
    shelf = m.band_db("Lo-shelf", 200, -6.0, 0.7, FREQS, 48000)
    assert shelf[0] == pytest.approx(-6.0, abs=0.5) and abs(shelf[-1]) < 0.3
    # measured again (from the cache) gives the same curve
    assert np.array_equal(m.band_db("Bell", 1000, 6.0, 1.0, FREQS, 48000), wide)
