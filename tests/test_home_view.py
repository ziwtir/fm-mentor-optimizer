"""Home's page: five alerts first, a count on the tab, the squad at a glance (board `Main`)."""

import json

from page_node import needs_node, run_page

pytestmark = needs_node


def alert(i, level="soon", kind="loans", action="loans", uids=()):
    return {
        "level": level,
        "kind": kind,
        "title": f"Alert {i}",
        "body": f"Body {i}.",
        "uids": list(uids),
        "action": action,
    }


def home(**kw):
    base = {
        "alerts": [],
        "count": 0,
        "first_visit": False,
        "changed": [],
        "all_set": 0,
        "glance": {
            "first_team": 24,
            "on_loan": 27,
            "other_teams": 21,
            "most_minutes": {"name": "Rui Araki", "minutes": 3150},
        },
    }
    return base | kw


def render(h, squad=()):
    r = {
        "club": "MK Dons",
        "game_date": "2033-03-05",
        "source": "career.fm",
        "home": h,
        "squad": list(squad),
    }
    return run_page(
        f"report = {json.dumps(r)}; lookup = new Map(report.squad.map((p) => [p.uid, p]));"
        " renderHome(report);"
        " return { body: $('home-body').innerHTML, sub: $('home-sub').textContent,"
        " count: $('home-count').textContent, countHidden: $('home-count').hidden };"
    )


def test_home_shows_five_then_more():
    out = render(home(alerts=[alert(i) for i in range(7)], count=7))
    assert out["body"].count('class="alert ') == 5 and "Show 2 more" in out["body"]
    assert out["sub"] == "7 things to look at. The most urgent are first."


def test_alert_text_is_escaped():
    bad = alert(1) | {"title": "<b>Bad</b>", "body": "<i>x</i>"}
    body = render(home(alerts=[bad], count=1))["body"]
    assert "<b>Bad</b>" not in body and "&lt;b&gt;Bad&lt;/b&gt;" in body and "&lt;i&gt;x" in body


def test_levels_are_words_not_just_colour():
    body = render(home(alerts=[alert(1, "act"), alert(2, "soon"), alert(3, "info")], count=2))[
        "body"
    ]
    assert "Act now" in body and "Soon" in body and "Good to know" in body


def test_actions_open_the_right_screen():
    squad = [{"uid": 9, "name": "Kawashima"}]
    body = render(
        home(alerts=[alert(1, action="loans"), alert(2, action="player", uids=[9])], count=2), squad
    )["body"]
    assert 'data-action="loans"' in body and "Open loan watch" in body
    assert 'data-action="player" data-uid="9"' in body and "Open Kawashima" in body


def test_first_visit_says_changes_fill_in():
    body = render(home(first_visit=True))["body"]
    assert "Fills in from your next save" in body


def test_count_badge_on_the_tab():
    assert render(home(alerts=[alert(1)], count=1))["count"] == "1"
    assert render(home())["countHidden"] is True
    assert render(home())["sub"] == "Nothing needs doing right now."


def test_glance_and_all_set():
    body = render(home(all_set=5))["body"]
    for part in (
        "24",
        "first team",
        "27",
        "out on loan",
        "21",
        "Rui Araki",
        "3,150",
        "All 5 groups in FM match the plan.",
    ):
        assert part in body, part
