"""Whole squad (IdeaSquad board): filters with counts, a search box, rows that open the player."""

import json

from page_node import needs_node, run_page

pytestmark = needs_node


def p(uid, name, role, minutes=None, **kw):
    gt = (
        None if minutes is None else {"starts": 5, "sub_apps": 1, "minutes": minutes, "rating": 7.0}
    )
    return {"uid": uid, "name": name, "role": role, "age": 20, "unit": "MID", "quality": 12.0,
            "determination": 12, "professionalism": 12, "ambition": 12, "controversy": 8,
            "influence": uid / 10, "game_time": gt, "playing": None, "morale": "good",
            **kw}  # fmt: skip


SQUAD = [
    p(1, "Marco Vell", "mentor", 1930),
    p(2, "Tomás Reyes", "mentee", 400),
    p(3, "Theo Marin", "mentee"),
    p(4, "Dario Kesh", "flagged", 1745),
    p(5, "Ole Strand", "other", 0),
]


def call(js):
    return run_page(f"const P = {json.dumps(SQUAD)}; {js}")


def names(rows):
    return [r["name"] for r in rows]


def test_filter_counts_add_up():
    counts = call("return filterCounts(P);")
    assert counts == {"all": 5, "mentor": 1, "mentee": 2, "flagged": 1, "other": 1}


def test_search_ignores_case_and_accents():
    out = call('return squadRows(P, "all", "TOMAS", { key: "name", dir: 1 });')
    assert names(out) == ["Tomás Reyes"]
    assert names(call('return squadRows(P, "all", "  reyes ", { key: "name", dir: 1 });')) == [
        "Tomás Reyes"
    ]


def test_filter_and_search_combine():
    out = call('return squadRows(P, "mentee", "t", { key: "name", dir: 1 });')
    assert names(out) == ["Theo Marin", "Tomás Reyes"]
    assert names(call('return squadRows(P, "mentor", "theo", { key: "name", dir: 1 });')) == []


def test_sort_keeps_missing_values_last():
    down = call('return squadRows(P, "all", "", { key: "minutes", dir: -1 });')
    up = call('return squadRows(P, "all", "", { key: "minutes", dir: 1 });')
    assert names(down) == ["Marco Vell", "Dario Kesh", "Tomás Reyes", "Ole Strand", "Theo Marin"]
    assert names(up) == ["Ole Strand", "Tomás Reyes", "Dario Kesh", "Marco Vell", "Theo Marin"]


def render(js_before=""):
    return call(
        f"report = {{ squad: P }}; {js_before} renderSquad(report);"
        "return { chips: $('squad-chips').innerHTML, table: $('squad').innerHTML,"
        " empty: $('squad-empty').innerHTML, emptyHidden: $('squad-empty').hidden,"
        " tableHidden: $('squad-wrap').hidden };"
    )


def test_filter_chips_show_counts_and_state():
    out = render('squadFilter = "mentee";')
    assert out["chips"].count('aria-pressed="true"') == 1
    assert 'data-filter="mentee" aria-pressed="true"' in out["chips"]
    assert 'Mentees <span class="count">2</span>' in out["chips"]
    assert out["table"].count('class="srow"') == 2


def test_rows_open_the_player_and_name_him():
    out = render()
    assert (
        'data-uid="1"' in out["table"]
        and '<button class="pl" type="button" data-uid="1">' in out["table"]
    )
    assert "20, midfielder" in out["table"]


def test_empty_state_offers_to_clear():
    out = render('squadQuery = "zzz";')
    assert out["tableHidden"] is True and out["emptyHidden"] is False
    assert "Clear the search" in out["empty"] and "zzz" in out["empty"]
