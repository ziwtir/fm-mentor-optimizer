"""Players out on loan and every promise you made: read in the season extras, never required.

Like the other season extras, each reader gives nothing, never an error, when a save or build
lacks the data. Synthetic records only.
"""

from datetime import date, datetime
from types import SimpleNamespace as NS

from conftest import FakeTable, make_player

from fm_mentor_opt.adapter import read_game_time, read_loans, read_promises, with_season_extras
from fm_mentor_opt.models import Promise, Squad
from fm_mentor_opt.report import build_report

CLUB, FIRST = 7, 70


def stats(uid, club, minutes, starts=0, subs=0, rating=None, kind="overall", team=900):
    return NS(player_uid=uid, kind=NS(value=kind), team_id=team, club_uid=club, starts=starts,
              substitute_appearances=subs, minutes=minutes, average_rating=rating)  # fmt: skip


def loanee(uid, name, club_uid, club_name, parent=CLUB, age=18, potential=150):
    return NS(uid=uid, name=name, common_name=None, age=age, on_loan=True,
              loan_parent_club_uid=parent, club_uid=club_uid, club_name=club_name,
              loan_start=date(2032, 9, 1),
              loan_end=date(2033, 6, 30), ability=NS(current=90, potential=potential))  # fmt: skip


def promise(uid, raw, label, made=date(2033, 1, 5), due=date(2033, 4, 23), club=CLUB):
    return NS(club_uid=club, player_uid=uid, kind=NS(raw=raw, label=NS(name=label)),
              made_on=made, deadline=due, position=None, role=None)  # fmt: skip


class LoanSave:
    def __init__(self, players=(), rows=(), promises=(), error=None):
        self._p, self._rows, self._promises, self._error = (
            list(players),
            list(rows),
            list(promises),
            error,
        )

    def players(self):
        if self._error:
            raise self._error
        return FakeTable(self._p)

    def player_season_stats(self):
        if self._error:
            raise self._error
        return FakeTable(self._rows)

    def player_promises(self):
        if self._error:
            raise self._error
        return FakeTable(self._promises)


def test_loans_come_with_minutes_at_the_loan_club():
    players = [
        loanee(11, "Segovia", 501, "Bristol City"),
        loanee(12, "Skipper", 502, "Swansea City", potential=None),
        loanee(13, "Someone else's", 503, "Elsewhere", parent=99),
    ]
    rows = [
        stats(11, 501, 120, starts=1, subs=0, rating=6.4),
        stats(11, 777, 900),  # a row at another club (before the loan): not his loan minutes
        stats(12, 502, 60, kind="league"),
        stats(12, 502, 120, kind="cup"),  # no overall row: league and cup add up
    ]
    save = LoanSave(players, rows)
    loans = read_loans(save, CLUB, rows)
    assert [(x.uid, x.club, x.minutes, x.starts) for x in loans] == [
        (11, "Bristol City", 120, 1),
        (12, "Swansea City", 180, 0),
    ]
    assert loans[0].rating == 6.4 and loans[0].potential == 150 and loans[1].potential is None
    assert loans[0].start == date(2032, 9, 1) and loans[0].end == date(2033, 6, 30)


def test_a_loanee_with_no_rows_has_played_nothing():
    loans = read_loans(LoanSave([loanee(11, "Gilfedder", 501, "Yeovil Town")]), CLUB, [])
    assert loans[0].minutes == 0 and loans[0].starts == 0


def test_no_loans_or_promises_reads_empty():
    broken = LoanSave(error=ValueError("unsupported build"))
    assert read_loans(broken, CLUB, []) == []
    assert read_promises(broken, CLUB) == []
    assert read_loans(LoanSave(), CLUB, []) == []


def test_unnamed_promise_kind_is_kept_raw():
    rows = [
        promise(1, 1, "PLAYING_TIME"),
        promise(2, 208, "PREFERRED_POSITION_AND_ROLE"),
        promise(3, 220, "UNKNOWN", made=datetime(2033, 1, 11, 9)),
        promise(4, 1, "PLAYING_TIME", club=8),  # another club's
        promise(None, 1, "PLAYING_TIME"),  # no player to show it for
    ]
    got = read_promises(LoanSave(promises=rows), CLUB)
    assert [(p.uid, p.kind, p.kind_code) for p in got] == [
        (1, "playing_time", 1),
        (2, "position_and_role", 208),
        (3, "unnamed", 220),
    ]
    assert got[2].made_on == date(2033, 1, 11) and got[2].deadline == date(2033, 4, 23)


def test_playing_time_promise_still_feeds_the_plan():
    squad = Squad(
        club_name="Test", club_uid=CLUB, team_id=FIRST, players=[make_player(1, 17, name="Kid")]
    )
    save = LoanSave(promises=[promise(1, 1, "PLAYING_TIME")])
    out = with_season_extras(save, squad)
    assert out.players[0].promised_game_time == date(2033, 4, 23)
    assert [p.kind for p in out.promises] == ["playing_time"]


def test_game_time_reads_the_rows_it_is_given():
    rows = [stats(1, CLUB, 900, starts=10, team=FIRST)]
    assert read_game_time(LoanSave(error=ValueError("x")), CLUB, FIRST, rows=rows)[1].minutes == 900


def test_report_names_each_promise():
    squad = Squad(
        club_name="Test",
        players=[make_player(1, 21, name="Darby"), make_player(2, 31, name="Vell")],
        promises=[
            Promise(uid=1, kind="unnamed", kind_code=220, made_on=date(2033, 1, 5),
                    deadline=date(2033, 4, 23)),
            Promise(uid=99, kind="playing_time", kind_code=1, made_on=None, deadline=None),
        ],
    )  # fmt: skip
    r = build_report(squad)
    assert [(p["uid"], p["name"]) for p in r["promises"]] == [(1, "Darby"), (99, None)]
    assert r["loans"] == []


def test_report_squad_carries_status_and_contract_end():
    kid = make_player(1, 21, name="Prieto", squad_status="important_player",
                      contract_end=date(2033, 6, 30))  # fmt: skip
    entry = next(
        p for p in build_report(Squad(club_name="T", players=[kid]))["squad"] if p["uid"] == 1
    )
    assert entry["squad_status"] == "important_player" and entry["contract_end"] == "2033-06-30"
