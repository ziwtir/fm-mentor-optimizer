from conftest import make_player

from fm_mentor_opt.audit import audit_squad
from fm_mentor_opt.models import MentoringGroup, Squad
from fm_mentor_opt.report import build_report
from fm_mentor_opt.solver import group_value, score_existing, solve


def uids(plan):
    return [[a.uid for a in g] for g in plan.groups]


def test_groups_respect_size_limits(report):
    for size in (3, 4, 5, 6):
        plan = solve(report, max_group_size=size)
        assert plan.groups
        for g in plan.groups:
            assert 3 <= len(g) <= size


def test_every_group_has_one_or_two_mentors(report):
    for g in solve(report).groups:
        assert 1 <= sum(a.role == "mentor" for a in g) <= 2


def test_nobody_is_in_two_groups(report):
    placed = [u for g in uids(solve(report)) for u in g]
    assert len(placed) == len(set(placed))


def test_flagged_players_are_never_placed(report):
    for g in solve(report).groups:
        assert all(a.role != "flagged" for a in g)


def test_top_prospects_get_the_best_mentor(report):
    plan = solve(report)
    group_of = {a.player.name: i for i, g in enumerate(plan.groups) for a in g}
    assert group_of["Theo Marin"] == group_of["Marco Vell"]


def test_beats_the_current_groups(squad, report):
    current = score_existing(report, [g.member_uids for g in squad.mentoring_groups])
    assert solve(report).score > current


def test_result_is_deterministic(report):
    assert uids(solve(report)) == uids(solve(report))


def test_score_equals_sum_of_groups(report):
    plan = solve(report)
    assert abs(plan.score - sum(group_value(g) for g in plan.groups)) < 1e-9


def test_no_mentors_means_no_groups():
    kids = [make_player(i, 18, quality=10) for i in range(5)]
    plan = solve(audit_squad(Squad(club_name="Kids FC", players=kids)))
    assert plan.groups == []
    assert len(plan.unassigned_mentees) == 5


def test_too_few_players_for_a_group():
    squad = Squad(club_name="Tiny", players=[make_player(1, 30, 17), make_player(2, 18, 9)])
    assert solve(audit_squad(squad)).groups == []


def test_one_mentee_two_mentors_makes_one_group():
    players = [
        make_player(1, 30, 17, squad_status="key_player", reputation=9000),
        make_player(2, 31, 16, squad_status="key_player", reputation=8000),
        make_player(3, 18, 9),
    ]
    plan = solve(audit_squad(Squad(club_name="Small", players=players)))
    assert [sorted(g) for g in uids(plan)] == [[1, 2, 3]]


def test_mentee_who_would_not_benefit_is_left_out():
    players = [
        make_player(1, 30, 14, squad_status="key_player", reputation=9000),
        make_player(2, 18, 9),
        make_player(3, 18, 9),
        make_player(4, 18, 19),  # already better than the only mentor
    ]
    plan = solve(audit_squad(Squad(club_name="X", players=players)))
    assert [a.uid for a in plan.unassigned_mentees] == [4]


def test_default_groups_have_exactly_three_players(report):
    plan = solve(report)
    assert plan.groups
    assert all(len(g) == 3 for g in plan.groups)


def _with_groups(squad, groups):
    return squad.model_copy(
        update={
            "mentoring_groups": [
                MentoringGroup(label=f"Group {i + 1}", member_uids=g) for i, g in enumerate(groups)
            ]
        }
    )


def test_plan_stays_the_same_after_small_personality_changes(squad):
    first = build_report(squad)
    set_up = [[m["uid"] for m in g["members"]] for g in first["groups"]]
    # play on: a couple of youngsters' personalities shift a little
    players = []
    for p in squad.players:
        if p.name in ("Theo Marin", "Sami Toure"):
            p = p.model_copy(update={"determination": p.determination + 1})
        players.append(p)
    later = _with_groups(squad.model_copy(update={"players": players}), set_up)
    second = build_report(later)
    assert sorted(sorted(m["uid"] for m in g["members"]) for g in second["groups"]) == sorted(
        sorted(g) for g in set_up
    )
    assert all(g["already"] for g in second["groups"])
    assert all(m["stays"] for g in second["groups"] for m in g["members"])


def test_still_drops_a_red_card_player_from_existing_groups(squad):
    by_name = {p.name: p.uid for p in squad.players}
    current = [[by_name["Dario Kesh"], by_name["Theo Marin"], by_name["Ade Bello"]]]
    report = build_report(_with_groups(squad, current))
    placed = {m["name"] for g in report["groups"] for m in g["members"]}
    assert "Dario Kesh" not in placed
    assert not any(g["already"] for g in report["groups"])


def test_keeps_an_existing_group_whose_mentor_is_nearly_the_best(squad):
    by_name = {p.name: p.uid for p in squad.players}
    # Leo Brandt (16.4) is close to Marco Vell (17.4): not worth reshuffling for
    current = [[by_name["Leo Brandt"], by_name["Theo Marin"], by_name["Matt Ilic"]]]
    report = build_report(_with_groups(squad, current))
    assert [g["already"] for g in report["groups"]].count(True) == 1


def test_still_suggests_a_switch_when_it_is_clearly_better(squad):
    by_name = {p.name: p.uid for p in squad.players}
    # Tomas Arnd (15.7) while Marco Vell (17.4) is free: a big enough upgrade to suggest
    current = [[by_name["Tomas Arnd"], by_name["Theo Marin"], by_name["Matt Ilic"]]]
    report = build_report(_with_groups(squad, current))
    theo = next(g for g in report["groups"] if any(m["name"] == "Theo Marin" for m in g["members"]))
    assert any(m["name"] == "Marco Vell" for m in theo["members"])
