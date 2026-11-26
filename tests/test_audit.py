from conftest import make_player

from fm_mentor_opt.audit import (
    AuditConfig,
    audit_squad,
    influence_scores,
    personality_quality,
    status_weight,
)
from fm_mentor_opt.models import Squad


def roles(report):
    return {a.player.name: a.role for a in report.players}


def test_toxic_veterans_are_flagged(report):
    r = roles(report)
    assert r["Dario Kesh"] == "flagged"
    assert r["Yusuf Amri"] == "flagged"
    assert r["Rafa Ondo"] == "flagged"


def test_good_veterans_are_mentors(report):
    r = roles(report)
    for name in ("Marco Vell", "Leo Brandt", "Tomas Arnd"):
        assert r[name] == "mentor"


def test_young_players_are_mentees_even_with_bad_personality(report):
    r = roles(report)
    assert r["Theo Marin"] == "mentee"
    assert r["Luca Penn"] == "mentee"  # bad personality, but young: he needs mentoring most


def test_mentee_age_limit_is_configurable(squad):
    report = audit_squad(squad, AuditConfig(max_mentee_age=18))
    r = roles(report)
    assert r["Ade Bello"] == "mentee"  # 18
    assert r["Jonas Feld"] != "mentee"  # 19


def test_quality_falls_back_to_determination_without_personality():
    p = make_player(1, 25, quality=14, personality=None, determination=9)
    assert personality_quality(p, AuditConfig()) == 9.0


def test_controversy_lowers_quality():
    calm = make_player(1, 28, quality=15)
    stirrer = calm.model_copy(
        update={"personality": calm.personality.model_copy(update={"controversy": 20})}
    )
    cfg = AuditConfig()
    assert personality_quality(stirrer, cfg) < personality_quality(calm, cfg)


def test_older_key_player_is_more_influential():
    vet = make_player(1, 32, squad_status="key_player", reputation=9000)
    kid = make_player(2, 18, squad_status="youngster", reputation=100)
    vet_score, kid_score = influence_scores([vet, kid])
    assert vet_score > kid_score


def test_status_weight_handles_unknown_labels():
    assert status_weight(None) == 0.5
    assert status_weight("something_new_in_fm28") == 0.5
    assert status_weight("key_player") == 1.0


def test_older_players_have_zero_mentee_priority(report):
    for a in report.players:
        if a.player.age > report.config.max_mentee_age:
            assert a.mentee_priority == 0


def test_empty_squad_does_not_crash():
    report = audit_squad(Squad(club_name="Empty", players=[]))
    assert report.players == []
