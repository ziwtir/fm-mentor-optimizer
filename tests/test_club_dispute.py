"""fmsave can refuse to say which club you manage. The app still opens the save.

The real report (FM27 online save with a custom database): fmsave found the manager's contract
at one club and the save summary (the header FM shows on the load screen) pointing at another,
a friend's club, and raised instead of guessing. Players and clubs don't depend on that answer.
Mentoring groups, tactics and training do: fmsave reads them only for the club it confirms,
so they raise the same error, even after the user picks their club. The fake save in conftest
behaves the same way.
"""

import json
import threading
from datetime import date
from types import SimpleNamespace as NS

import pytest
from test_load_save import fake_player
from test_web import call

from fm_mentor_opt.adapter import (
    NoManagedClub,
    disputed_club_uids,
    dump_debug,
    load_market,
    load_save,
)
from fm_mentor_opt.web import create_server

CONTRACT, SUMMARY = 2000183626, 5201835


class ReaderCheckError(Exception):
    """Stands in for fmsave.ReaderCheckError."""


# Word for word what the user saw, minus the app's own prefix.
REPORTED = ReaderCheckError(
    "save.fm: section 'humans': the first human manager's contract names club uid 2000183626, "
    "but the save summary links the manager to club uid 5201835, so the save layout differs "
    "from what fmsave expects. Please report it at https://github.com/rhiever/fmsave/issues"
)
CLUBS = [NS(uid=CONTRACT, name="Created FC"), NS(uid=SUMMARY, name="Original FC")]
BORN, KID = date(1996, 2, 1), date(2010, 3, 1)


def squad_at(club_uid):
    return [
        fake_player(1, "Vet", 31, BORN, "mc", club_uid=club_uid),
        fake_player(2, "Kid", 17, KID, "stc", personality=9, club_uid=club_uid),
    ]


def group_at(club_uid):
    return NS(club_uid=club_uid, label="", group_number=1, member_uids=(1, 2))


def test_reads_the_uids_out_of_the_error():
    assert disputed_club_uids(str(REPORTED)) == [CONTRACT, SUMMARY]
    several = "contract names club uid 4, but the save summary links the manager to club uid 5, 6"
    assert disputed_club_uids(several) == [4, 5, 6]
    assert disputed_club_uids("the save summary links the manager to 2 clubs") == []
    assert disputed_club_uids("") == []


@pytest.mark.parametrize("club", [CONTRACT, SUMMARY])
def test_the_only_named_club_with_a_squad_is_used(fake_fmsave, club):
    other = SUMMARY if club == CONTRACT else CONTRACT
    players = squad_at(club) + [fake_player(9, "Elsewhere", 28, BORN, "dc", club_uid=42)]
    fake_fmsave(players, [group_at(club)], clubs=REPORTED, all_clubs=CLUBS)

    squad = load_save("save.fm")
    assert squad.club_uid == club and squad.club_guessed and other != club
    assert squad.club_name == {CONTRACT: "Created FC", SUMMARY: "Original FC"}[club]
    assert [p.name for p in squad.players] == ["Vet", "Kid"]
    # The groups exist in the save, but the reader won't give them without a confirmed club.
    assert squad.mentoring_groups == [] and not squad.groups_read
    assert any("two different clubs" in n and "Not your club?" in n for n in squad.notes)
    assert any("couldn't read your current mentoring groups" in n for n in squad.notes)


def test_without_mentoring_groups_the_club_with_a_squad_wins(fake_fmsave):
    fake_fmsave(squad_at(SUMMARY), [], clubs=REPORTED, all_clubs=CLUBS)
    squad = load_save("save.fm")
    assert (squad.club_uid, squad.club_name) == (SUMMARY, "Original FC")
    assert squad.club_guessed


def test_online_save_with_two_squads_asks_the_user_then_opens(fake_fmsave):
    # The real follow-up: an online save, and the club the save summary named was a
    # friend's. Both clubs have squads, so guessing could pick his. Once the user picks,
    # the save must open, although fmsave still won't read the mentoring groups.
    friend = [fake_player(20 + i, "Friend", 25, BORN, "dc", club_uid=SUMMARY) for i in range(5)]
    fake_fmsave([*squad_at(CONTRACT), *friend], [], clubs=REPORTED, all_clubs=CLUBS)
    with pytest.raises(NoManagedClub) as caught:
        load_save("save.fm")
    assert "please pick it" in str(caught.value)
    squad = load_save("save.fm", club_uid=CONTRACT)
    assert squad.club_name == "Created FC" and [p.name for p in squad.players] == ["Vet", "Kid"]
    assert not squad.groups_read


def test_groups_at_both_clubs_still_ask_the_user(fake_fmsave):
    # Both managers in an online save set up groups: fmsave reads neither, so they can't help.
    players = squad_at(CONTRACT) + [fake_player(9, "Friend", 25, BORN, "dc", club_uid=SUMMARY)]
    groups = [group_at(CONTRACT), group_at(SUMMARY)]
    fake_fmsave(players, groups, clubs=REPORTED, all_clubs=CLUBS)
    with pytest.raises(NoManagedClub):
        load_save("save.fm")


def test_a_club_the_error_didnt_name_is_never_chosen(fake_fmsave):
    # A big squad somewhere else says nothing about whose club it is.
    third = [NS(uid=42, name="Third FC"), *CLUBS]
    fake_fmsave(squad_at(42), [group_at(42)], clubs=REPORTED, all_clubs=third)
    with pytest.raises(NoManagedClub):
        load_save("save.fm")


