"""Home, "since your last save": the most useful things first, in the order the design doc sets."""

from datetime import date, datetime

from conftest import make_player

from fm_mentor_opt.audit import AuditConfig
from fm_mentor_opt.home import changed_since, home_alerts, home_section, squad_glance
from fm_mentor_opt.models import Squad
from fm_mentor_opt.plan_memory import RememberedMember, RememberedPlan, group_key


def sq(
    uid, name, role="mentee", age=18, minutes=None, playing=None, contract_end=None, quality=12.0
):
    gt = (
        None
        if minutes is None
        else {"starts": 0, "sub_apps": 0, "minutes": minutes, "other_minutes": 0, "rating": None}
    )
    return {
        "uid": uid,
        "name": name,
        "role": role,
        "age": age,
        "game_time": gt,
        "playing": playing,
        "contract_end": contract_end,
        "quality": quality,
        "flags": [],
    }


def rep(**kw):
    base = {
        "game_date": "2033-03-05",
        "season_started": True,
        "groups_read": True,
        "squad": [],
        "groups": [],
        "current_groups": [],
        "loans": [],
        "promises": [],
        "trait_warnings": [],
        "flagged": [],
        "prospects": {"promote": []},
        "counts": {"players": 0},
        "left_out": {},
    }
    return base | kw


def promise(uid, name, due, kind="playing_time"):
    return {
        "uid": uid,
        "name": name,
        "kind": kind,
        "kind_code": 1,
        "made_on": "2033-01-05",
        "deadline": due,
    }


def loan(uid, name, minutes, club="Bristol City"):
    return {"uid": uid, "name": name, "club": club, "minutes": minutes, "starts": 0, "sub_apps": 0}


def group(*members, already=False):
    return {"name": None, "already": already, "members": list(members)}


def remembered(groups, already=()):
    return RememberedPlan(
        source="career.fm",
        game_date=date(2033, 2, 1),
        saved_at=datetime(2026, 12, 11, 18, 0),
        groups=[[RememberedMember(uid=u, name=n, role=r) for u, n, r in g] for g in groups],
        set_up=len(already),
        already=list(already),
    )


def test_most_urgent_first_then_the_spec_order():
    mentor = sq(1, "Vell", "mentor", 31, contract_end="2033-06-30")
    report = rep(
        squad=[mentor, sq(2, "Marin", minutes=900), sq(8, "Kesh", "flagged", 30)],
        groups=[group(mentor, sq(2, "Marin"), sq(3, "Ilic"))],
        current_groups=[{"label": "Group 1", "members": [sq(8, "Kesh", "flagged", 30)]}],
        flagged=[sq(8, "Kesh", "flagged", 30)],
        promises=[promise(5, "Darby", "2033-04-04")],
        loans=[loan(20, "Segovia", 120)],
    )
    plan = remembered(
        [[(1, "Vell", "mentor"), (2, "Marin", "mentee"), (3, "Ilic", "mentee")]],
        already=[group_key([1, 2, 3])],
    )
    kinds = [a.kind for a in home_alerts(report, plan)]
    # "Act now" before "Soon" before "Good to know"; within each, the design doc's order
    assert kinds == ["keep_out", "promise", "lost_group", "loans", "mentor"]


def test_promise_due_soon_is_act_now():
    def level(due, kind="playing_time", playing=None):
        alerts = home_alerts(
            rep(promises=[promise(5, "Darby", due, kind)], squad=[sq(5, "Darby", playing=playing)]),
            None,
        )
        return alerts[0].level if alerts else None

    assert level("2033-03-15") == "act"  # 10 days
    assert level("2033-04-04", "unnamed") == "soon"  # 30 days
    assert level("2033-04-04", playing="barely") == "act"  # playing time promised, barely playing
    assert level("2033-04-23") == "soon"  # 49 days: within the 60-day window
    assert level("2033-05-14") is None  # more than 60 days away
    assert level("2033-03-01") is None  # already past: Promises lists it as finished
    two = home_alerts(
        rep(
            promises=[
                promise(5, "Darby", "2033-04-04"),
                promise(5, "Darby", "2033-04-04", "unnamed"),
            ]
        ),
        None,
    )
    assert len(two) == 1 and two[0].title == "2 promises to Darby due 4 Apr"


