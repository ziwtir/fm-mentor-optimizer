"""Game time, morale, promises and the save's own date: extras the plan never depends on.

Each reader has to give nothing, never an error, when a save or build lacks the data.
"""

import json
import sys
import types
from datetime import date, datetime
from types import SimpleNamespace as NS

import pytest
from conftest import FakeSave, FakeTable
from test_load_save import fake_player

from fm_mentor_opt.adapter import (
    _morale,
    _save_date,
    load_json,
    load_save,
    read_game_time,
    read_playing_time_promises,
)
from fm_mentor_opt.models import GameTime, Squad

CLUB, FIRST, U21 = 7, 70, 71


def row(uid, kind="overall", team=FIRST, club=CLUB, starts=0, subs=0, minutes=0, rating=None):
    return NS(
        player_uid=uid,
        kind=NS(value=kind),  # fmsave's SeasonStatsKind is a StrEnum
        team_id=team,
        club_uid=club,
        starts=starts,
        substitute_appearances=subs,
        minutes=minutes,
        average_rating=rating,
    )


class StatsSave:
    def __init__(self, rows=(), promises=(), error=None):
        self._rows, self._promises, self._error = list(rows), list(promises), error

    def player_season_stats(self):
        if self._error:
            raise self._error
        return FakeTable(self._rows)

    def player_promises(self):
        if self._error:
            raise self._error
        return FakeTable(self._promises)


# ---------------------------------------------------------------- game time


def test_overall_row_is_the_season_total():
    rows = [
        row(1, "league", starts=10, minutes=900),
        row(1, "cup", starts=2, minutes=180),
        row(1, "overall", starts=12, subs=3, minutes=1180, rating=7.04),
    ]
    assert read_game_time(StatsSave(rows), CLUB, FIRST) == {
        1: GameTime(starts=12, sub_apps=3, minutes=1180, rating=7.04)
    }


def test_without_an_overall_row_competitions_are_added_up():
    rows = [
        row(1, "league", starts=5, subs=1, minutes=470),
        row(1, "cup", starts=1, minutes=90),
        row(1, "continental", subs=2, minutes=30),
        row(1, "non_competitive", starts=3, minutes=270),  # friendlies don't count
        row(1, "international", starts=4, minutes=360),  # nor do caps
    ]
    gt = read_game_time(StatsSave(rows), CLUB, FIRST)[1]
    assert (gt.starts, gt.sub_apps, gt.minutes, gt.rating) == (6, 3, 590, None)


def test_other_teams_at_the_club_count_separately_and_other_clubs_not_at_all():
    rows = [
        row(1, minutes=200, starts=2),
        row(1, team=U21, minutes=900, starts=10),
        row(1, team=99, club=8, minutes=500, starts=6),  # on loan elsewhere earlier
        row(2, team=U21, minutes=1300),
    ]
    out = read_game_time(StatsSave(rows), CLUB, FIRST)
    assert out[1] == GameTime(starts=2, minutes=200, other_minutes=900)
    assert out[2] == GameTime(other_minutes=1300)


def test_unknown_first_team_puts_everything_in_other_minutes():
    out = read_game_time(StatsSave([row(1, minutes=300)]), CLUB, None)
    assert out[1] == GameTime(other_minutes=300)


def test_bad_rows_and_failing_readers_give_nothing():
    rows = [row(None, minutes=90), row(1, kind="calendar_year_overall", minutes=900)]
    assert read_game_time(StatsSave(rows), CLUB, FIRST) == {}
    unsupported = StatsSave(error=RuntimeError("no supported layout"))
    assert read_game_time(unsupported, CLUB, FIRST) == {}
    assert read_game_time(object(), CLUB, FIRST) == {}  # an fmsave without the reader


# ---------------------------------------------------------------- promises and morale


def promise(uid, raw=1, label="PLAYING_TIME", club=CLUB, deadline=date(2033, 3, 31)):
    return NS(
        player_uid=uid,
        club_uid=club,
        kind=NS(raw=raw, label=NS(name=label)),
        deadline=deadline,
    )


def test_only_playing_time_promises_at_your_club():
    rows = [
        promise(1),
        promise(2, raw=208, label="PREFERRED_POSITION_AND_ROLE"),
        promise(3, club=8),
        promise(None),
        promise(4, raw=1, label="UNKNOWN", deadline=datetime(2033, 1, 1, 12)),
        promise(5, deadline=None),
    ]
    assert read_playing_time_promises(StatsSave(promises=rows), CLUB) == {
        1: date(2033, 3, 31),
        4: date(2033, 1, 1),
        5: None,
    }
    assert read_playing_time_promises(StatsSave(error=ValueError("x")), CLUB) == {}


