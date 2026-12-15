"""A DVD title split into VOB parts at arbitrary bytes imports as one stream, with nothing lost at the joins."""
import shutil
import subprocess

import pytest

from aud_2_sbd.core import import_files, input_decode

need_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")


def _make_title(tmp_path, seconds=12.0, parts=3):
    whole = tmp_path / "title.vob"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}",
                    "-f", "lavfi", "-i", f"color=size=320x240:duration={seconds}:rate=25",
                    "-c:a", "ac3", "-b:a", "192k", "-ac", "2", "-c:v", "mpeg2video", "-f", "vob", str(whole)],
                   check=True)
    data = whole.read_bytes()
    folder = tmp_path / "VIDEO_TS"
    folder.mkdir()
    (folder / "VTS_01_0.VOB").write_bytes(b"\0" * 2048)    # the menu, never part of the title
    cut = [0] + [len(data) * k // parts + 777 for k in range(1, parts)] + [len(data)]   # mid-packet splits
    for k in range(parts):
        (folder / f"VTS_01_{k + 1}.VOB").write_bytes(data[cut[k]:cut[k + 1]])
    return folder


def test_vob_parts_fold_into_one_set(tmp_path):
    files = [tmp_path / n for n in ("VTS_01_0.VOB", "VTS_01_2.VOB", "VTS_01_1.VOB", "notes.flac")]
    out = import_files.group_vob_sets(files)
    sets = [p for p in out if isinstance(p, import_files.VobSet)]
    assert len(sets) == 1 and [p.name for p in sets[0].parts] == ["VTS_01_1.VOB", "VTS_01_2.VOB"]
    assert any(str(p).endswith("VTS_01_0.VOB") for p in out)


@need_ffmpeg
def test_vob_set_decodes_without_losing_the_joins(tmp_path):
    folder = _make_title(tmp_path)
    parts = sorted(folder.glob("VTS_01_[1-9].VOB"))
    vs = import_files.group_vob_sets(parts)[0]
    whole = input_decode.decode_to_array(vs, 48000, 2, from_video=True)
    separate = sum(len(input_decode.decode_to_array(p, 48000, 2, from_video=True)) for p in parts)
    assert abs(len(whole) / 48000 - 12.0) < 0.05
    assert len(whole) > separate        # one file at a time loses audio at each join