def test_nothing_to_go_on_asks_the_user(fake_fmsave):
    fake_fmsave([fake_player(9, "Stranger", 28, BORN, "dc", club_uid=99)], [], clubs=REPORTED)
    with pytest.raises(NoManagedClub) as caught:
        load_save("save.fm")
    message = str(caught.value)
    assert "couldn't tell which club you manage" in message and "2000183626" in message


def test_a_club_the_user_picked_opens_though_its_groups_cant_be_read(fake_fmsave):
    # Exactly the v0.3.0 report: the club picked by hand, and groups the reader refuses.
    fake_fmsave(squad_at(CONTRACT), [group_at(CONTRACT)], clubs=REPORTED, all_clubs=CLUBS)
    squad = load_save("save.fm", club_uid=CONTRACT)
    assert squad.club_name == "Created FC" and not squad.club_guessed
    assert [p.name for p in squad.players] == ["Vet", "Kid"]
    assert squad.mentoring_groups == [] and not squad.groups_read
    assert any("the club you picked" in n for n in squad.notes)
    assert any("couldn't read your current mentoring groups" in n for n in squad.notes)


def test_other_errors_without_uids_ask_the_user(fake_fmsave):
    vague = ReaderCheckError("save.fm: section 'humans': something else went wrong")
    fake_fmsave(squad_at(7), [group_at(7)], clubs=vague)
    with pytest.raises(NoManagedClub) as caught:
        load_save("save.fm")
    assert "something else went wrong" in str(caught.value)
    assert load_save("save.fm", club_uid=7).club_uid == 7


def test_groups_read_normally_when_the_club_is_confirmed(fake_fmsave):
    fake_fmsave(squad_at(7), [group_at(7)])
    squad = load_save("save.fm")
    assert squad.groups_read and len(squad.mentoring_groups) == 1
    assert not any("current mentoring groups" in n for n in squad.notes)


def test_debug_dump_survives_it(fake_fmsave):
    fake_fmsave(squad_at(CONTRACT), [group_at(CONTRACT)], clubs=REPORTED, all_clubs=CLUBS)
    dump = dump_debug("save.fm")
    assert dump["club_uid"] == CONTRACT and dump["club_found_by"] == "disputed"
    assert "2000183626" in dump["club_problem"]
    assert dump["mentoring_groups"] == []
    assert "2000183626" in dump["mentoring_groups_problem"]
    assert dump_debug("save.fm", club_uid=CONTRACT)["club_found_by"] == "picked"


def test_market_still_works_without_the_saves_budget(fake_fmsave):
    # fmsave's finances look the managed club up too, so they fail the same way.
    seller = fake_player(9, "Seller", 30, BORN, "mc", club_uid=99)
    seller.transfer_value, seller.club_name = 1_000_000, "Elsewhere"
    fake_fmsave([*squad_at(CONTRACT), seller], [], clubs=REPORTED, all_clubs=CLUBS)
    market = load_market("save.fm", CONTRACT, 24, 34)
    assert [c.player.name for c in market.candidates] == ["Seller"]
    assert (market.transfer_budget, market.wage_room) == (None, None)


@pytest.fixture
def app(tmp_path):
    save = tmp_path / "saves" / "created club.fm"
    save.parent.mkdir()
    save.write_bytes(b"fm")
    server, _ = create_server(0, history_dir=tmp_path / "data" / "history")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}", save
    server.shutdown()
    server.server_close()


def test_app_opens_the_save_and_offers_not_your_club(app, fake_fmsave):
    base, save = app
    fake_fmsave(squad_at(CONTRACT), [group_at(CONTRACT)], clubs=REPORTED, all_clubs=CLUBS)
    status, body = call(base + "/api/open", {"path": str(save)})
    report = json.loads(body)
    assert status == 200, report
    assert report["club"] == "Created FC" and report["club_guessed"]
    assert not report["club_picked"] and report["groups_read"] is False
    assert report["current_groups"] == []


def test_app_asks_for_the_club_when_it_cant_tell(app, fake_fmsave):
    base, save = app
    # Neither club fmsave named has a squad, and there are no mentoring groups to go by.
    fake_fmsave(squad_at(99), [], clubs=REPORTED, all_clubs=[*CLUBS, NS(uid=99, name="Real FC")])
    status, body = call(base + "/api/open", {"path": str(save)})
    answer = json.loads(body)
    assert status == 409 and answer["need_club"] and answer["path"] == str(save)

    status, body = call(base + "/api/clubs", {"path": str(save), "query": "real"})
    clubs = json.loads(body)["clubs"]
    assert status == 200 and [c["name"] for c in clubs] == ["Real FC"]

    club = {"uid": clubs[0]["uid"], "name": clubs[0]["name"]}
    status, body = call(base + "/api/open", {"path": str(save), "club": club})
    report = json.loads(body)
    assert status == 200 and report["club"] == "Real FC" and report["club_picked"]
    assert [p["name"] for p in report["squad"]] == ["Vet", "Kid"]
    assert report["groups_read"] is False


def test_the_unread_groups_note_points_at_the_plan(fake_fmsave):
    """Part 3 replaced the To do list with the plan's steps; the note must not send people to it."""
    players = squad_at(CONTRACT) + [fake_player(9, "Elsewhere", 28, BORN, "dc", club_uid=42)]
    fake_fmsave(players, [group_at(CONTRACT)], clubs=REPORTED, all_clubs=CLUBS)

    notes = load_save("save.fm").notes
    note = next(n for n in notes if "couldn't read your current mentoring groups" in n)
    assert "To do" not in note
    assert "tick each step yourself" in note
