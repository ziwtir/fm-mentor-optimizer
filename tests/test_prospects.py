"""'Worth promoting': which youth and reserve players a first-team group would really help."""

from datetime import date

from conftest import make_player
from test_load_save import fake_player

from fm_mentor_opt.adapter import load_save
from fm_mentor_opt.arrange import group_names
from fm_mentor_opt.audit import AuditConfig, audit_squad
from fm_mentor_opt.models import Squad
from fm_mentor_opt.prospects import action_text, assess_prospects
from fm_mentor_opt.report import build_report
from fm_mentor_opt.solver import solve

CFG = AuditConfig()


def assess(squad, max_group_size=3):
    report = audit_squad(squad, CFG)
    plan = solve(report, max_group_size=max_group_size)
    return {
        x.player.name: x for x in assess_prospects(squad, report, plan, CFG, max_group_size)
    }, plan


def youth(uid, quality, ca=80, pa=160, age=16, **kw):
    return make_player(
        uid,
        age,
        quality=quality,
        current_ability=ca,
        potential_ability=pa,
        name=kw.pop("name", f"Kid{uid}"),
        reputation=10,
        years_at_club=1.0,
        **kw,
    )


def first_team(*extra_mentors):
    """Two strong mentors and four first-team youngsters: two full groups of three."""
    players = [
        make_player(1, 31, quality=18, name="Vet A", squad_status="key_player"),
        make_player(2, 30, quality=17, name="Vet B", squad_status="key_player"),
        *extra_mentors,
        make_player(10, 19, quality=12, name="FT kid 1", potential_ability=130),
        make_player(11, 20, quality=12, name="FT kid 2", potential_ability=130),
        make_player(12, 19, quality=13, name="FT kid 3", potential_ability=125),
        make_player(13, 20, quality=13, name="FT kid 4", potential_ability=125),
    ]
    return players


def test_strong_personality_stays_in_the_youth_team():
    squad = Squad(club_name="X", players=first_team(), prospects=[youth(100, 17, name="Model pro")])
    found, _ = assess(squad)
    assert found["Model pro"].verdict == "fine"


def test_close_to_his_potential_is_not_worth_moving_up():
    squad = Squad(
        club_name="X",
        players=first_team(),
        prospects=[youth(100, 7, ca=110, pa=125, name="Capped")],
    )
    found, _ = assess(squad)
    assert found["Capped"].verdict == "skip"
    assert "potential" in found["Capped"].reason


def test_weak_personality_wonderkid_is_promoted_into_a_full_group():
    squad = Squad(club_name="X", players=first_team(), prospects=[youth(100, 7, name="Wonderkid")])
    found, plan = assess(squad)
    kid = found["Wonderkid"]
    assert kid.verdict == "promote"
    assert kid.placement.replaces is not None  # groups of three are full: he takes a place
    assert kid.placement.replaces.player.name.startswith("FT kid")
    _, refs = group_names(plan.groups, [])
    text = action_text(kid, plan, refs)
    assert "place in the new group with " in text  # named by its mentor, never a plan number
    assert "Group" not in text


def test_two_youngsters_never_take_the_same_place():
    squad = Squad(
        club_name="X",
        players=first_team(),
        prospects=[youth(100, 7, name="A"), youth(101, 7, name="B"), youth(102, 7, name="C")],
    )
    found, _ = assess(squad)
    taken = [
        x.placement.replaces.uid
        for x in found.values()
        if x.verdict == "promote" and x.placement.replaces
    ]
    assert len(taken) == len(set(taken))


def test_a_spare_mentor_starts_a_new_group():
    spare = make_player(3, 29, quality=16, name="Spare mentor", squad_status="key_player")
    squad = Squad(club_name="X", players=first_team(spare), prospects=[youth(100, 7, name="Kid")])
    report = audit_squad(squad, CFG)
    plan = solve(report)
    placed = {a.player.name for g in plan.groups for a in g}
    if "Spare mentor" in placed:  # the solver used every mentor: nothing spare to test here
        return
    kid = {x.player.name: x for x in assess_prospects(squad, report, plan, CFG)}["Kid"]
    assert kid.verdict == "promote"
    assert kid.placement.mentor.player.name == "Spare mentor"
    assert kid.placement.third  # FM groups need three players
    assert "new group with Spare mentor" in action_text(kid, plan, group_names(plan.groups, [])[1])


