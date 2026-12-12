"""What the share card shows: club, date, each group, the total; never personality numbers."""

import json

from page_node import needs_node, run_page

pytestmark = needs_node


def m(uid, name, role="mentee", quality=12.3):
    return {
        "uid": uid,
        "name": name,
        "role": role,
        "quality": quality,
        "lift": 4.4,
        "boost": "Big boost",
    }


def group(name, *members, problems=()):
    return {
        "name": name,
        "strength": "Strong role models",
        "members": list(members),
        "problems": list(problems),
    }


G1 = group(
    "Mentoring Group 1",
    m(1, "Luka Vuskovic", "mentor", 17.4),
    m(2, "Quentin Husser"),
    m(3, "Jose Carneiro"),
)
G2 = group(
    None,
    m(4, "Alex Scott", "mentor", 16.1),
    m(5, "Mateus Fernandes", "mentor", 15.9),
    m(6, "Gabriel Boedo"),
)
G3 = group(None, m(7, "Kid A"), m(8, "Kid B"), problems=["FM needs exactly 3 players in a group."])
R = {"club": "MK Dons", "game_date": "2033-02-17", "groups": [G1, G2, G3]}


def lines(r=R):
    return run_page(f"return shareLines({json.dumps(r)});")


def test_share_lines_have_no_personality_numbers():
    out = json.dumps(lines())
    assert "Luka Vuskovic" in out and "Gabriel Boedo" in out
    for number in ("17.4", "16.1", "12.3", "4.4"):
        assert number not in out


def test_share_shows_mentors_mentees_and_strength():
    out = lines()
    assert out["groups"][0] == {
        "name": "Mentoring Group 1",
        "mentors": ["Luka Vuskovic"],
        "mentees": ["Quentin Husser", "Jose Carneiro"],
        "strength": "Strong role models",
    }
    assert out["groups"][1]["name"] == "New group"
    assert out["heading"] == "Who mentors who"


def test_share_total_sentence():
    assert lines()["total"] == "3 youngsters with a role model, in 2 groups"
    one = {
        "club": "X",
        "game_date": None,
        "groups": [R["groups"][0] | {"members": R["groups"][0]["members"][:2]}],
    }
    assert lines(one)["total"] == "1 youngster with a role model, in 1 group"


def test_share_skips_groups_fm_wont_take():
    assert [g["mentees"] for g in lines()["groups"]].count(["Kid A", "Kid B"]) == 0