def test_youngster_who_lost_his_group():
    plan = remembered(
        [[(1, "Vell", "mentor"), (2, "Marin", "mentee"), (3, "Ilic", "mentee")]],
        already=[group_key([1, 2, 3])],
    )
    squad = [sq(2, "Marin"), sq(3, "Ilic")]
    still = rep(
        squad=squad,
        current_groups=[{"label": "G", "members": [sq(3, "Ilic"), sq(9, "X", "mentor", 30)]}],
    )
    alerts = [a for a in home_alerts(still, plan) if a.kind == "lost_group"]
    assert [a.uids for a in alerts] == [[2]] and "Marin" in alerts[0].title
    unread = rep(squad=squad, groups_read=False)
    assert not [a for a in home_alerts(unread, plan) if a.kind == "lost_group"]


def test_loanees_not_playing_one_alert():
    loans = [loan(i, f"L{i}", 100 + i) for i in range(5)] + [loan(9, "Regular", 2000)]
    alerts = [a for a in home_alerts(rep(loans=loans), None) if a.kind == "loans"]
    assert len(alerts) == 1 and alerts[0].title == "5 loanees are barely playing"
    assert "and 1 more" in alerts[0].body and alerts[0].action == "loans"
    assert not [
        a for a in home_alerts(rep(loans=loans, season_started=False), None) if a.kind == "loans"
    ]


def test_mentor_leaving_or_ageing():
    leaving = sq(1, "Vell", "mentor", 31, contract_end="2033-08-01")
    old = sq(2, "Okoye", "mentor", 34, contract_end="2035-06-30")
    kid = sq(3, "Marin", contract_end="2033-04-01")
    alerts = [
        a for a in home_alerts(rep(groups=[group(leaving, old, kid)]), None) if a.kind == "mentor"
    ]
    assert [(a.uids, a.level) for a in alerts] == [([1], "soon"), ([2], "info")]
    assert "contract ends" in alerts[0].title and "34" in alerts[1].title


def test_home_on_a_first_visit():
    section = home_section(
        rep(promises=[promise(5, "Darby", "2033-03-15")]), None, None, AuditConfig()
    )
    assert section["first_visit"] is True and section["changed"] == []
    assert [a["kind"] for a in section["alerts"]] == ["promise"] and section["count"] == 1


def test_all_groups_set_up():
    report = rep(
        groups=[
            group(sq(1, "A", "mentor"), already=True),
            group(sq(2, "B", "mentor"), already=True),
        ]
    )
    assert home_section(report, None, None, AuditConfig())["all_set"] == 2
    assert home_section(rep(groups=[group(sq(1, "A"))]), None, None, AuditConfig())["all_set"] == 0


def test_glance_counts():
    report = rep(
        counts={"players": 24},
        left_out={"loaned_out": 27, "other_teams": 21},
        squad=[sq(1, "Araki", "mentor", minutes=3150), sq(2, "B", minutes=10)],
    )
    assert squad_glance(report) == {
        "first_team": 24,
        "on_loan": 27,
        "other_teams": 21,
        "most_minutes": {"name": "Araki", "minutes": 3150},
    }


def test_changed_since_the_last_check_in():
    cfg = AuditConfig()
    before = Squad(
        club_name="T",
        players=[make_player(1, 18, 10, name="Marin"), make_player(2, 30, 15, name="Gone")],
    )
    now = rep(squad=[sq(1, "Marin", quality=11.0), sq(3, "New", quality=12.0)])
    lines = changed_since(now, before, cfg)
    assert any(line.startswith("Marin’s personality went up") for line in lines)
    assert "New joined the first team." in lines and "Gone left the first team." in lines


def test_glance_counts_loanees_from_the_loan_list():
    # The plan's read never sees loanees (fmsave files them under the loan club): count the list.
    report = rep(
        left_out={"loaned_out": 0, "other_teams": 14},
        loans=[loan(i, f"L{i}", 900) for i in range(27)],
    )
    assert squad_glance(report)["on_loan"] == 27


def test_a_group_fm_wont_take_needs_fixing():
    mentor, kid = sq(1, "Vell", "mentor", 31), sq(2, "Marin")
    short = group(mentor, kid) | {"problems": ["FM needs exactly 3 players in a group."]}
    alerts = home_alerts(rep(squad=[mentor, kid], groups=[short], edited=True), None)
    (a,) = [a for a in alerts if a.kind == "blocked"]
    assert a.level == "act" and a.title == "New group with Vell needs fixing"
    assert a.body == "FM needs exactly 3 players in a group." and a.uids == [1, 2]
    assert a.action == "plan"


def test_the_trait_alert_counts_youngsters_not_warnings():
    warnings = [
        {"uid": 10, "trait": t, "text": f"Kid's {t} (18) is well above his group's (14)."}
        for t in ("professionalism", "determination", "ambition")
    ]
    (a,) = home_alerts(rep(trait_warnings=warnings), None)
    assert a.title == "1 youngster may lose a trait" and a.uids == [10]
