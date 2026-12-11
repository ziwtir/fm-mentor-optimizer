"""Sign a mentor: which players from other clubs would improve the groups, within budget."""

import json
import sys
import types
from datetime import date
from types import SimpleNamespace as NS

import pytest
from conftest import FakeSave, FakeTable, make_player
from test_load_save import fake_player
from test_web import base_url, call  # noqa: F401 - base_url is a fixture

from fm_mentor_opt.adapter import load_market
from fm_mentor_opt.audit import AuditConfig, audit_squad
from fm_mentor_opt.market import expected_role, search_market, worth_considering
from fm_mentor_opt.models import Market, MarketPlayer, Personality, Squad
from fm_mentor_opt.solver import solve


def squad_without_mentors() -> Squad:
    """Four youngsters with ordinary personalities and seniors nobody should copy."""
    kids = [make_player(10 + i, 18, quality=9, reputation=500, years_at_club=1.0) for i in range(4)]
    seniors = [
        make_player(20 + i, 27, quality=11, reputation=5000, squad_status="regular")
        for i in range(8)
    ]
    return Squad(club_name="Test United", players=kids + seniors)


def candidate(uid, quality=17, fee=1_000_000, wage=10_000, age=30, reputation=5000, **kw):
    player = make_player(
        uid, age, quality=quality, reputation=reputation, leadership=16, current_ability=140
    )
    return MarketPlayer(player=player, club_name="Elsewhere", fee=fee, wage=wage, **kw)


def search(squad, *candidates, **kw):
    return search_market(squad, Market(candidates=list(candidates), searched=99), **kw)


def test_finds_a_mentor_when_the_squad_has_none():
    result = search(squad_without_mentors(), candidate(100))
    assert [s.player.uid for s in result.signings] == [100]
    signing = result.signings[0]
    assert signing.gain > 1
    assert len(signing.mentees) == 2  # FM27 groups have three players
    assert result.base_score == 0
    assert (result.searched, result.suitable, result.affordable) == (99, 1, 1)


def test_better_personality_ranks_first():
    result = search(squad_without_mentors(), candidate(100, quality=15), candidate(101, 19))
    assert [s.player.uid for s in result.signings][0] == 101


def test_transfer_and_wage_budgets():
    squad = squad_without_mentors()
    pricey = candidate(100, fee=20_000_000)
    greedy = candidate(101, wage=90_000)
    cheap = candidate(102, quality=16)
    result = search(squad, pricey, greedy, cheap, transfer_budget=5_000_000, wage_budget=40_000)
    assert [s.player.uid for s in result.signings] == [102]
    assert result.affordable == 1
    unlimited = search(squad, pricey, greedy, cheap)
    assert {s.player.uid for s in unlimited.signings} == {100, 101, 102}


def test_free_agents_cost_nothing_and_unknown_values_are_skipped():
    squad = squad_without_mentors()
    free = candidate(100, fee=0, wage=None, free_agent=True)
    unknown = candidate(101, fee=None)
    result = search(squad, free, unknown, transfer_budget=0, wage_budget=0)
    assert [s.player.uid for s in result.signings] == [100]
    assert result.suitable == 2 and result.affordable == 1


def test_players_far_too_famous_for_the_club_are_skipped():
    result = search(squad_without_mentors(), candidate(100, reputation=9000))
    assert not result.signings and result.suitable == 1 and result.affordable == 0


def test_only_good_mentors_are_considered():
    cfg = AuditConfig()
    assert worth_considering(candidate(1).player, cfg)
    assert not worth_considering(candidate(2, quality=10).player, cfg)  # weak personality
    assert not worth_considering(candidate(3, age=21).player, cfg)  # too young to mentor
    toxic = candidate(4).player.model_copy(
        update={"personality": Personality(professionalism=18, controversy=18)}
    )
    assert not worth_considering(toxic, cfg)
    unread = candidate(5).player.model_copy(update={"personality": None})
    assert not worth_considering(unread, cfg)
    result = search(squad_without_mentors(), candidate(6, age=36))  # may retire soon
    assert not result.signings and result.suitable == 0


def test_no_signing_when_the_mentors_are_already_better():
    squad = squad_without_mentors()
    mentors = [
        make_player(30 + i, 30, quality=19, reputation=6000, squad_status="key_player")
        for i in range(2)
    ]
    squad = squad.model_copy(update={"players": squad.players + mentors})
    result = search(squad, candidate(100, quality=14))
    assert result.base_score > 0
    assert not result.signings


def test_cheaper_signing_with_most_of_the_gain_is_best_value():
    squad = squad_without_mentors()
    star = candidate(100, quality=19, fee=9_000_000)
    bargain = candidate(101, quality=18, fee=300_000)
    result = search(squad, star, bargain)
    assert [s.player.uid for s in result.signings] == [100, 101]
    assert result.signings[1].best_value and not result.signings[0].best_value


