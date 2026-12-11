import json
from datetime import date
from types import SimpleNamespace

from conftest import FIXTURE

from fm_mentor_opt.adapter import (
    anonymize,
    estimate_game_date,
    load_json,
    save_json,
    to_twenty_scale,
    unit_from_positions,
)
from fm_mentor_opt.cli import main


def test_json_round_trip(squad, tmp_path):
    out = tmp_path / "squad.json"
    save_json(squad, out)
    assert load_json(out) == squad


def test_anonymize_hides_names_but_keeps_groups(squad):
    anon = anonymize(squad)
    real_names = {p.name for p in squad.players}
    assert not real_names & {p.name for p in anon.players}
    assert len(anon.mentoring_groups) == len(squad.mentoring_groups)
    anon_uids = {p.uid for p in anon.players}
    for g in anon.mentoring_groups:
        assert set(g.member_uids) <= anon_uids


def test_unit_from_positions():
    pos = dict.fromkeys(
        [
            "gk",
            "sw",
            "dl",
            "dc",
            "dr",
            "dm",
            "ml",
            "mc",
            "mr",
            "aml",
            "amc",
            "amr",
            "stc",
            "wbl",
            "wbr",
        ],
        1,
    )
    assert unit_from_positions(SimpleNamespace(**(pos | {"dc": 20}))) == "DEF"
    assert unit_from_positions(SimpleNamespace(**(pos | {"stc": 20}))) == "ATT"
    assert unit_from_positions(SimpleNamespace(**(pos | {"gk": 20}))) == "GK"
    assert unit_from_positions(None) == "MID"


def test_personality_scale_conversion():
    assert to_twenty_scale({"a": 15, "b": 3}) == {"a": 15, "b": 3}
    assert to_twenty_scale({"a": 100, "b": 50, "c": 1}) == {"a": 20, "b": 10, "c": 1}


def test_estimate_game_date():
    rows = [(date(2010, 1, 1), 17), (date(2000, 6, 1), 27), (date(1995, 3, 1), 32)]
    est = estimate_game_date(rows)
    assert date(2027, 1, 1) <= est <= date(2028, 1, 1)
    assert estimate_game_date([]) is None


def test_cli_text_output(capsys):
    assert main(["analyze", str(FIXTURE)]) == 0
    out = capsys.readouterr().out
    assert "Recommended mentoring groups" in out
    assert "Dario Kesh" in out


def test_cli_json_output(capsys):
    assert main(["analyze", str(FIXTURE), "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["groups"] and data["score"]["recommended"] > 0


def test_cli_missing_file(capsys):
    assert main(["analyze", "does_not_exist.json"]) == 1
    assert "Error" in capsys.readouterr().err


def test_cli_explains_a_lower_score_from_the_trait_rule(tmp_path, capsys):
    from test_report_extras import _rule_breaking_setup

    f = tmp_path / "squad.json"
    f.write_text(_rule_breaking_setup().model_dump_json(), encoding="utf-8")
    main(["analyze", str(f)])
    out = capsys.readouterr().out
    assert "left out to protect their Professionalism or Determination" in out
