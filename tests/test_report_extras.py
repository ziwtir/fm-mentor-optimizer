"""Report extras: playing time, shared wording, player details, the text plan, bug reports."""

import json
import re
from importlib import resources
from pathlib import Path

import pytest
from conftest import make_player

from fm_mentor_opt.adapter import load_json
from fm_mentor_opt.audit import INFLUENCE_WEIGHTS, audit_squad, influence_scores
from fm_mentor_opt.models import GameTime, MentoringGroup, Squad
from fm_mentor_opt.report import (
    about,
    boost_word,
    build_report,
    plan_text,
    playing_time,
    strength_word,
)
from fm_mentor_opt.web import bug_report

DEMO = str(resources.files("fm_mentor_opt").joinpath("data/demo_squad.json"))


def with_minutes(minutes):
    return make_player(1, 18).model_copy(update={"game_time": GameTime(minutes=minutes)})


@pytest.mark.parametrize(
    ("minutes", "leader", "expected"),
    [
        (900, 1800, "regular"),
        (899, 1800, "some"),
        (270, 1800, "some"),
        (269, 1800, "barely"),
        (0, 1800, "barely"),
        (0, 449, None),  # too early in the season to judge
        (0, 450, "barely"),
    ],
)
def test_playing_time_thresholds(minutes, leader, expected):
    assert playing_time(with_minutes(minutes), leader) == expected


def test_no_statistics_means_no_playing_time_label():
    assert playing_time(make_player(1, 18), 2000) is None


@pytest.mark.parametrize(
    ("lift", "word"),
    [(None, "–"), (5, "Big boost"), (4.99, "Good boost"), (3, "Good boost"), (1, "Small boost"),
     (0.99, "Little change"), (-0.99, "Little change"), (-1, "Held back")],
)  # fmt: skip
def test_boost_words(lift, word):
    assert boost_word(lift) == word


@pytest.mark.parametrize(
    ("level", "word"),
    [(16, "Excellent role models"), (15.99, "Strong role models"), (14.5, "Strong role models"),
     (13, "Good role models"), (12.99, "Decent role models")],
)  # fmt: skip
def test_strength_words(level, word):
    assert strength_word(level) == word


def test_page_and_python_use_the_same_boost_thresholds():
    # Until the page reads the words from the report, its own copy must not drift.
    page = resources.files("fm_mentor_opt").joinpath("static/index.html").read_text("utf-8")
    js = re.findall(r'lift (>=?) (-?\d+)\) return \{ word: "([^"]+)"', page)
    assert len(js) == 4
    for op, n, word in js:
        edge = float(n) if op == ">=" else float(n) + 0.001  # strict ">" starts just above
        assert boost_word(edge) == word, (op, n, word)


def test_report_carries_the_new_fields_as_plain_json():
    r = build_report(load_json(DEMO))
    json.dumps(r)
    assert r["season_started"] and r["game_date"] == "2028-01-15"
    members = [m for g in r["groups"] for m in g["members"]]
    assert all(g["strength"] for g in r["groups"])
    assert all(m["boost"] for m in members if m["role"] == "mentee")
    assert all(m["boost"] is None for m in members if m["role"] == "mentor")
    ade = next(m for m in members if m["name"] == "Ade Bello")
    assert ade["promised_game_time"] == "2028-03-31" and ade["morale"] == "slightly_poor"
    assert {m["playing"] for m in members} <= {"regular", "some", "barely"}
    promoted = r["prospects"]["promote"][0]
    assert promoted["game_time"]["other_minutes"] > 0 and promoted["playing"] == "barely"


