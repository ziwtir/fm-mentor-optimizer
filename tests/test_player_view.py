"""The full player page's display logic (board `Player`)."""

import json

from page_node import needs_node, run_page

pytestmark = needs_node

OWN = {
    "professionalism": 13,
    "determination": 16,
    "ambition": 14,
    "temperament": 5,
    "pressure": 11,
    "sportsmanship": 7,
    "controversy": 15,
    "loyalty": 10,
    "adaptability": 7,
}
MENTOR = OWN | {"professionalism": 14, "temperament": 15, "controversy": 7, "pressure": 9}


def test_trait_rows_mentor_better_first():
    rows = run_page(f"return traitRows({json.dumps(OWN)}, {json.dumps(MENTOR)});")
    assert [r["trait"] for r in rows[:3]] == ["temperament", "controversy", "professionalism"]
    assert [r["better"] for r in rows[:3]] == [True, True, True]
    assert not any(r["better"] for r in rows[3:])  # equal or his own is better
    assert next(r for r in rows if r["trait"] == "pressure")["better"] is False


def test_page_tabs_for_each_kind_of_player():
    assert run_page("return pageTabs('squad');") == ["mentoring", "game", "development", "promises"]
    assert run_page("return pageTabs('youth');") == ["mentoring", "game", "promises"]
    assert run_page("return pageTabs('loan');") == ["loan", "promises"]


def test_back_returns_to_the_screen():
    r = {
        "groups": [],
        "squad": [
            {
                "uid": 5,
                "name": "Darby",
                "age": 21,
                "unit": "DEF",
                "role": "mentee",
                "game_time": None,
                "flags": [],
            }
        ],
        "details": {},
        "promises": [],
        "loans": [],
        "history_points": {},
        "trait_warnings": [],
        "unplaced": [],
    }
    out = run_page(
        f"report = {json.dumps(r)}; lookup = new Map(report.squad.map((p) => [p.uid, p]));"
        " setView('loans'); openPage(5); const during = document.body.dataset.view;"
        " const name = $('page-name').textContent; pageBack();"
        " return [during, name, document.body.dataset.view];"
    )
    assert out == ["player", "Darby", "loans"]


def test_a_loanee_has_a_page():
    r = {
        "groups": [],
        "squad": [],
        "details": {},
        "promises": [],
        "history_points": {},
        "trait_warnings": [],
        "unplaced": [],
        "loans": [
            {
                "uid": 7,
                "name": "Segovia",
                "age": 18,
                "club": "Bristol City",
                "start": "2032-09-01",
                "end": "2033-06-30",
                "starts": 1,
                "sub_apps": 0,
                "minutes": 120,
                "rating": 6.4,
                "potential": 185,
            }
        ],
    }
    out = run_page(
        f"report = {json.dumps(r)}; lookup = new Map(); openPage(7);"
        " return [$('page-name').textContent, $('page-body').innerHTML];"
    )
    assert out[0] == "Segovia" and "Bristol City" in out[1] and "120" in out[1]


def test_the_page_name_shrinks_on_a_narrow_window():
    # A 46px "Christodoulopoulos" broke mid-word at 375 in Rubik: 32px there, like the plan's title.
    from page_files import STATIC

    css = (STATIC / "css" / "base.css").read_text("utf-8")
    block = css[css.index("/* player page */") :]
    assert "@media (max-width: 640px) { .page-name { font-size: var(--fs-big); } }" in block
