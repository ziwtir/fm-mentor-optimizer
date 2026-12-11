"""The player panel shows his group (IdeaPanel board)."""

import json

from page_node import needs_node, run_page

pytestmark = needs_node


def m(uid, name, role="mentee", lift=6.0, boost="Big boost"):
    return {"uid": uid, "name": name, "role": role, "age": 17 if role == "mentee" else 31,
            "unit": "MID", "quality": 12.0, "influence": 0.5, "flags": [], "game_time": None,
            "lift": None if role == "mentor" else lift,
            "boost": None if role == "mentor" else boost}  # fmt: skip


G1 = {"name": None, "signal": 16.9, "strength": "Excellent role models",
      "members": [m(1, "Marco Vell", "mentor"), m(2, "Theo Marin"),
                  m(3, "Matt Ilic", lift=7.5)]}  # fmt: skip
G2 = {"name": "Mentoring Group 4", "signal": 15, "strength": "Strong role models",
      "members": [m(4, "Leo Brandt", "mentor"), m(5, "Ivo Pelc", "mentor"),
                  m(6, "Noah Gray")]}  # fmt: skip
SQUAD = [x for g in (G1, G2) for x in g["members"]] + [m(8, "Dario Kesh", "flagged")]
R = {"groups": [G1, G2], "squad": SQUAD, "details": {}, "trait_warnings": [], "unplaced": []}


def place(uid, youth=False):
    player = next(p for p in SQUAD if p["uid"] == uid) | ({"youth": True} if youth else {})
    return run_page(f"return panelPlace({json.dumps(R)}, {json.dumps(player)});")


def test_plan_order_walks_the_cards():
    assert run_page(f"return planOrder({json.dumps([G1, G2])});") == [1, 2, 3, 4, 5, 6]


def test_mentor_lists_his_mentees():
    out = place(1)
    assert out["kicker"] == "Mentor in New group with Marco Vell"
    assert (out["index"], out["total"]) == (1, 6)
    assert out["linkTitle"] == "Passes his habits on to"
    assert [(x["name"], x["word"], x["lift"]) for x in out["links"]] == [
        ("Theo Marin", "Big boost", 6.0),
        ("Matt Ilic", "Big boost", 7.5),
    ]
    assert out["links"][0]["sub"] == "17, midfielder"


def test_mentee_lists_his_mentors():
    out = place(6)
    assert out["kicker"] == "Mentee in Mentoring Group 4"
    assert out["linkTitle"] == "Learns from" and (out["index"], out["total"]) == (6, 6)
    assert [x["name"] for x in out["links"]] == ["Leo Brandt", "Ivo Pelc"]


def test_player_outside_the_plan_has_no_counter():
    out = place(8)
    assert out["kicker"] == "Keep out of mentoring" and out["index"] is None and out["links"] == []
    assert place(2, youth=True)["kicker"] == "Youth team"


def test_the_panel_shows_his_place_and_the_way_through_the_plan():
    out = run_page(
        f"report = {json.dumps(R)}; lookup = new Map(report.squad.map((p) => [p.uid, p]));"
        " openPlayer(1, false);"
        " return { count: $('panel-count').textContent, nav: $('panel-nav').hidden,"
        " body: $('panel-body').innerHTML, kicker: $('panel-kicker').textContent };"
    )
    assert out["count"] == "1 of 6 in the plan" and out["nav"] is False
    assert out["kicker"] == "Mentor in New group with Marco Vell"
    assert "Passes his habits on to" in out["body"]
    assert out["body"].count('class="plink"') == 2 and "+6.0 personality" in out["body"]


def test_previous_and_next_say_who_is_shown_now():
    # Focus stays on the arrow, so a screen reader needs the new name read out.
    out = run_page(
        f"report = {json.dumps(R)}; lookup = new Map(report.squad.map((p) => [p.uid, p]));"
        " openPlayer(1, false); stepPlayer(1); return $('panel-live').textContent;"
    )
    assert out == "Theo Marin, 2 of 6 in the plan"