def test_details_explain_every_player():
    squad = load_json(DEMO)
    r = build_report(squad)
    everyone = {str(p.uid) for p in squad.players + squad.prospects}
    assert everyone <= set(r["details"])
    assert sum(INFLUENCE_WEIGHTS.values()) == pytest.approx(1.0)
    # The parts add back up to exactly the influence the plan used.
    for p, score in zip(squad.players, influence_scores(squad.players), strict=True):
        parts = r["details"][str(p.uid)]["influence"]
        total = sum(v["value"] * v["weight"] for v in parts.values())
        assert total == pytest.approx(score, abs=0.01)
    prospect = r["details"][str(squad.prospects[0].uid)]
    assert prospect["influence"] is None and "professionalism" in prospect["personality"]


def test_plan_text_reads_like_the_page():
    r = build_report(load_json(DEMO))
    text = plan_text(r)
    assert text.startswith("Mentoring plan for Sample FC\n")
    new = sum(1 for g in r["groups"] if not g["already"])
    assert new and text.count("\nNew group: ") == new  # the plan's own groups have no number
    assert "Mentor  Marco Vell (31, Midfielder), personality 17.4" in text
    assert "Keep out of mentoring: Dario Kesh, Rafa Ondo, Yusuf Amri" in text
    assert "Jamie Holt (16): Promote, then" in text
    assert text.endswith(f"Made with Mentoring Optimizer v{r['about']['app']}")


def test_plan_text_marks_groups_already_set_up():
    squad = load_json(DEMO)
    plan = build_report(squad)["groups"]
    first = [m["uid"] for m in plan[0]["members"]]
    groups = [{"label": "Group 1", "member_uids": first, "number": 1}]
    redone = Squad.model_validate(squad.model_dump() | {"mentoring_groups": groups})
    r = build_report(redone)
    assert r["groups"][0]["already"]
    assert "(already set up)" in plan_text(r).splitlines()[2]


def test_an_empty_squad_still_reports():
    r = build_report(Squad(club_name="Empty", players=[]))
    assert r["groups"] == [] and not r["season_started"]
    assert plan_text(r).startswith("Mentoring plan for Empty")


def test_about_and_bug_report():
    info = about()
    assert info["app"] and info["fm_build"] is None
    try:
        audit_squad(None)  # type: ignore[arg-type]
    except AttributeError as exc:
        text = bug_report("Couldn't read this save.", exc)
    assert text.startswith(f"Mentoring Optimizer {info['app']}\n")
    assert "Couldn't read this save." in text and "  at fm_mentor_opt/audit.py:" in text
    # Only package/file names: no folders, so no user names in a public post.
    home = str(Path.home())
    assert home not in text and str(Path(__file__).parent) not in text
    assert bug_report("x").endswith("\n\nx")


def test_errors_from_the_app_carry_a_report(tmp_path):
    import threading

    from test_web import call

    from fm_mentor_opt.web import create_server

    bad = tmp_path / "broken.fm"
    bad.write_bytes(b"not a save")
    server, _ = create_server(0, history_dir=tmp_path / "data" / "history")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        status, body = call(base + "/api/open", {"path": str(bad)})
        answer = json.loads(body)
        assert status >= 400 and answer["error"]
        assert answer["report"].startswith("Mentoring Optimizer ")
        assert str(tmp_path) not in answer["report"].split("\n\n", 1)[0]
        status, body = call(base + "/api/demo", {})
        assert status == 200 and "Mentoring plan for Sample FC" in json.loads(body)["plan_text"]
    finally:
        server.shutdown()
        server.server_close()


def test_report_lists_trait_warnings():
    squad = Squad(
        club_name="X",
        players=[
            make_player(1, 28, 15, leadership=20, years_at_club=8.0),
            make_player(100, 17, 9, name="Keen"),
            make_player(101, 17, 9),
        ],
    )
    keen = squad.players[1]
    squad.players[1] = keen.model_copy(
        update={"personality": keen.personality.model_copy(update={"ambition": 19})}
    )
    r = build_report(squad)
    w = r["trait_warnings"]
    assert [x["name"] for x in w] == ["Keen"] and w[0]["trait"] == "ambition"
    assert (
        w[0]["text"]
        == f"Keen's Ambition (19) is well above his group's ({w[0]['group']}), so it may slip."
    )
    keen_row = next(m for g in r["groups"] for m in g["members"] if m["name"] == "Keen")
    assert keen_row["risks"] == ["ambition"]
    assert "Ambition may slip" in plan_text(r)


