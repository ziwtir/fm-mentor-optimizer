"""The plan as tickable group cards (IdeaPlan board): which steps there are, and which are done."""

import json

from page_node import needs_node, run_page

pytestmark = needs_node


def m(uid, name, role="mentee", **kw):
    return {"uid": uid, "name": name, "role": role, "age": 17, "unit": "MID", "quality": 10,
            "lift": 5.0, "boost": "Big boost", "stays": False, "risks": [], **kw}  # fmt: skip


def report(**kw):
    r = {
        "club": "Test FC",
        "groups": [
            {
                "name": "Group 1",
                "already": False,
                "signal": 15,
                "strength": "Strong role models",
                "members": [m(1, "Vet", "mentor"), m(2, "Kid"), m(3, "Lad")],
            },
            {
                "name": None,
                "already": False,
                "signal": 14,
                "strength": "Good role models",
                "members": [m(4, "Old", "mentor"), m(5, "Boy")],
            },
        ],  # fmt: skip
        "current_groups": [],
        "flagged": [],
        "ticked": [],
        "groups_read": True,
    }
    return r | kw


def steps(r):
    js = "return {s: planSteps(r), n: doneCount(planSteps(r)), intro: planIntro(r)};"
    return run_page(f"const r = {json.dumps(r)}; {js}")


def test_unreadable_groups_tick_by_hand():
    out = steps(report(groups_read=False))
    assert out["s"]["clear"] == []
    assert [s["done"] or s["locked"] for s in out["s"]["groups"]] == [False, False]
    assert "tick themselves" not in out["intro"] and "ticks itself" not in out["intro"]
    assert "couldn't be read" in out["intro"]
    ticked = steps(report(groups_read=False, ticked=["g:1,2,3"]))
    assert [s["done"] for s in ticked["s"]["groups"]] == [True, False]
    assert ticked["n"] == {"done": 1, "total": 2}


def test_set_up_groups_are_ticked_and_locked():
    r = report()
    r["groups"][1]["already"] = True
    out = steps(r)
    assert [(s["done"], s["locked"]) for s in out["s"]["groups"]] == [(False, False), (True, True)]
    assert [s["key"] for s in out["s"]["groups"]] == ["g:1,2,3", "g:4,5"]
    assert out["n"] == {"done": 1, "total": 2}
    assert "tick themselves" in out["intro"]


def test_clear_out_steps():
    bad = m(9, "Rotten", "flagged")
    r = report(
        flagged=[bad],
        current_groups=[
            {"label": "Group 3", "members": [bad, m(2, "Kid")]},
            {"label": "Group 1", "members": [m(1, "Vet", "mentor"), m(2, "Kid"), m(3, "Lad")]},
        ],
        ticked=["break:2,9"],
    )
    clear = steps(r)["s"]["clear"]
    assert [(s["key"], s["done"]) for s in clear] == [("out:9", False), ("break:2,9", True)]
    assert clear[0]["title"] == "Take Rotten out of mentoring"
    assert clear[1]["title"] == "Break up Group 3 in FM"
    assert clear[1]["detail"] == "Rotten and Kid."
    assert steps(report())["s"]["clear"] == []


def test_tick_keys_sort_numbers_as_numbers():
    assert run_page('return tickKey("g", [10, 9, 100]);') == "g:9,10,100"


def test_playing_time_words():
    out = run_page(
        """
        const gt = (s, b, min) => ({ starts: s, sub_apps: b, minutes: min });
        return [
          gamesText({ game_time: gt(5, 1, 1930) }, {}),
          gamesText({ game_time: gt(1, 0, 90) }, {}),
          gamesText({ game_time: gt(0, 0, 0) }, {}),
          gamesText({ game_time: null }, { extras_pending: true }),
          gamesText({ game_time: null }, {}),
        ];
        """
    )
    assert out == [
        "6 games, 1,930 min",
        "1 game, 90 min",
        "No games yet",
        "Reading game time…",
        "–",
    ]


def test_the_cards_render_rows_that_open_the_player():
    r = report()
    r["groups"][0]["members"][1]["playing"] = "barely"
    html = run_page(
        f"report = {json.dumps(r)}; renderPlan(report); return $('group-cards').innerHTML;"
    )
    assert html.count('class="prow') == 5
    assert 'data-uid="2"' in html and "Barely playing" in html
    assert html.count('type="checkbox"') == 2
    assert 'Done in FM<span class="sr">: Group 1</span>' in html
