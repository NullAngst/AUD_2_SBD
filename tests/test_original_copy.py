import numpy as np
import soundfile as sf

from aud_2_sbd.core import original_copy


def test_copy_keeps_name_and_hash(tmp_path, sr):
    src = tmp_path / "in" / "My Tape Side A.flac"
    src.parent.mkdir()
    sf.write(src, np.zeros((sr, 2), dtype=np.float32), sr)
    rec = original_copy.copy_original(src, tmp_path / "proj")
    assert rec["original"] == "My Tape Side A.flac"
    assert original_copy.verify(rec, tmp_path / "proj")
    (tmp_path / "proj" / rec["original"]).write_bytes(b"changed")
    assert not original_copy.verify(rec, tmp_path / "proj")
