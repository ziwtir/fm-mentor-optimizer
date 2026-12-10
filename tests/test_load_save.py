"""Exercise load_save() against a fake fmsave module shaped like fmsave's documented records,
so the adapter is tested without a real 200 MB save file."""

from datetime import date
from types import SimpleNamespace as NS

import pytest

from fm_mentor_opt.adapter import NoManagedClub, first_team_id, load_save

POSITION_FIELDS = ["gk", "sw", "dl", "dc", "dr", "dm", "ml", "mc", "mr", "aml", "amc", "amr",
                   "stc", "wbl", "wbr"]  # fmt: skip
PERSONALITY = ["adaptability", "ambition", "loyalty", "pressure", "professionalism",
               "sportsmanship", "temperament", "controversy"]  # fmt: skip


def fake_player(
    uid,
    name,
    age,
    born,
    best_pos,
    personality=15,
    club_uid=7,
    status="key_player",
    team_id=70,
    ability=140,
    on_loan=False,
    loan_parent=None,
):
    positions = NS(**dict.fromkeys(POSITION_FIELDS, 1) | {best_pos: 20})
    pers = None if personality is None else NS(**dict.fromkeys(PERSONALITY, personality))
    return NS(
        uid=uid,
        name=name,
        common_name=None,
        age=age,
        birth_date=born,
        club_uid=club_uid,
        club_join_date=date(2024, 7, 1),
        positions=positions,
        personality=pers,
        ability=NS(current=ability, potential=150),
        team_id=team_id,
        team_slot=0,
        on_loan=on_loan,
        loan_parent_club_uid=loan_parent,
        reputation=NS(current=5000),
        attributes=NS(determination=16, leadership=14),
        contract=NS(squad_status=NS(label_text=status)),
    )


def test_reads_players_and_groups(fake_fmsave):
    players = [
        fake_player(1, "Vet", 31, date(1996, 2, 1), "mc"),
        fake_player(2, "Kid", 17, date(2010, 3, 1), "stc", personality=9, status="youngster"),
        fake_player(3, "Other club", 25, date(2002, 1, 1), "dc", club_uid=99),
    ]
    groups = [NS(club_uid=7, label="", group_number=1, member_uids=(1, 2, None))]
    fake_fmsave(players, groups)

    squad = load_save("career.fm")
    assert squad.club_name == "Test United"
    assert [p.name for p in squad.players] == ["Vet", "Kid"]
    vet, kid = squad.players
    assert (vet.unit, kid.unit) == ("MID", "ATT")
    assert kid.squad_status == "youngster"
    assert kid.personality.professionalism == 9
    assert vet.years_at_club is not None and vet.years_at_club > 2
    assert squad.mentoring_groups[0].label == "Mentoring Group 1"  # what FM shows
    assert squad.mentoring_groups[0].member_uids == [1, 2]
    assert squad.mentoring_groups[0].number == 1  # FM's own id for the group
    assert squad.team_id == 70


def test_unreadable_personality_becomes_none(fake_fmsave):
    fake_fmsave([fake_player(1, "Vet", 31, date(1996, 2, 1), "mc", personality=None)])
    assert load_save("career.fm").players[0].personality is None


def test_hundred_scale_personality_is_converted(fake_fmsave):
    fake_fmsave([fake_player(1, "Vet", 31, date(1996, 2, 1), "mc", personality=80)])
    assert load_save("career.fm").players[0].personality.professionalism == 16


def test_between_jobs_gives_clear_error(fake_fmsave):
    fake_fmsave([], clubs=[])
    with pytest.raises(ValueError, match="between jobs") as err:
        load_save("career.fm")
    assert "issues" in str(err.value)  # tells the user where to report it


def test_no_managed_club_asks_the_user(fake_fmsave):
    # Between jobs, or a save that names no club: fmsave then has no mentoring groups,
    # tactics or training to read either, so nothing in the save says whose club is whose.
    players = [
        fake_player(1, "Vet", 31, date(1996, 2, 1), "mc"),
        fake_player(2, "Kid", 17, date(2010, 3, 1), "stc", personality=9),
        fake_player(3, "Other club", 25, date(2002, 1, 1), "dc", club_uid=99),
    ]
    groups = [NS(club_uid=7, club_name="Test United", label="", group_number=1, member_uids=(1, 2))]
    fake_fmsave(players, groups, clubs=[])
    with pytest.raises(NoManagedClub):
        load_save("career.fm")
    squad = load_save("career.fm", club_uid=7)
    assert squad.club_name == "Test United"
    assert [p.name for p in squad.players] == ["Vet", "Kid"]
    assert squad.groups_read and squad.mentoring_groups == []  # read fine: there are none


def test_only_first_team_players_are_used(fake_fmsave):
    born = date(2000, 1, 1)
    players = [
        fake_player(1, "Captain", 30, born, "mc", team_id=70, ability=150),
        fake_player(2, "Winger", 24, born, "aml", team_id=70, ability=140),
        fake_player(3, "First-team kid", 18, born, "stc", team_id=70, ability=110),
        fake_player(4, "U21 kid", 19, born, "dc", team_id=71, ability=95),
        fake_player(5, "U18 kid", 16, born, "mc", team_id=72, ability=70),
        fake_player(6, "Loaned out", 20, born, "mc", team_id=70, on_loan=True, loan_parent=7),
    ]
    groups = [
        NS(club_uid=7, team_id=70, label="First team", group_number=1, member_uids=(1, 3)),
        NS(club_uid=7, team_id=71, label="U21 group", group_number=1, member_uids=(4,)),
    ]
    fake_fmsave(players, groups)
    squad = load_save("career.fm")
    assert [p.name for p in squad.players] == ["Captain", "Winger", "First-team kid"]
    assert squad.left_out == {"loaned_out": 1, "other_teams": 2}
    assert [g.label for g in squad.mentoring_groups] == ["First team"]


