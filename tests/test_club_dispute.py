"""fmsave can refuse to say which club you manage. The app settles it from the rest of the save.

The real report (FM27, one human manager): fmsave found the manager's contract at one club and
the save summary (the header FM shows on the load screen) pointing at another, and raised
instead of guessing. Players, clubs and mentoring groups don't depend on that answer.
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
def test_mentoring_groups_decide(fake_fmsave, club):
    other = SUMMARY if club == CONTRACT else CONTRACT
    players = squad_at(club) + [fake_player(9, "Elsewhere", 28, BORN, "dc", club_uid=other)]
    fake_fmsave(players, [group_at(club)], clubs=REPORTED, all_clubs=CLUBS)

    squad = load_save("save.fm")
    assert squad.club_uid == club and squad.club_guessed
    assert squad.club_name == {CONTRACT: "Created FC", SUMMARY: "Original FC"}[club]
    assert [p.name for p in squad.players] == ["Vet", "Kid"]
    assert len(squad.mentoring_groups) == 1
    assert any("two different clubs" in n and "Not your club?" in n for n in squad.notes)


def test_without_mentoring_groups_the_club_with_a_squad_wins(fake_fmsave):
    fake_fmsave(squad_at(SUMMARY), [], clubs=REPORTED, all_clubs=CLUBS)
    squad = load_save("save.fm")
    assert (squad.club_uid, squad.club_name) == (SUMMARY, "Original FC")
    assert squad.club_guessed


def test_online_save_with_two_squads_and_no_groups_asks_the_user(fake_fmsave):
    # The real follow-up: an online save, no mentoring groups yet, and the club the save
    # summary named was a friend's. Both clubs have squads, so guessing could pick his.
    friend = [fake_player(20 + i, "Friend", 25, BORN, "dc", club_uid=SUMMARY) for i in range(5)]
    fake_fmsave([*squad_at(CONTRACT), *friend], [], clubs=REPORTED, all_clubs=CLUBS)
    with pytest.raises(NoManagedClub) as caught:
        load_save("save.fm")
    assert "please pick it" in str(caught.value)
    assert load_save("save.fm", club_uid=CONTRACT).club_name == "Created FC"


def test_mentoring_at_both_clubs_asks_the_user(fake_fmsave):
    # Both managers in an online save set up groups: mentoring can't tell them apart either.
    players = squad_at(CONTRACT) + [fake_player(9, "Friend", 25, BORN, "dc", club_uid=SUMMARY)]
    groups = [group_at(CONTRACT), group_at(SUMMARY)]
    fake_fmsave(players, groups, clubs=REPORTED, all_clubs=CLUBS)
    with pytest.raises(NoManagedClub):
        load_save("save.fm")


def test_mentoring_at_a_third_club_still_decides(fake_fmsave):
    # Mentoring is only stored for the club you manage, so it outranks the error's guesses.
    third = [NS(uid=42, name="Third FC"), *CLUBS]
    players = squad_at(42) + [fake_player(9, "Big", 28, BORN, "dc", club_uid=CONTRACT)]
    fake_fmsave(players, [group_at(42)], clubs=REPORTED, all_clubs=third)
    assert load_save("save.fm").club_uid == 42


def test_nothing_to_go_on_asks_the_user(fake_fmsave):
    fake_fmsave([fake_player(9, "Stranger", 28, BORN, "dc", club_uid=99)], [], clubs=REPORTED)
    with pytest.raises(NoManagedClub) as caught:
        load_save("save.fm")
    message = str(caught.value)
    assert "couldn't tell which club you manage" in message and "2000183626" in message


def test_a_club_the_user_picked_never_asks_fmsave(fake_fmsave):
    fake_fmsave(squad_at(CONTRACT), [], clubs=REPORTED, all_clubs=CLUBS)
    squad = load_save("save.fm", club_uid=CONTRACT)
    assert squad.club_name == "Created FC" and not squad.club_guessed
    assert any("the club you picked" in n for n in squad.notes)


def test_other_errors_without_uids_fall_back_to_mentoring(fake_fmsave):
    vague = ReaderCheckError("save.fm: section 'humans': something else went wrong")
    fake_fmsave(squad_at(7), [group_at(7)], clubs=vague)
    squad = load_save("save.fm")
    assert squad.club_uid == 7 and squad.club_guessed
    assert not any("two different clubs" in n for n in squad.notes)  # not what it said
    assert any("didn't say which club" in n for n in squad.notes)


def test_debug_dump_survives_it(fake_fmsave):
    fake_fmsave(squad_at(CONTRACT), [group_at(CONTRACT)], clubs=REPORTED, all_clubs=CLUBS)
    dump = dump_debug("save.fm")
    assert dump["club_uid"] == CONTRACT and dump["club_found_by"] == "disputed"
    assert "2000183626" in dump["club_problem"]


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
    assert not report["club_picked"]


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
