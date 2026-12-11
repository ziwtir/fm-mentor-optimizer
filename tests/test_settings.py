"""Settings kept between runs: the theme."""

import pytest

from fm_mentor_opt.settings import THEME_BACKGROUNDS, THEMES, Settings


def test_theme_defaults_to_graphite_and_ignores_unknown(tmp_path):
    s = Settings(tmp_path / "settings.json")
    assert s.theme == "graphite"
    (tmp_path / "settings.json").write_text('{"theme": "neon"}', encoding="utf-8")
    assert Settings(tmp_path / "settings.json").theme == "graphite"


def test_a_hand_edited_theme_that_is_not_a_name_is_ignored(tmp_path):
    for value in ('["pitch"]', '{"key": "kit"}', "5", "null"):
        (tmp_path / "settings.json").write_text(f'{{"theme": {value}}}', encoding="utf-8")
        assert Settings(tmp_path / "settings.json").theme == "graphite", value


def test_a_theme_is_remembered(tmp_path):
    Settings(tmp_path / "settings.json").set_theme("pitch")
    assert Settings(tmp_path / "settings.json").theme == "pitch"
    with pytest.raises(ValueError):
        Settings(tmp_path / "settings.json").set_theme("neon")


def test_the_three_themes_and_their_window_colours():
    assert THEMES == {"graphite": "Graphite", "kit": "Home kit", "pitch": "Pitch by day"}
    assert THEME_BACKGROUNDS == {"graphite": "#101315", "kit": "#0B2629", "pitch": "#F4F5EF"}


def test_read_rate_is_remembered(tmp_path):
    path = tmp_path / "settings.json"
    assert Settings(path).read_rate is None
    Settings(path).set_read_rate(0.0812)
    assert Settings(path).read_rate == 0.0812
    for junk in ('"x"', "-1", "0", "true", "1e9"):
        path.write_text(f'{{"read_rate": {junk}}}', encoding="utf-8")
        assert Settings(path).read_rate is None, junk