def test_too_old_for_the_mentee_age_is_ignored():
    squad = Squad(
        club_name="X", players=first_team(), prospects=[youth(100, 7, age=23, name="Old")]
    )
    found, _ = assess(squad)
    assert "Old" not in found


def test_report_lists_prospects_and_old_json_still_loads():
    squad = Squad(
        club_name="X",
        players=first_team(),
        prospects=[youth(100, 7, name="Wonderkid"), youth(101, 17, name="Model pro")],
    )
    r = build_report(squad)["prospects"]
    assert [p["name"] for p in r["promote"]] == ["Wonderkid"]
    assert [p["name"] for p in r["fine"]] == ["Model pro"]
    assert r["promote"][0]["action"].startswith("Promote")
    assert r["read"] == 2

    old = Squad.model_validate(
        {"club_name": "Old", "players": []}
    )  # saved before prospects existed
    assert old.prospects == []


def test_demo_squad_shows_the_feature():
    from importlib import resources

    from fm_mentor_opt.adapter import load_json

    demo = resources.files("fm_mentor_opt").joinpath("data/demo_squad.json")
    r = build_report(load_json(str(demo)))["prospects"]
    assert r["promote"] and r["fine"] and r["skip"]


def test_save_reader_collects_youth_but_not_loans_or_older_reserves(fake_fmsave):
    players = [
        fake_player(1, "Vet", 31, date(1996, 2, 1), "mc", team_id=70, ability=150),
        fake_player(
            2,
            "U18 kid",
            16,
            date(2011, 3, 1),
            "stc",
            team_id=71,
            ability=70,
            personality=8,
            status="youngster",
        ),
        fake_player(3, "Reserve 26", 26, date(2001, 3, 1), "dc", team_id=72, ability=90),
        fake_player(
            4,
            "Loanee",
            18,
            date(2009, 3, 1),
            "mc",
            team_id=71,
            ability=80,
            on_loan=True,
            loan_parent=7,
        ),
    ]
    fake_fmsave(players)
    squad = load_save("career.fm")
    assert [p.name for p in squad.players] == ["Vet"]
    assert [p.name for p in squad.prospects] == ["U18 kid"]
    assert squad.left_out["other_teams"] == 2


def test_a_prospect_is_not_put_where_his_determination_would_slip():
    players = [
        make_player(1, 31, quality=15, name="Vet", determination=12, squad_status="key_player"),
        make_player(10, 19, quality=12, name="FT kid 1", potential_ability=130),
        make_player(11, 20, quality=12, name="FT kid 2", potential_ability=130),
    ]
    found, plan = assess(
        Squad(
            club_name="X",
            players=players,
            prospects=[youth(100, 8, name="Driven", determination=18)],
        )
    )
    assert plan.groups  # the vet and the two first-team kids make a group
    o = found["Driven"].placement
    assert o is None or o.group is None


def test_a_new_group_is_never_filled_with_a_youngster_the_rule_holds_back():
    def vet(uid, age, q, name):
        return make_player(
            uid,
            age,
            q,
            name=name,
            determination=11,
            squad_status="key_player",
            leadership=20,
            years_at_club=8.0,
        )

    players = [
        vet(1, 31, 16, "Vet A"),
        vet(2, 30, 15, "Vet B"),
        make_player(10, 19, 10, name="FT kid 1", determination=11, potential_ability=150),
        make_player(11, 19, 10, name="FT kid 2", determination=11, potential_ability=150),
        make_player(12, 18, 8, name="Driven", determination=18, potential_ability=170),
    ]
    squad = Squad(
        club_name="X", players=players, prospects=[youth(100, 8, name="Prospect", determination=10)]
    )
    r = build_report(squad)
    actions = [x["action"] for x in r["prospects"]["promote"]]
    assert actions and all("Driven" not in a for a in actions)
