"""Goal sliders map to bounded stage settings, read back as custom when changed elsewhere."""
from aud_2_sbd.core import goal_controls as gc


def test_zero_leaves_everything_off():
    for key, *_ in gc.GOALS:
        for (tier, stage), ch in gc.stage_changes(key, 0).items():
            assert ch["enabled"] is False, (key, stage)


def test_band_goals_stay_bounded():
    for key in gc.BAND_GOALS:
        for v in (-5, -1, 1, 5, 99):
            ch = list(gc.stage_changes(key, v).values())[0]
            band = gc.BAND_GOALS[key]
            assert abs(ch[f"{band}_offset_db"]) <= 3.0
            assert -12 <= ch[f"{band}_above_db"] <= 12


def test_problem_bands_stays_on_while_any_band_goal_is_set():
    ch = gc.stage_changes("mud", 0, goals={"boom": 2})[("live", "problem_bands")]
    assert ch["enabled"] is True and ch["mud_mode"] == "Off"


def test_custom_when_changed_in_full_chain():
    live = {"enhance": {"enabled": True, "exciter_amount_pct": 9.0}}
    assert not gc.is_custom("air", 3, live, {})
    live["enhance"]["exciter_amount_pct"] = 40.0
    assert gc.is_custom("air", 3, live, {})


def test_suggestions_become_slider_values():
    s = [{"stage": "problem_bands", "changes": {"bass_mode": "Tame loud"}},
         {"stage": "problem_bands", "changes": {"harsh_mode": "Tame loud"}},
         {"stage": "enhance", "changes": {"exciter_amount_pct": 20}}]
    assert gc.from_suggestions(s) == {"boom": 3.0, "harsh": 2.0, "air": 3.0}
    assert gc.summary({"boom": 3.0, "hiss": 2.0}) == "Tape hiss 2, Boomy bass +3"


def test_built_in_preset_sets_goals_not_custom():
    from aud_2_sbd.core import presets, project_store
    p = project_store.new_project("x")
    presets.apply_built_in(p, 1, "Cassette")
    assert p["goals"]["hiss"] == 3.0
    src = project_store.source(p, 1)
    assert src["repair"]["noise"]["above_hz"] == 4000.0
    for key, value in p["goals"].items():
        assert not gc.is_custom(key, value, p.get("live"), src.get("repair"))


def test_pasted_titles_lose_numbers_and_times():
    from aud_2_sbd.ui.paste_titles_dialog import clean_titles
    assert clean_titles("01. First Song 4:12\nd1t02 Second Song (3:44)\n3) Third\n\n  Fourth - 3:30") == \
        ["First Song", "Second Song", "Third", "Fourth"]
