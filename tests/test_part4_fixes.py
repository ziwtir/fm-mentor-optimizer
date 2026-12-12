"""Part 4 review fixes: the editor shows warnings, keeps an edit across reloads and has a pool
of players not in a group; Home, Loan watch, Promises and the player page say what's true."""

import json
from importlib import resources

from page_files import PAGE as INDEX
from page_node import needs_node, run_page

pytestmark = needs_node


def js(value):
    return json.dumps(value)


MENTOR = {"uid": 1, "name": "Vet", "role": "mentor", "age": 30}
KID = {"uid": 10, "name": "Kid", "role": "mentee", "age": 17, "lift": 1.2, "boost": "Small boost"}


def report(**kw):
    base = {
        "source": "career.fm",
        "club": "Test FC",
        "groups": [],
        "current_groups": [],
        "flagged": [],
        "ticked": [],
        "trait_warnings": [],
        "memory": None,
        "squad": [],
        "edited": False,
    }
    return base | kw


# ---------------------------------------------------------------- the editor


def test_the_editor_shows_a_trait_that_may_slip():
    # Sortitoutsi bug 2: the warning must show while editing, not only after saving.
    kid = KID | {"risks": ["professionalism"]}
    html = run_page(
        f"editing = true; report = {js(report(squad=[MENTOR, kid]))};"
        f" draft = [[1, 10]]; drafted = [{{ members: [{js(MENTOR)}, {js(kid)}], problems: [],"
        " strength: 'Strong role models' }]; renderEditor(); return $('group-cards').innerHTML;"
    )
    assert "Professionalism may slip" in html


def test_players_not_in_a_group_wait_in_a_pool():
    squad = [
        MENTOR,
        {"uid": 2, "name": "Spare", "role": "mentor", "age": 29},
        KID,
        {"uid": 11, "name": "New kid", "role": "mentee", "age": 17},
        {"uid": 8, "name": "Bad apple", "role": "flagged", "age": 30},
        {"uid": 5, "name": "Middle", "role": "other", "age": 22},
    ]
    assert run_page(f"return poolOf({js(report(squad=squad))}, [[1, 10]]);") == [11, 2]


def test_moves_into_and_out_of_the_pool():
    def move(groups, uid, target):
        return run_page(f"return movePlayer({js(groups)}, {uid}, {js(target)});")

    assert move([[1, 2]], 9, 0) == [[1, 2, 9]]  # from the pool into a group with room
    assert move([[1, 2, 3]], 9, {"swap": 2}) == [[1, 9, 3]]  # swapped: 2 goes to the pool
    assert move([[1, 2]], 9, "new") == [[1, 2], [9]]
    assert move([[1, 2, 3], [4]], 2, "pool") == [[1, 3], [4]]
    assert move([[4]], 4, "pool") == []


def test_the_move_menu_for_a_player_in_the_pool():
    menu = run_page("return moveMenu([[1, 2, 3], [4, 5]], 9, (u) => 'P' + u);")
    assert [m["label"] for m in menu] == [
        "Swap with P1",
        "Swap with P2",
        "Swap with P3",
        "Move to the group with P4",
        "Start a new group",
    ]
    grouped = run_page("return moveMenu([[1, 2, 3], [4, 5]], 2, (u) => 'P' + u);")
    assert grouped[-1] == {"label": "Take out of the groups", "target": "pool"}


def test_an_edit_survives_a_reload_of_the_same_save():
    # The extras poll and FM's own saves redraw the plan; a half-made edit must not vanish.
    squad = [MENTOR, KID, {"uid": 11, "name": "Kid 2", "role": "mentee", "age": 18}]
    out = run_page(
        f"report = {js(report(squad=squad))}; startEditing();"
        " draft = [[11, 10], [1]]; renderPlan(report); return [editing, draft];"
    )
    assert out == [True, [[11, 10], [1]]]


def test_a_reload_drops_players_who_left_and_says_so():
    squad = [MENTOR, KID]
    out = run_page(
        f"report = {js(report(squad=squad + [{'uid': 11, 'name': 'Kid 2', 'role': 'mentee'}]))};"
        " startEditing(); draft = [[1, 10, 11]];"
        " drafted = [{ members: [{ uid: 1, name: 'Vet' }, { uid: 10, name: 'Kid' },"
        " { uid: 11, name: 'Kid 2' }], problems: [] }];"
        " let said = ''; toast = (m) => { said = m; };"
        f" report = {js(report(squad=squad))}; renderPlan(report); return [editing, draft, said];"
    )
    assert out == [True, [[1, 10]], "Kid 2 left the first team, so he's out of your groups."]


