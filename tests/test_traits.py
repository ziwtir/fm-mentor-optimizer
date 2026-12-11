"""A youngster well above his group on a key trait may see it slip, and the app says so."""

import pytest
from conftest import make_player

from fm_mentor_opt.audit import PlayerAudit
from fm_mentor_opt.traits import (
    TraitRisk,
    blocked_count,
    risk_text,
    trait_level,
    trait_risks,
    trait_value,
)


def member(uid, *, mentor=False, influence=0.1, personality=True, **traits):
    p = make_player(uid, 28 if mentor else 17, 12)
    pers = p.personality.model_copy(
        update={k: v for k, v in traits.items() if k != "determination"}
    )
    p = p.model_copy(
        update={
            "personality": pers if personality else None,
            "determination": traits.get("determination", 12),
        }
    )
    return PlayerAudit(
        player=p,
        quality=12.0,
        influence=influence,
        mentee_priority=0.0 if mentor else 0.8,
        role="mentor" if mentor else "mentee",
    )


def test_level_is_weighted_by_influence_squared():
    g = [member(1, mentor=True, influence=0.8, ambition=16), member(2, influence=0.2, ambition=8)]
    assert trait_level(g, "ambition") == pytest.approx((0.64 * 16 + 0.04 * 8) / 0.68)


def test_a_youngster_well_above_his_group_on_ambition_gets_a_warning():
    g = [member(1, mentor=True, influence=0.8, ambition=14), member(2, ambition=18)]
    assert trait_risks(g) == [TraitRisk(2, "P2", "ambition", 18, 14)]
    assert (
        risk_text(trait_risks(g)[0])
        == "P2's Ambition (18) is well above his group's (14), so it may slip."
    )
    assert blocked_count(g) == 0


def test_one_above_is_not_a_warning():
    g = [member(1, mentor=True, influence=0.8, ambition=14), member(2, ambition=15)]
    assert trait_risks(g) == []


def test_pressure_is_not_watched():
    assert trait_risks([member(1, mentor=True, influence=0.8), member(2, pressure=19)]) == []


def test_mentors_never_get_warnings():
    g = [member(1, mentor=True, influence=0.8), member(3, mentor=True, influence=0.5, ambition=19)]
    assert trait_risks(g) == []


def test_determination_far_above_the_group_blocks():
    g = [member(1, mentor=True, influence=0.8, determination=12), member(2, determination=17)]
    assert [r.trait for r in trait_risks(g)] == ["determination"]
    assert blocked_count(g) == 1


def test_unknown_personality_checks_determination_only():
    y = member(2, personality=False, determination=17)
    assert trait_value(y.player, "ambition") is None
    risks = trait_risks([member(1, mentor=True, influence=0.8), y])
    assert [r.trait for r in risks] == ["determination"]


def test_an_unreadable_mentor_gives_no_level():
    g = [
        member(1, mentor=True, influence=0.8, personality=False),
        member(2, professionalism=16),
        member(3, professionalism=10),
    ]
    assert trait_level(g, "professionalism") is None
    assert trait_risks(g) == []  # Determination is known for all, and level with the mentor's
