from aud_2_sbd.core import project_store


def test_safe_name_strips_path_parts():
    assert project_store.safe_name("../a/b\\c") == "abc"
    assert project_store.safe_name("...hidden") == "hidden"
    assert project_store.safe_name("") == "Untitled"


def test_save_load_roundtrip(tmp_path):
    p = project_store.new_project("Show")
    p["tags"]["artist"] = "Somebody"
    project_store.save(tmp_path, p)
    q = project_store.load(tmp_path)
    assert q["tags"]["artist"] == "Somebody"
    assert q["sources"][0]["id"] == 1


def test_single_source_keeps_originals_at_top(tmp_path):
    p = project_store.new_project("x")
    assert project_store.source_folder(tmp_path, p, 1) == tmp_path
    p["matrix"] = True
    assert project_store.source_folder(tmp_path, p, 2) == tmp_path / "Source 2"
