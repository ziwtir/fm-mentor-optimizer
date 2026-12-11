import itertools
import random

import pytest
from conftest import make_player

from fm_mentor_opt.audit import AuditConfig, audit_squad
from fm_mentor_opt.models import MentoringGroup, Squad
from fm_mentor_opt.report import build_report
from fm_mentor_opt.solver import group_value, keep_value, score_existing, solve
from fm_mentor_opt.traits import blocked_count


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
    # Ivo Pelc (14.8) while Marco Vell (17.4) is free: a big enough upgrade to suggest. (Tomas
    # Arnd, 15.7, used to be the example, but the fuller search finds the rest of the plan works
    # nearly as well around him: switching gains 1.6 of 37.4, under the 2.0 for leaving two
    # youngsters where they are, so his group is now kept.)
    current = [[by_name["Ivo Pelc"], by_name["Theo Marin"], by_name["Matt Ilic"]]]
    report = build_report(_with_groups(squad, current))
    theo = next(g for g in report["groups"] if any(m["name"] == "Theo Marin" for m in g["members"]))
    assert any(m["name"] == "Marco Vell" for m in theo["members"])


# ---------------------------------------------------------------- following the plan


def _plan_key(r):
    return sorted(sorted(m["uid"] for m in g["members"]) for g in r["groups"])


def test_the_keep_bonus_is_only_for_a_group_kept_exactly(squad, report):
    by_name = {p.name: p.uid for p in squad.players}
    lookup = report.by_uid()
    group = [lookup[by_name[n]] for n in ("Marco Vell", "Theo Marin", "Matt Ilic")]
    value = keep_value(report, [[a.uid for a in group]], 1.0)
    youngsters = sum(a.mentee_priority > 0 for a in group)
    assert value(group) == pytest.approx(group_value(group) + youngsters)
    # The same mentor and youngster with a different third player is a change in FM, and the
    # group the plan says to break up is gone once you do: no bonus that vanishes mid-way.
    changed = [group[0], group[1], lookup[by_name["Noah Gray"]]]
    assert value(changed) == pytest.approx(group_value(changed))


def test_following_the_plan_one_group_at_a_time_never_changes_it(squad):
    by_name = {p.name: p.uid for p in squad.players}
    start = [
        [by_name[n] for n in ("Leo Brandt", "Theo Marin", "Ade Bello")],
        [by_name[n] for n in ("Tomas Arnd", "Emil Kron", "Sami Toure")],
        [by_name[n] for n in ("Simon Ruel", "Noah Gray", "Jonas Feld")],
    ]
    first = build_report(_with_groups(squad, start))
    kept = [g for g in start if any(set(g) == set(uids_) for uids_ in _plan_key(first))]
    new = [sorted(m["uid"] for m in g["members"]) for g in first["groups"] if not g["already"]]
    assert new, "this setup needs changes, so there's something to follow"
    for done in range(len(new) + 1):
        for order in itertools.permutations(range(len(new)), done):
            later = build_report(_with_groups(squad, kept + [new[i] for i in order]))
            assert _plan_key(later) == _plan_key(first), f"plan changed after setting up {order}"
            if done == len(new):
                assert all(g["already"] for g in later["groups"])


def _small_squad(seed: int) -> Squad:
    rng = random.Random(seed)
    players = [
        make_player(
            i + 1,
            rng.randint(24, 33),
            rng.randint(11, 19),
            leadership=rng.randint(5, 20),
            years_at_club=round(rng.uniform(0, 8), 1),
        )
        for i in range(rng.randint(2, 4))
    ]
    players += [
        make_player(100 + i, rng.randint(16, 21), rng.randint(5, 16))
        for i in range(rng.randint(3, 6))
    ]
    return Squad(club_name="X", players=players)


def _best_possible(report) -> float:
    """Every way to split the squad into groups of three, by brute force (small squads only)."""
    mentors = report.with_role("mentor")
    mentees = [a for a in report.with_role("mentee") if a.mentee_priority > 0]
    triples = [[m, a, b] for m in mentors for a, b in itertools.combinations(mentees, 2)]
    triples += [[m, n, y] for m, n in itertools.combinations(mentors, 2) for y in mentees]
    triples = [t for t in triples if blocked_count(t) == 0]  # the rule the solver obeys
    scored = [(group_value(t), frozenset(a.uid for a in t)) for t in triples]
    scored = [s for s in scored if s[0] > 1e-9]
    best = 0.0

    def pick(i: int, used: frozenset[int], total: float) -> None:
        nonlocal best
        best = max(best, total)
        for j in range(i, len(scored)):
            v, members = scored[j]
            if not members & used:
                pick(j + 1, used | members, total + v)

    pick(0, frozenset(), 0.0)
    return best


# Squads where the solver used to settle for a worse plan: it never tried a spare mentor in a
# youngster's place, and never started from the best groups of three.
@pytest.mark.parametrize("seed", [12, 34, 68, 70, 76, 86, 100, 101, 112, 118])
def test_finds_the_best_plan_on_small_squads(seed):
    report = audit_squad(_small_squad(seed))
    plan = solve(report)
    assert sum(group_value(g) for g in plan.groups) == pytest.approx(_best_possible(report))