def test_another_save_ends_the_edit():
    out = run_page(
        f"report = {js(report(squad=[MENTOR]))}; startEditing();"
        f" report = {js(report(squad=[MENTOR], source='other.fm'))}; renderPlan(report);"
        " return editing;"
    )
    assert out is False


def test_the_plan_counts_only_steps_fm_will_take():
    ok = {"members": [{"uid": 1}, {"uid": 2}, {"uid": 3}], "already": False, "problems": []}
    bad = {"members": [{"uid": 4}], "already": False, "problems": ["FM needs exactly 3"]}
    text = run_page(f"return planIntro({js(report(groups=[ok, bad]))});")
    assert text.startswith("1 step.")


def test_an_edited_plan_says_when_the_suggested_one_does_better():
    note = "The suggested plan would put 2 more youngsters in groups FM will take."
    text = run_page(
        f"renderPlan({js(report(edited=True, suggested_note=note))});"
        " return $('edited-note').textContent;"
    )
    assert text.startswith("This is your own plan.") and text.endswith(note)


# ---------------------------------------------------------------- home, loans, promises, page


def test_home_says_it_is_still_reading():
    home = {"alerts": [], "count": 0, "first_visit": True, "changed": [], "glance": {}}
    pending = run_page(
        f"renderHome({js(report(home=home, extras_pending=True))});"
        " return $('home-sub').textContent;"
    )
    assert pending == "Still reading promises, loans and game time…"
    done = run_page(f"renderHome({js(report(home=home))}); return $('home-sub').textContent;")
    assert done == "Nothing needs doing right now."


LOANEES = [
    {"uid": 20, "name": "Out", "club": "Town", "minutes": 0, "starts": 0, "sub_apps": 0},
    {"uid": 21, "name": "Away", "club": "City", "minutes": 0, "starts": 0, "sub_apps": 0},
]


def test_loan_watch_waits_for_the_season():
    html = run_page(
        f"renderLoans({js(report(loans=LOANEES, season_started=False))});"
        " return $('loans-body').innerHTML;"
    )
    assert "warn" not in html and "barely playing" not in html
    assert "Too early in the season" in html
    started = run_page(
        f"renderLoans({js(report(loans=LOANEES, season_started=True))});"
        " return $('loans-body').innerHTML;"
    )
    assert "warn" in started


def test_finished_promises_keep_fm_in_capitals():
    unnamed = {
        "uid": 16,
        "name": "Penn",
        "kind": "unnamed",
        "kind_code": 220,
        "made_on": "2027-06-01",
        "deadline": "2027-12-01",
    }
    html = run_page(
        f"renderPromises({js(report(promises=[unnamed], game_date='2028-01-15'))});"
        " return $('promises-body').innerHTML;"
    )
    assert "FM doesn" in html and "fm doesn" not in html
    assert "Happiness" not in html  # the page names no FM screen it can't be sure of
    assert "Promises screen" not in INDEX


def test_the_player_page_counts_starts_and_days_properly():
    loanee = {"uid": 20, "name": "Out", "club": "Town", "minutes": 132, "starts": 1, "sub_apps": 3}
    loan = run_page(f"return pageBody('loan', 'loan', {js(loanee)}, {{}}, null);")
    assert "1 start and 3 as a substitute" in loan
    gt = {"minutes": 90, "starts": 1, "sub_apps": 1, "rating": None, "other_minutes": 0}
    game = run_page(
        f"report = {js(report())};"
        f" return pageBody('game', 'squad', {js(KID | {'game_time': gt})}, {{}}, null);"
    )
    assert "1 start and 1 as a substitute" in game

    def due(deadline):
        promise = {"uid": 10, "kind": "playing_time", "made_on": "2033-01-01", "deadline": deadline}
        r = report(promises=[promise], game_date="2033-03-05")
        return run_page(
            f"report = {js(r)}; return pageBody('promises', 'squad', {js(KID)}, {{}}, null);"
        )

    assert "1 day left" in due("2033-03-06")
    assert "due today" in due("2033-03-05") and "0 days" not in due("2033-03-05")


def test_the_start_screen_never_says_group_1():
    # FM numbers its own groups; the plan calls a new group after its mentor (sortitoutsi bug 1).
    assert ">Group 1<" not in INDEX
    assert "New group with Marco Vell" in INDEX


def test_the_sample_squad_has_loanees_and_promises():
    path = resources.files("fm_mentor_opt").joinpath("data/demo_squad.json")
    data = json.loads(path.read_text(encoding="utf-8"))
    assert len(data["loans"]) >= 3 and len(data["promises"]) >= 2
    team = {p["uid"] for p in data["players"]}
    assert all(p["uid"] in team for p in data["promises"])
    assert not team & {x["uid"] for x in data["loans"]}
