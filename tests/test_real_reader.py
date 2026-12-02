"""The app against the real save reader, on synthetic saves fmsave's own tests build.

Everything else in this folder fakes fmsave. These tests catch the other kind of bug: a save
reader update renaming or reshaping something the app reads (a club's id field, where the
in-game date lives, a reader that now raises). See tests/data/README.md for the saves.
"""

import json
import shutil
import threading
import warnings
from datetime import date
from pathlib import Path

import pytest

fmsave = pytest.importorskip("fmsave", minversion="0.17")

from fm_mentor_opt.adapter import (  # noqa: E402
    NoManagedClub,
    dump_debug,
    list_clubs,
    load_market,
    load_save,
    search_clubs,
)
from fm_mentor_opt.market import search_market  # noqa: E402
from fm_mentor_opt.report import build_report, plan_text  # noqa: E402
from fm_mentor_opt.web import create_server  # noqa: E402

DATA = Path(__file__).parent / "data"


@pytest.fixture
def career(tmp_path) -> Path:
    """A fresh .fm copy per test, like the app's read-a-copy."""
    copy = tmp_path / "career.fm"
    shutil.copyfile(DATA / "synthetic-career.fmtest", copy)
    return copy


@pytest.fixture
def between_jobs(tmp_path) -> Path:
    copy = tmp_path / "between jobs.fm"
    shutil.copyfile(DATA / "synthetic-between-jobs.fmtest", copy)
    return copy


def load(path, **kw):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # the synthetic save is an FM26 build
        return load_save(path, **kw)


def test_reads_the_managed_club_squad_and_groups(career):
    squad = load(career)
    assert (squad.club_name, squad.club_uid) == ("Northbridge FC", 5001)
    assert not squad.club_guessed
    assert [p.name for p in squad.players] == ["Sam Sample"]
    sam = squad.players[0]
    assert sam.personality is not None  # the hidden attributes the whole plan rests on
    assert 1 <= sam.determination <= 20 and sam.age == 27
    # Group 2's only member is unreadable in the save: dropped, not a crash.
    assert [(g.number, g.member_uids) for g in squad.mentoring_groups] == [
        (1, [900003, 900001]),
        (2, []),
    ]


def test_reads_the_saves_own_date_and_build(career):
    squad = load(career)
    assert squad.game_date == date(2031, 3, 1)  # SaveInfo.game_date, not an estimate
    assert squad.fm_build == "26.3.2+2329565"
    assert squad.players[0].years_at_club == pytest.approx(2.0, abs=0.01)


def test_reads_this_seasons_game_time(career):
    sam = load(career).players[0]
    assert sam.game_time is not None
    assert (sam.game_time.starts, sam.game_time.sub_apps, sam.game_time.minutes) == (0, 1, 45)
    assert sam.morale is None  # this build has no morale field
    assert sam.promised_game_time is None  # promises aren't readable on this build


def test_report_and_plan_text_work_end_to_end(career):
    report = build_report(load(career))
    json.dumps(report)  # everything the page gets must be plain JSON
    assert report["counts"]["players"] == 1
    assert report["about"]["fmsave"] == fmsave.__version__
    assert report["about"]["fm_build"] == "26.3.2+2329565"
    assert "Mentoring plan for Northbridge FC" in plan_text(report)


def test_market_reads_other_clubs_and_the_budget(career):
    squad = load(career)
    market = load_market(career, squad.club_uid, 18, 34)
    assert market.searched >= 1
    assert market.transfer_budget is not None and market.wage_room is not None
    assert all(c.player.uid not in {p.uid for p in squad.players} for c in market.candidates)
    search_market(squad, market)  # runs on real candidates without raising


def test_club_search_finds_clubs_by_name(career):
    clubs = list_clubs(career)
    assert {"uid": 5001, "name": "Northbridge FC", "players": 1} in clubs
    found = search_clubs(clubs, "northbridge")
    assert [c["uid"] for c in found] == [5001]


def test_a_picked_club_is_read_without_asking_the_save(career):
    squad = load(career, club_uid=5002)
    assert squad.club_name == "Southport Example"
    assert any("the club you picked" in n for n in squad.notes)


def test_debug_dump(career):
    dump = dump_debug(career)
    assert dump["club_uid"] == 5001 and dump["club_found_by"] == "managed"
    json.dumps(dump, default=str)


def test_manager_between_jobs_is_a_clear_message(between_jobs):
    with pytest.raises(NoManagedClub) as caught:
        load(between_jobs)
    assert "between jobs" in str(caught.value)


def disputed(monkeypatch, contract=5001, summary=5201835):
    """The v0.3.0 report, with this save's club: an online save whose manager's contract and
    save summary name different clubs. fmsave then raises for its managed club and for what
    it reads through it, mentoring groups included, even once the user has picked a club."""
    import fmsave._save as reader

    def refuse(*args, **kwargs):
        raise fmsave.ReaderCheckError(
            "save.fm: section 'humans': the first human manager's contract names club uid "
            f"{contract}, but the save summary links the manager to club uid {summary}, so the "
            "save layout differs from what fmsave expects. Please report it at "
            "https://github.com/rhiever/fmsave/issues"
        )

    monkeypatch.setattr(reader, "resolve_managed_clubs", refuse)


def test_online_save_dispute_still_opens(career, monkeypatch):
    disputed(monkeypatch)
    squad = load(career)
    assert (squad.club_uid, squad.club_name) == (5001, "Northbridge FC") and squad.club_guessed
    assert [p.name for p in squad.players] == ["Sam Sample"]
    assert not squad.groups_read and squad.mentoring_groups == []
    assert plan_text(build_report(squad))  # the plan works without the current groups
    market = load_market(career, 5001, 18, 40)
    assert (market.transfer_budget, market.wage_room) == (None, None)  # typed in instead


def test_online_save_dispute_with_two_squads_opens_once_picked(career, monkeypatch):
    # The other named club has a squad too, so the app asks, and the pick must then open.
    disputed(monkeypatch, summary=5002)
    with pytest.raises(NoManagedClub):
        load(career)
    squad = load(career, club_uid=5001)
    assert squad.club_name == "Northbridge FC" and not squad.groups_read
    dump = dump_debug(career, club_uid=5001)
    assert dump["mentoring_groups"] == [] and "5002" in dump["mentoring_groups_problem"]


def test_groups_are_read_when_the_club_is_confirmed(career):
    assert load(career).groups_read


def test_the_app_opens_it(tmp_path, career):
    from test_web import call

    server, _ = create_server(0, history_dir=tmp_path / "data" / "history")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        status, body = call(base + "/api/open", {"path": str(career)})
        report = json.loads(body)
        assert status == 200, report
        assert report["club"] == "Northbridge FC" and report["plan_text"]
        status, body = call(base + "/api/market", {})
        assert status == 200, body
    finally:
        server.shutdown()
        server.server_close()