def test_a_youngster_left_out_by_the_trait_rule_says_why():
    squad = Squad(
        club_name="X",
        players=[
            make_player(1, 28, 16, determination=11, leadership=20, years_at_club=8.0),
            make_player(100, 17, 6, determination=17, name="Driven"),
            make_player(101, 17, 10),
            make_player(102, 17, 10),
        ],
    )
    r = build_report(squad)
    left = {p["name"]: p for p in r["unplaced"]}
    assert left["Driven"]["held_back"] == ["determination"]
    assert all(p["held_back"] == [] for name, p in left.items() if name != "Driven")


def _rule_breaking_setup() -> Squad:
    def vet(u, a, q, d):
        return make_player(u, a, q, determination=d, leadership=20, years_at_club=8.0)

    def kid(u, q, d):
        return make_player(u, 17, q, determination=d)

    return Squad(
        club_name="X",
        players=[vet(1, 32, 16, 19), vet(2, 32, 15, 19), vet(3, 26, 15, 12)]
        + [kid(100, 11, 19), kid(101, 7, 10), kid(102, 6, 16), kid(103, 12, 11)]
        + [kid(104, 11, 12), kid(105, 6, 14), kid(106, 7, 18)],
        mentoring_groups=[MentoringGroup(label="", member_uids=[1, 100, 101], number=12)],
    )


def test_a_set_up_group_broken_up_by_the_rule_says_why():
    r = build_report(_rule_breaking_setup())
    slips = r["current_groups"][0]["slips"]
    assert slips and slips[0].startswith("P100's Determination (19) is well above his group's (")
    left = {p["name"]: p for p in r["unplaced"]}
    assert left["P100"]["reason"].startswith(
        "Taken out of Mentoring Group 12: his Determination (19) is well above the group's ("
    )


def test_last_visit_says_who_joined_and_how_many_groups_changed():
    from fm_mentor_opt.plan_memory import RememberedMember, RememberedPlan

    squad = Squad(
        club_name="X",
        players=[
            make_player(1, 28, 16, leadership=20, years_at_club=8.0),
            make_player(2, 28, 16, leadership=20, years_at_club=8.0),
        ]
        + [make_player(u, 17, 10) for u in (100, 101, 102, 103)],
    )
    last = RememberedPlan(
        source="s.fm",
        game_date=None,
        saved_at="2026-12-11T18:00:00",
        groups=[
            [RememberedMember(uid=1, name="P1", role="mentor")]
            + [RememberedMember(uid=u, name=f"P{u}", role="mentee") for u in (100, 101)]
        ],
        set_up=0,
    )
    changes = build_report(squad, remembered=last)["memory"]["changes"]
    assert changes[-1] == "1 group is new or changed since your last visit."
    assert set(changes[:-1]) == {
        "P2 joins the plan.",
        "P102 joins the plan.",
        "P103 joins the plan.",
    }


def test_a_remembered_plan_with_no_groups_shows_no_last_visit():
    from fm_mentor_opt.plan_memory import RememberedPlan

    squad = Squad(
        club_name="X",
        players=[make_player(1, 28, 16, leadership=20, years_at_club=8.0)]
        + [make_player(u, 17, 10) for u in (100, 101)],
    )
    empty = RememberedPlan(
        source="s.fm", game_date=None, saved_at="2026-12-11T18:00:00", groups=[], set_up=0
    )
    assert build_report(squad, remembered=empty)["memory"] is None


def test_the_report_counts_youngsters_the_rule_keeps_out():
    r = build_report(_rule_breaking_setup())
    assert r["held_out"] == 1  # Daniel Darby's old FM group would drag his Determination down