@pytest.mark.parametrize(
    ("value", "expected"),
    [("very_good", "very_good"), ("unknown", None), (None, None), ("", None), (14, None)],
)
def test_morale_only_keeps_verified_labels(value, expected):
    assert _morale(NS(morale=value)) == expected
    assert _morale(NS()) is None


# ---------------------------------------------------------------- the save's own date


def test_save_date_comes_from_save_info():
    assert _save_date(NS(info=NS(game_date=date(2031, 3, 1)))) == date(2031, 3, 1)
    assert _save_date(NS(info=lambda: NS(game_date=datetime(2031, 3, 1, 9)))) == date(2031, 3, 1)
    assert _save_date(NS(info=None, game_date=date(2030, 1, 2))) == date(2030, 1, 2)

    def broken():
        raise RuntimeError("no summary")

    assert _save_date(NS(info=broken, current_date=broken)) is None
    assert _save_date(NS()) is None


# ---------------------------------------------------------------- through load_save


class FullSave(FakeSave):
    def __init__(self, players, groups, stats=(), promises=(), info=None):
        super().__init__(players, groups, [NS(club_uid=7, club_name="Test United")])
        self._stats, self._promised, self.info = list(stats), list(promises), info

    def player_season_stats(self):
        return FakeTable(self._stats)

    def player_promises(self):
        return FakeTable(self._promised)


def install(monkeypatch, save):
    mod = types.ModuleType("fmsave")
    mod.open = lambda path: save
    monkeypatch.setitem(sys.modules, "fmsave", mod)


def squad_players():
    born, kid = date(1996, 2, 1), date(2014, 3, 1)
    vet = fake_player(1, "Vet", 31, born, "mc")
    vet.morale = "good"
    young = fake_player(2, "Kid", 17, kid, "stc", personality=9)
    young.morale = "unknown"
    bench = fake_player(3, "Bench", 25, born, "dc")
    youth = fake_player(4, "Youth", 17, kid, "mc", team_id=71, ability=60)
    return [vet, young, bench, youth]


def test_load_save_attaches_game_time_morale_and_promises(monkeypatch):
    stats = [
        row(1, team=70, starts=20, minutes=1800, rating=7.1),
        row(2, team=70, subs=4, minutes=95),
        row(4, team=71, starts=15, minutes=1350),
    ]
    info = NS(game_date=date(2033, 1, 10), build="27.1.1+2412345")
    install(monkeypatch, FullSave(squad_players(), [], stats, [promise(2)], info))
    squad = load_save("career.fm")
    by_name = {p.name: p for p in squad.players + squad.prospects}
    assert by_name["Vet"].game_time == GameTime(starts=20, minutes=1800, rating=7.1)
    assert by_name["Kid"].game_time == GameTime(sub_apps=4, minutes=95)
    assert by_name["Bench"].game_time == GameTime()  # in the stats, no games: 0, not unknown
    assert by_name["Youth"].game_time == GameTime(other_minutes=1350)
    assert by_name["Vet"].morale == "good" and by_name["Kid"].morale is None
    assert by_name["Kid"].promised_game_time == date(2033, 3, 31)
    assert squad.game_date == date(2033, 1, 10) and squad.fm_build == "27.1.1+2412345"


def test_load_save_without_the_new_readers_still_works(fake_fmsave):
    fake_fmsave(squad_players(), [])  # the plain fake has neither reader nor info
    squad = load_save("career.fm")
    assert {p.name for p in squad.players} == {"Vet", "Kid", "Bench"}
    assert all(p.game_time is None for p in squad.players)  # unknown, not zero
    assert squad.fm_build is None


def test_sample_squad_and_old_json_squads_load(tmp_path):
    from importlib import resources

    demo = load_json(str(resources.files("fm_mentor_opt").joinpath("data/demo_squad.json")))
    assert all(p.game_time is not None for p in demo.players)
    old = {"club_name": "Old", "players": [{"uid": 1, "name": "A", "age": 30,
           "current_ability": 120, "determination": 15}]}  # fmt: skip
    path = tmp_path / "old.json"
    path.write_text(json.dumps(old))
    squad = load_json(str(path))
    assert squad.players[0].game_time is None and squad.players[0].morale is None
    Squad.model_validate_json(demo.model_dump_json())  # round-trips
