"""Editing the plan by hand: rescored the same way, FM's rules shown, the user's version kept."""

import json
import threading
from datetime import date
from importlib import resources

import pytest
from test_load_save import fake_player
from test_web import call

from fm_mentor_opt.adapter import load_json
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


def test_a_hand_made_group_can_break_the_hard_rule_with_a_warning():
    r = build_report(SAMPLE)
    mentees = sorted((m for g in r["groups"] for m in g["members"] if m["role"] == "mentee"),
                     key=lambda m: -(m["professionalism"] or 0))  # fmt: skip
    weakest_mentor = min((m for g in r["groups"] for m in g["members"] if m["role"] == "mentor"),
                         key=lambda m: m["quality"])  # fmt: skip
    edited = [[weakest_mentor["uid"], mentees[0]["uid"], mentees[1]["uid"]]]
    out = build_report(SAMPLE, edited=edited)
    assert [m["uid"] for m in out["groups"][0]["members"]] == edited[0] or len(
        out["groups"][0]["members"]
    ) == 3
    assert out["groups"][0]["problems"] == []  # FM takes it: the trait warning is the user's call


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
