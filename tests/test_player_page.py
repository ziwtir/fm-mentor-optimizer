"""The full player page: personality at each check-in, kept per player (board `Player`)."""

from datetime import date, datetime

from conftest import make_player

from fm_mentor_opt.audit import AuditConfig
from fm_mentor_opt.history import CheckIn, history_points
from fm_mentor_opt.models import Squad


def check(day, players):
    squad = Squad(club_name="T", players=players, game_date=date.fromisoformat(day))
    return CheckIn(id=day, taken_at=datetime(2026, 12, 1), source="c.fm", squad=squad)


def test_history_points_per_player():
    a = check("2033-01-05", [make_player(1, 18, 10), make_player(2, 30, 15)])
    b = check("2033-03-05", [make_player(1, 18, 11)])
    assert history_points([a, b], AuditConfig()) == {
        "1": [["2033-01-05", 10.0], ["2033-03-05", 11.0]],
        "2": [["2033-01-05", 15.0]],
    }


def test_history_points_skip_undated_and_unknown_personality():
    undated = CheckIn(id="t1", taken_at=datetime(2026, 12, 1), source="c.fm",
                      squad=Squad(club_name="T", players=[make_player(1, 18, 10)]))  # fmt: skip
    unknown = check("2033-01-05", [make_player(1, 18, 10, personality=None)])
    assert history_points([undated, unknown], AuditConfig()) == {}