def test_expected_role_follows_ability():
    squad = squad_without_mentors()  # 12 players, all ability 120
    assert expected_role(make_player(1, 30, current_ability=150), squad) == "regular"
    assert expected_role(make_player(1, 30, current_ability=60), squad) == "rotation"
    big = squad.model_copy(
        update={"players": [make_player(200 + i, 25, current_ability=150) for i in range(20)]}
    )
    assert expected_role(make_player(1, 30, current_ability=60), big) == "backup"


# ---------------------------------------------------------------- reading the save


class MarketSave(FakeSave):
    def __init__(self, players, finances, clubs=None):
        super().__init__(players, [], [NS(club_uid=7, club_name="Test United")], clubs)
        self._f = finances

    def finances(self):
        return FakeTable(self._f)


def install(monkeypatch, players, finances=(), clubs=None):
    mod = types.ModuleType("fmsave")
    mod.open = lambda path: MarketSave(players, list(finances), clubs)
    monkeypatch.setitem(sys.modules, "fmsave", mod)


def market_player(uid, name, club_uid=50, **kw):
    p = fake_player(uid, name, 30, date(1997, 1, 1), "mc", club_uid=club_uid, **kw)
    p.club_name = None if club_uid is None else "Elsewhere"
    p.transfer_value = None if club_uid is None else 2_000_000
    p.contract = (
        None if club_uid is None else NS(squad_status=None, wage=12_000, end=date(2028, 6, 30))
    )
    return p


def test_load_market_reads_other_clubs_and_budget(monkeypatch):
    players = [
        market_player(1, "Ours", club_uid=7),
        market_player(2, "On loan from us", on_loan=True, loan_parent=7),
        market_player(3, "Elsewhere"),
        market_player(4, "Free agent", club_uid=None),
    ]
    worthless = market_player(5, "Worthless")
    worthless.transfer_value, worthless.transfer_value_state = None, "zero"
    unknown = market_player(7, "Unknown value")
    unknown.transfer_value, unknown.transfer_value_state = None, "placeholder"
    players += [worthless, unknown]
    young = market_player(6, "Too young")
    young.age = 19
    finances = [
        NS(club_uid=7, month=date(2032, 1, 1), transfer_budget_remaining=1,
           wage_budget_weekly=1, wage_payroll_weekly=0),
        NS(club_uid=7, month=date(2032, 2, 1), transfer_budget_remaining=8_000_000,
           wage_budget_weekly=300_000, wage_payroll_weekly=270_000),
        NS(club_uid=99, month=date(2032, 3, 1), transfer_budget_remaining=5,
           wage_budget_weekly=5, wage_payroll_weekly=0),
    ]  # fmt: skip
    install(monkeypatch, [*players, young], finances)

    market = load_market("career.fm", club_uid=7, min_age=24, max_age=34)
    by_name = {c.player.name: c for c in market.candidates}
    assert set(by_name) == {"Elsewhere", "Free agent", "Worthless", "Unknown value"}
    assert market.searched == 5  # everyone but our own players
    assert (by_name["Worthless"].fee, by_name["Unknown value"].fee) == (0, None)
    assert (market.transfer_budget, market.wage_room) == (8_000_000, 30_000)
    elsewhere, free = by_name["Elsewhere"], by_name["Free agent"]
    assert (elsewhere.club_name, elsewhere.fee, elsewhere.wage) == ("Elsewhere", 2_000_000, 12_000)
    assert elsewhere.contract_end == date(2028, 6, 30) and not elsewhere.free_agent
    assert (free.club_name, free.fee, free.wage, free.free_agent) == (None, 0, None, True)


def test_load_market_keep_filter_and_missing_finances(monkeypatch):
    install(
        monkeypatch,
        [market_player(3, "Good", personality=14), market_player(4, "Weak", personality=8)],
    )
    cfg = AuditConfig()
    market = load_market("career.fm", 7, 24, 34, keep=lambda p: worth_considering(p, cfg))
    assert [c.player.name for c in market.candidates] == ["Good"]
    assert (market.transfer_budget, market.wage_room) == (None, None)


# ---------------------------------------------------------------- web


def test_market_on_the_sample_squad(base_url):  # noqa: F811
    status, body = call(base_url + "/api/market", {})
    assert status == 409  # no save open yet

    call(base_url + "/api/demo", {})
    status, body = call(base_url + "/api/market", {})
    data = json.loads(body)
    assert status == 200 and data["signings"]
    assert data["budget"] == data["save_budget"] == {"transfer": 12_000_000, "wage": 35_000}
    assert all(s["fee"] <= 12_000_000 for s in data["signings"])
    first = data["signings"][0]
    assert first["mentees"] and first["gain"] > 0 and first["squad_role"] == "regular"

    status, body = call(base_url + "/api/market", {"budget": {"transfer": 1_500_000, "wage": ""}})
    cheap = json.loads(body)
    assert status == 200 and cheap["budget"] == {"transfer": 1_500_000, "wage": None}
    assert all(s["fee"] <= 1_500_000 for s in cheap["signings"])

    status, body = call(base_url + "/api/market", {"budget": {"transfer": "lots"}})
    assert status == 400 and "whole numbers" in json.loads(body)["error"]