def test_first_team_is_the_strongest_team_whatever_its_slot():
    rows = [(71, 0, 90), (71, 0, 95), (70, 1, 150), (70, 1, 140), (72, 2, 70)]
    assert first_team_id(rows) == 70
    assert first_team_id([(None, None, 100)]) is None


def test_debug_report_shows_groups_teams_and_loans(fake_fmsave):
    from fm_mentor_opt.adapter import dump_debug

    born = date(2000, 1, 1)
    players = [
        fake_player(1, "Mentor", 30, born, "mc", team_id=70, ability=150),
        fake_player(2, "Kid", 18, born, "stc", team_id=70, ability=110),
        fake_player(
            3, "Away", 19, born, "mc", club_uid=99, team_id=990, on_loan=True, loan_parent=7
        ),
    ]
    groups = [
        NS(club_uid=7, team_id=70, team_slot=0, label="Mentoring Group 1", group_number=1,
           member_uids=(1, 2, 555), member_names=("Mentor", "Kid", "Someone")),
    ]  # fmt: skip
    fake_fmsave(players, groups)
    out = dump_debug("career.fm")
    assert out["first_team_id_chosen_by_app"] == 70
    g = out["mentoring_groups"][0]
    assert g["names_from_player_ids"] == ["Mentor", "Kid", "not in squad (555)"]
    assert g["names_stored_in_save"] == ["Mentor", "Kid", "Someone"]
    assert g["used_by_app"] is True
    assert [loan["name"] for loan in out["loans"]] == ["Away"]


def test_club_and_national_team_picks_the_club(fake_fmsave):
    # National team listed first: nobody is registered to it and it has no mentoring groups.
    born = date(2000, 1, 1)
    players = [
        fake_player(1, "Vet", 31, born, "mc"),
        fake_player(2, "Kid", 17, born, "stc"),
        fake_player(3, "Another club's player", 25, born, "dc", club_uid=99),
    ]
    clubs = [NS(club_uid=500, club_name="England"), NS(club_uid=7, club_name="Test United")]
    groups = [NS(club_uid=7, label="", group_number=1, member_uids=(1, 2))]
    fake_fmsave(players, groups, clubs=clubs)
    squad = load_save("career.fm")
    assert squad.club_name == "Test United"
    assert [p.name for p in squad.players] == ["Vet", "Kid"]


def test_club_and_national_team_without_mentoring_picks_the_bigger_squad(fake_fmsave):
    born = date(2000, 1, 1)
    players = [fake_player(1, "Vet", 31, born, "mc"), fake_player(2, "Kid", 17, born, "stc")]
    clubs = [NS(club_uid=500, club_name="England"), NS(club_uid=7, club_name="Test United")]
    fake_fmsave(players, [], clubs=clubs)
    assert load_save("career.fm").club_name == "Test United"


def test_a_club_picked_by_hand_is_used_when_the_save_does_not_say(fake_fmsave):
    # Lower-league databases: no managed club and no mentoring rows tied to a club.
    players = [
        fake_player(1, "Vet", 31, date(1996, 2, 1), "mc"),
        fake_player(2, "Kid", 17, date(2010, 3, 1), "stc", personality=9),
    ]
    fake_fmsave(players, clubs=[])
    with pytest.raises(ValueError, match="Couldn't find the club"):
        load_save("career.fm")
    squad = load_save("career.fm", club_uid=7)
    assert squad.club_name == "Test United"
    assert [p.name for p in squad.players] == ["Vet", "Kid"]
    assert any("the club you picked" in n for n in squad.notes)


def test_list_and_search_clubs(fake_fmsave):
    from fm_mentor_opt.adapter import list_clubs, search_clubs

    born = date(2000, 1, 1)
    players = [fake_player(i, f"P{i}", 25, born, "mc", club_uid=7) for i in range(1, 4)]
    players += [fake_player(9, "Swede", 25, born, "mc", club_uid=8)]
    players += [fake_player(20 + i, f"W{i}", 25, born, "mc", club_uid=11) for i in range(5)]
    all_clubs = [
        NS(uid=7, name="Bognor Regis Town"),
        NS(uid=8, name="Malmö FF"),
        NS(uid=9, name="Bognor Regis Town U18"),
        NS(uid=11, name="Bognor Regis Town Women"),
        NS(uid=10, name="England"),  # national team: nobody registered
    ]
    fake_fmsave(players, all_clubs=all_clubs)
    clubs = list_clubs("career.fm")
    assert {c["name"]: c["players"] for c in clubs}["Bognor Regis Town"] == 3

    found = search_clubs(clubs, "bognor")
    # Closest name first even with a smaller squad; the empty youth side is left out.
    assert [c["name"] for c in found] == ["Bognor Regis Town", "Bognor Regis Town Women"]
    assert search_clubs(clubs, "MALMO")[0]["name"] == "Malmö FF"  # accents and case ignored
    assert search_clubs(clubs, "england") == []
    assert search_clubs(clubs, "b") == []  # too short to search