def _trap_squad() -> Squad:
    """Y (uid 100) gains most from mentor 1 by personality, but his Determination is far higher."""
    return Squad(
        club_name="X",
        players=[
            make_player(1, 28, 16, determination=11, leadership=20, years_at_club=8.0),
            make_player(100, 17, 6, determination=17),
            make_player(101, 17, 10),
            make_player(102, 17, 10),
        ],
    )


def test_never_places_a_youngster_far_above_his_group_on_determination():
    report = audit_squad(_trap_squad())
    by = report.by_uid()
    # the trap is real: by personality alone, Y belongs in the group
    assert group_value([by[1], by[100], by[101]]) > group_value([by[1], by[101], by[102]])
    assert all(100 not in g for g in uids(solve(report)))


def test_a_set_up_group_that_breaks_the_rule_is_not_kept():
    report = audit_squad(_trap_squad())
    assert all(100 not in g for g in uids(solve(report, current=[[1, 100, 101]])))


def _varied_squad(seed: int) -> Squad:
    """A small squad whose Professionalism, Determination and Ambition vary player by player."""
    rng = random.Random(seed)
    players = []
    for p in _small_squad(seed).players:
        pers = p.personality.model_copy(
            update={"professionalism": rng.randint(5, 19), "ambition": rng.randint(5, 19)}
        )
        players.append(
            p.model_copy(update={"personality": pers, "determination": rng.randint(5, 19)})
        )
    return Squad(club_name="X", players=players)


@pytest.mark.parametrize("seed", range(60))
def test_no_plan_ever_breaks_the_rule(seed):
    plan = solve(audit_squad(_varied_squad(seed)))
    assert all(blocked_count(g) == 0 for g in plan.groups)


def _mentor(uid: int, quality: int):
    return make_player(uid, 28, quality, leadership=20, years_at_club=8.0)


def _twin_squad() -> Squad:
    return Squad(
        club_name="X",
        players=[_mentor(1, 16), _mentor(2, 16)]
        + [make_player(u, 17, 10) for u in range(100, 104)],
    )


def _star_squad() -> Squad:
    return Squad(
        club_name="X",
        players=[
            _mentor(1, 19),
            _mentor(2, 13),
            make_player(100, 17, 10),
            make_player(101, 17, 10),
        ],
    )


def _aged_squad() -> Squad:
    return Squad(
        club_name="X",
        players=[_mentor(1, 16), make_player(100, 21, 10)]
        + [make_player(u, 17, 10) for u in (101, 102)],
    )


def test_a_remembered_plan_wins_a_close_call():
    report = audit_squad(_twin_squad())
    fresh = [sorted(g) for g in uids(solve(report))]
    a, b = fresh  # e.g. [1, 100, 101], [2, 102, 103]
    other = [[a[0], a[1], b[1]], [b[0], a[2], b[2]]]  # swap one youngster between them
    kept = solve(report, remembered=other)
    assert {frozenset(g) for g in uids(kept)} == {frozenset(g) for g in other}


def test_a_remembered_plan_gives_way_to_a_clearly_better_one():
    plan = solve(audit_squad(_star_squad()), remembered=[[2, 100, 101]])
    assert any(1 in g for g in uids(plan))


def test_a_remembered_player_who_is_now_too_old_is_not_placed():
    report = audit_squad(_aged_squad(), AuditConfig(max_mentee_age=20))
    assert all(100 not in g for g in uids(solve(report, remembered=[[1, 100, 101]])))


# Squads where the trait rule kept a youngster from one mentor but not another, and the search
# never handed a group to the spare mentor to build a new group around the one it freed.
@pytest.mark.parametrize("seed", [150, 159])
def test_finds_the_best_legal_plan_when_traits_vary(seed):
    report = audit_squad(_varied_squad(seed))
    plan = solve(report)
    assert sum(group_value(g) for g in plan.groups) == pytest.approx(_best_possible(report))


def test_rarely_misses_the_best_legal_plan():
    """Local search isn't exhaustive, but the trait rule mustn't make it much worse."""
    misses = 0
    for seed in range(300):
        report = audit_squad(_varied_squad(seed))
        got = sum(group_value(g) for g in solve(report).groups)
        misses += got < _best_possible(report) - 1e-6
    assert misses <= 5


def test_the_trait_rule_is_worked_out_once_per_group(squad, monkeypatch):
    """The market runs dozens of solves per search, so the rule must stay cheap."""
    import fm_mentor_opt.traits as traits

    calls = 0
    real = traits.trait_value

    def counting(p, trait):
        nonlocal calls
        calls += 1
        return real(p, trait)

    monkeypatch.setattr(traits, "trait_value", counting)
    solve(audit_squad(squad))
    assert calls < 20_000


def test_a_remembered_group_that_now_breaks_the_rule_is_not_kept():
    report = audit_squad(_trap_squad())
    assert all(100 not in g for g in uids(solve(report, remembered=[[1, 100, 101]])))