def test_market_follows_the_age_settings(base_url):  # noqa: F811
    call(base_url + "/api/demo", {})
    _, body = call(base_url + "/api/market", {"min_mentor_age": 30})
    signings = json.loads(body)["signings"]
    assert signings and all(s["age"] >= 30 for s in signings)


# ---------------------------------------------------------------- command line


def test_market_command(capsys):
    from importlib import resources

    from fm_mentor_opt.cli import main, money

    data = resources.files("fm_mentor_opt").joinpath("data")
    squad, market = str(data / "demo_squad.json"), str(data / "demo_market.json")
    assert main(["market", squad, "--market", market, "--budget", "1.5m"]) == 0
    out = capsys.readouterr().out
    assert "Sign a mentor" in out and "budget 1.5m, wages 35k a week" in out
    assert "Pieter Haan" not in out  # 9.5m is over budget

    assert main(["market", squad]) == 1  # a .json squad has no market of its own
    assert (money("12m"), money("35K"), money("1,500,000"), money("2.5m")) == (
        12_000_000,
        35_000,
        1_500_000,
        2_500_000,
    )


def test_load_market_only_offers_players_of_your_clubs_gender(monkeypatch):
    men, women = NS(raw=0, label="MEN"), NS(raw=1, label="WOMEN")
    clubs = [
        NS(uid=7, name="Test United", gender=men),
        NS(uid=8, name="Test United Women", gender=women),
        NS(uid=50, name="F.C. Internazionale Milano", gender=men),
        NS(uid=51, name="Inter", gender=women),  # Inter's women's side, run by club 50
        NS(uid=60, name="KC Current", gender=women),
        NS(uid=61, name="Bognor Regis Town Women", gender=None),  # code unreadable: name says
    ]
    man = market_player(1, "Man", club_uid=50)
    # fmsave gives a women's side's players the parent club, and the side as team_club_uid
    haley = market_player(2, "Haley", club_uid=50)
    haley.team_club_uid, haley.team_club_name = 51, "Inter"
    lotte = market_player(3, "Lotte", club_uid=60)
    named = market_player(4, "Named", club_uid=61)
    free_man = market_player(5, "Free man", club_uid=None)
    free_man.home_grown_club_uids = (50,)
    free_woman = market_player(6, "Free woman", club_uid=None)
    free_woman.home_grown_club_uids = (None, 60)
    moved_on = market_player(7, "Moved on", club_uid=None)
    moved_on.contract = NS(squad_status=None, wage=None, end=None, chain_club_uids=(51,))
    players = [man, haley, lotte, named, free_man, free_woman, moved_on]
    install(monkeypatch, players, clubs=clubs)

    def names(club):
        return {c.player.name for c in load_market("x.fm", club, 24, 34).candidates}

    assert names(7) == {"Man", "Free man"}
    assert names(8) == {"Haley", "Lotte", "Named", "Free woman", "Moved on"}


def test_a_mens_club_named_like_a_womens_side_stays_mens(monkeypatch):
    clubs = [
        NS(uid=7, name="Real Dames", gender=NS(raw=0)),  # men's, despite the name
        NS(uid=60, name="KC Current", gender=NS(raw=1)),
        NS(uid=50, name="Elsewhere", gender=NS(raw=0)),
    ]
    players = [market_player(1, "Man", club_uid=50), market_player(2, "Woman", club_uid=60)]
    install(monkeypatch, players, clubs=clubs)
    assert [c.player.name for c in load_market("x.fm", 7, 24, 34).candidates] == ["Man"]


def test_womens_side_of_your_club_is_not_worth_promoting(fake_fmsave):
    from fm_mentor_opt.adapter import load_save

    born, kid = date(2000, 1, 1), date(2010, 3, 1)
    women_kid = fake_player(4, "Girl", 17, kid, "mc", team_id=72)
    women_kid.team_club_uid = 8
    players = [
        fake_player(1, "Vet", 31, born, "mc"),
        fake_player(2, "Kid", 17, kid, "stc", personality=9),
        fake_player(3, "Youth", 17, kid, "mc", team_id=71, ability=60),
        women_kid,
    ]
    clubs = [NS(uid=7, name="Test United", gender=NS(raw=0)), NS(uid=8, name="Test United Women")]
    fake_fmsave(players, all_clubs=clubs)
    squad = load_save("career.fm")
    assert [p.name for p in squad.prospects] == ["Youth"]


def test_the_market_compares_against_the_plan_on_screen():
    """With a remembered plan, the base plan is the one the app shows, not a fresh one."""
    mentors = [make_player(u, 28, 16, leadership=20, years_at_club=8.0) for u in (1, 2)]
    kids = [make_player(u, 17, 10) for u in (100, 101, 102, 103)]
    squad = Squad(club_name="X", players=mentors + kids)
    report = audit_squad(squad)
    fresh = [sorted(a.uid for a in g) for g in solve(report).groups]
    a, b = fresh
    other = [[a[0], a[1], b[1]], [b[0], a[2], b[2]]]
    shown = solve(report, remembered=other)
    result = search(squad, candidate(500, quality=19), remembered=other)
    assert result.base_score == pytest.approx(round(shown.score, 2))
