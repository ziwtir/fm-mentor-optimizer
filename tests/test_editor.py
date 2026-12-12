"""Editing the plan by hand: rescored the same way, FM's rules shown, the user's version kept."""

import json
import threading
from datetime import date
from importlib import resources

import pytest
from conftest import make_player
from test_load_save import fake_player
from test_web import call

from fm_mentor_opt.adapter import load_json
from fm_mentor_opt.models import Personality, Squad
from fm_mentor_opt.report import build_report
from fm_mentor_opt.web import create_server

SAMPLE = load_json(resources.files("fm_mentor_opt").joinpath("data/demo_squad.json"))
FM_SIZE = "FM needs exactly 3 players in a group."


def uids(r):
    return [[m["uid"] for m in g["members"]] for g in r["groups"]]


def test_score_matches_the_report():
    r = build_report(SAMPLE)
    again = build_report(SAMPLE, edited=uids(r))
    assert again["edited"] is True and r["edited"] is False
    assert sorted((g["value"], g["signal"]) for g in again["groups"]) == sorted(
        (g["value"], g["signal"]) for g in r["groups"]
    )
    assert all(g["problems"] == [] for g in again["groups"])


def test_score_flags_groups_fm_wont_take():
    r = build_report(SAMPLE)
    groups = uids(r)
    mentors = [m["uid"] for g in r["groups"] for m in g["members"] if m["role"] == "mentor"]
    mentees = [m["uid"] for g in r["groups"] for m in g["members"] if m["role"] == "mentee"]
    edited = [groups[0][:2], groups[1] + [groups[0][2]], mentees[:3]]
    out = build_report(SAMPLE, edited=edited)
    problems = [g["problems"] for g in out["groups"]]
    assert FM_SIZE in problems[0] and FM_SIZE in problems[1]
    assert any("No one here can mentor" in p for p in problems[2])
    assert mentors  # the sample squad has mentors to start from


def hard_rule_squad():
    """A mentor and two youngsters, one far above the mentor on Professionalism."""
    keen = Personality(**{f: 9 for f in Personality.model_fields} | {"professionalism": 20})
    return Squad(
        club_name="Test FC",
        players=[
            make_player(1, 30, 15),
            make_player(10, 17, 9, personality=keen),
            make_player(11, 18, 9),
        ],
    )


def test_a_hand_made_group_can_break_the_hard_rule_with_a_warning():
    # The solver never makes this group; the user may, and must see the warning (sortitoutsi bug 2).
    out = build_report(hard_rule_squad(), edited=[[1, 10, 11]])
    (g,) = out["groups"]
    assert g["problems"] == []  # FM takes it: the trait warning is the user's call
    kid = next(m for m in g["members"] if m["uid"] == 10)
    assert kid["risks"] == ["professionalism"]
    assert any(w["uid"] == 10 and "Professionalism" in w["text"] for w in out["trait_warnings"])


def test_groups_fm_wont_take_dont_count_as_mentored():
    r = build_report(SAMPLE)
    groups = uids(r)
    by = {m["uid"]: m for g in r["groups"] for m in g["members"]}
    first = next(g for g in groups if sum(by[u]["role"] == "mentee" for u in g) == 2)
    kid, mate = [u for u in first if by[u]["role"] == "mentee"]
    edited = [[u for u in g if u != kid] for g in groups] + [[kid]]
    out = build_report(SAMPLE, edited=edited)
    assert r["coverage"]["recommended"]["mentored"] == 9
    assert out["coverage"]["recommended"]["mentored"] == 7  # he and the mate he left behind
    reasons = {x["uid"]: x["reason"] for x in out["unplaced"]}
    assert reasons[kid] == reasons[mate] == "His group isn't one FM will take yet."


def test_an_edited_plan_says_when_the_suggested_one_places_more():
    r = build_report(SAMPLE)
    groups = uids(r)
    by = {m["uid"]: m for g in r["groups"] for m in g["members"]}
    kid = next(u for g in groups for u in g if by[u]["role"] == "mentee")
    edited = [[u for u in g if u != kid] for g in groups]  # he's out, his group is short
    out = build_report(SAMPLE, edited=edited, compare_suggested=True)
    assert out["suggested_note"] == (
        "The suggested plan would put 2 more youngsters in groups FM will take."
    )
    same = build_report(SAMPLE, edited=groups, compare_suggested=True)
    assert same["suggested_note"] is None
    assert build_report(SAMPLE, edited=edited)["suggested_note"] is None  # scoring a move: no solve
    assert build_report(SAMPLE)["suggested_note"] is None


@pytest.fixture
def app(tmp_path, fake_fmsave):
    born = date(2000, 1, 1)
    fake_fmsave(
        [
            fake_player(1, "Vet", 31, born, "mc", personality=14),
            fake_player(2, "Kid", 17, date(2010, 3, 1), "stc", personality=9),
            fake_player(4, "Kid 2", 18, date(2009, 3, 1), "mc", personality=9),
        ]
    )
    save = tmp_path / "saves" / "career.fm"
    save.parent.mkdir()
    save.write_bytes(b"fm")
    server, state = create_server(0, history_dir=tmp_path / "data" / "history")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}", save, state
    server.shutdown()
    server.server_close()


def test_score_refuses_unknown_players(app):
    base, save, _ = app
    call(base + "/api/open", {"path": str(save)})
    for bad in ([[1, 999]], [[1, 2], [2, 4]], "x", [["1"]]):
        status, body = call(base + "/api/score", {"groups": bad})
        assert status == 400, bad
    status, body = call(base + "/api/score", {"groups": [[1, 2], [4]]})
    assert status == 200 and [FM_SIZE in g["problems"] for g in json.loads(body)["groups"]] == [
        True,
        True,
    ]


def test_edited_plan_survives_reopening(app):
    base, save, _ = app
    call(base + "/api/open", {"path": str(save)})
    status, body = call(base + "/api/plan", {"groups": [[1, 2], [4]]})
    assert status == 200 and json.loads(body)["edited"] is True
    again = json.loads(call(base + "/api/open", {"path": str(save)})[1])
    assert again["edited"] is True and uids(again) == [[1, 2], [4]]


def test_back_to_suggested(app):
    base, save, _ = app
    call(base + "/api/open", {"path": str(save)})
    call(base + "/api/plan", {"groups": [[1, 2], [4]]})
    status, body = call(base + "/api/plan", {"groups": None})
    r = json.loads(body)
    assert status == 200 and r["edited"] is False and all(len(g) == 3 for g in uids(r))
    again = json.loads(call(base + "/api/open", {"path": str(save)})[1])
    assert again["edited"] is False
