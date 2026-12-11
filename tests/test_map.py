"""The squad map shows who mentors whom (IdeaMap board)."""

import json

from page_node import needs_node, run_page

pytestmark = needs_node


def m(uid, name, role="mentee", boost="Big boost", lift=6.0):
    return {"uid": uid, "name": name, "role": role, "boost": None if role == "mentor" else boost,
            "lift": None if role == "mentor" else lift, "quality": 12, "influence": 0.5,
            "unit": "MID", "age": 20}  # fmt: skip


G1 = {"name": None, "signal": 16, "strength": "Excellent role models",
      "members": [m(1, "Marco Vell", "mentor"), m(2, "Theo Marin"), m(3, "Matt Ilic")]}  # fmt: skip
G2 = {"name": "Mentoring Group 4", "signal": 15, "strength": "Strong role models",
      "members": [m(4, "Leo Brandt", "mentor"), m(5, "Ivo Pelc", "mentor"),
                  m(6, "Noah Gray", boost="Good boost", lift=3.5)]}  # fmt: skip


def test_map_links_join_each_mentee_to_his_mentors():
    out = run_page(f"return mapLinks({json.dumps([G1, G2])});")
    assert out == [
        {"from": 2, "to": 1, "group": 0},
        {"from": 3, "to": 1, "group": 0},
        {"from": 6, "to": 4, "group": 1},
        {"from": 6, "to": 5, "group": 1},
    ]


def test_group_sentence_names_everyone():
    say = lambda g: run_page(f"return groupSentence({json.dumps(g)});")  # noqa: E731
    assert say(G1) == "Marco Vell mentors Theo Marin and Matt Ilic. Both get a big boost."
    assert say(G2) == "Leo Brandt and Ivo Pelc mentor Noah Gray. He gets a good boost."
    mixed = json.loads(json.dumps(G1))
    mixed["members"][2] |= {"boost": "Small boost", "lift": 1.5}
    assert say(mixed) == (
        "Marco Vell mentors Theo Marin and Matt Ilic. "
        "Theo Marin gets a big boost and Matt Ilic gets a small boost."
    )
    three = json.loads(json.dumps(G1))
    three["members"].append(m(7, "Emil Kron"))
    assert say(three).endswith("All three get a big boost.")


def squad():
    return [
        {"uid": u, "name": n, "role": r, "quality": 10 + u, "influence": u / 10}
        for u, n, r in [(1, "Marco Vell", "mentor"), (2, "Theo Marin", "mentee"),
                        (3, "Matt Ilic", "mentee"), (4, "Leo Brandt", "mentor"),
                        (5, "Ivo Pelc", "mentor"), (6, "Noah Gray", "mentee"),
                        (8, "Dario Kesh", "flagged")]
    ]  # fmt: skip


def render(group):
    r = {"squad": squad(), "groups": [G1, G2], "thresholds": None}
    return run_page(
        f"report = {json.dumps(r)}; mapGroup = {json.dumps(group)}; renderMap(report);"
        "return {chips: $('map-chips').innerHTML, map: $('map').innerHTML,"
        " title: $('map-side-title').textContent, text: $('map-side-text').textContent};"
    )


def test_map_chips_are_toggle_buttons():
    out = render(None)
    assert out["chips"].count('aria-pressed="true"') == 1
    assert out["chips"].count("aria-pressed=") == 3
    # New groups go by their mentor, set-up ones by FM's name; the side card has the full title.
    assert ">All groups<" in out["chips"] and ">Marco Vell<" in out["chips"]
    assert ">Mentoring Group 4<" in out["chips"] and "New group with" not in out["chips"]
    assert out["title"] == "Reading the map"


def test_picking_a_group_draws_its_links_and_names():
    out = render(0)
    assert out["title"] == "New group with Marco Vell"
    assert out["text"] == "Marco Vell mentors Theo Marin and Matt Ilic. Both get a big boost."
    assert out["map"].count('class="mlink on"') == 2
    assert out["map"].count('class="mlink off"') == 2
    assert ">Theo Marin</text>" in out["map"]  # a mentee is named once his group is picked
    everyone = render(None)["map"]
    assert everyone.count('class="mlink"') == 4 and ">Theo Marin</text>" not in everyone
