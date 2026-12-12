"""Promises: what you promised, time left, and squad status against minutes (board `Promises`)."""

import json

from page_node import needs_node, run_page

pytestmark = needs_node


def promise(uid, name, kind="playing_time", made="2033-01-01", due="2033-03-02", code=1, role=None):
    return {"uid": uid, "name": name, "kind": kind, "kind_code": code, "made_on": made,
            "deadline": due, "role": role}  # fmt: skip


def player(uid, name, minutes, status=None, age=24):
    return {"uid": uid, "name": name, "age": age, "squad_status": status,
            "game_time": {"starts": 0, "sub_apps": 0, "minutes": minutes, "other_minutes": 0,
                          "rating": None}}  # fmt: skip


def body(report):
    report = {"extras_pending": False, "squad": [], "game_date": "2033-01-31"} | report
    return run_page(
        f"report = {json.dumps(report)}; renderPromises(report);"
        " return $('promises-body').innerHTML;"
    )


def test_promise_progress():
    p = promise(1, "Darby")
    half = run_page(f"return promiseState({json.dumps(p)}, '2033-01-31');")
    assert half == {"active": True, "used": 0.5, "daysLeft": 30}
    late = run_page(f"return promiseState({json.dumps(p)}, '2033-03-10');")
    assert late["active"] is False and late["used"] == 1


def test_unnamed_promise_says_so():
    html = body({"promises": [promise(1, "Daniel Darby", kind="unnamed", code=220)]})
    assert "Daniel Darby" in html and "FM doesn’t name this kind in the save" in html
    assert run_page(f"return promiseText({json.dumps(promise(1, 'X'))});") == "Playing time"
    role = promise(1, "X", kind="position_and_role", code=208, role="Inverted Wing-Back")
    assert (
        run_page(f"return promiseText({json.dumps(role)});")
        == "Position and role: Inverted Wing-Back"
    )


def test_missing_dates_show_no_bar():
    html = body({"promises": [promise(1, "Darby", made=None)]})
    assert "Darby" in html and 'class="pbar"' not in html


def test_finished_promises_say_the_save_cant_tell():
    html = body({"promises": [promise(1, "Tollefson", due="2033-01-10")]})
    assert "Finished" in html and "Tollefson" in html
    assert "doesn’t say whether these were kept" in html


def test_status_and_minutes_list():
    squad = [
        player(1, "Rui Araki", 3150, "regular_starter"),
        player(2, "Prieto", 887, "important_player", 21),
        player(3, "Kawashima", 2622, "star_player"),
        player(4, "Fringe", 10, "fringe_player"),
    ]
    out = run_page(f"return statusMinutes({json.dumps(squad)});")
    assert [(x["name"], x["status"]) for x in out] == [("Prieto", "Important player")]
    assert out[0]["leader"] == "Rui Araki" and round(out[0]["share"], 2) == 0.28


def test_promises_empty_state():
    assert "No promises in this save." in body({"promises": []})
    assert "Reading your promises…" in body({"promises": [], "extras_pending": True})


def test_promise_names_are_escaped():
    html = body({"promises": [promise(1, "<b>Bad</b>")]})
    assert "<b>Bad</b>" not in html and "&lt;b&gt;Bad&lt;/b&gt;" in html


def test_promises_stack_on_a_narrow_window():
    # Four columns don't fit at 375px: each promise becomes a small stack, no sideways scroll.
    from page_files import STATIC

    css = (STATIC / "css" / "base.css").read_text("utf-8")
    narrow = css[css.index("/* promises */") :]
    block = narrow[narrow.index("@media (max-width: 640px)") :]
    assert (
        ".sheet.promises { min-width: 0; }" in block
        and ".sheet.promises tr { display: grid;" in block
    )
