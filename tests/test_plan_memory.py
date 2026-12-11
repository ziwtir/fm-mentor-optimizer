"""The app remembers each save's plan, and says what changed since the last visit."""

from datetime import date, datetime

from conftest import make_player

from fm_mentor_opt.audit import AuditConfig, AuditReport, PlayerAudit
from fm_mentor_opt.history import History
from fm_mentor_opt.plan_memory import PlanMemory, RememberedMember, RememberedPlan, plan_changes


def remembered(groups, set_up=0) -> RememberedPlan:
    return RememberedPlan(
        source="Career.fm",
        game_date=date(2033, 3, 5),
        saved_at=datetime(2026, 12, 11, 18, 0),
        groups=[[RememberedMember(uid=u, name=f"P{u}", role=r) for u, r in g] for g in groups],
        set_up=set_up,
    )


def test_a_plan_comes_back_as_it_was_saved(tmp_path):
    memory = PlanMemory(tmp_path)
    plan = remembered([[(1, "mentor"), (100, "mentee"), (101, "mentee")]], set_up=1)
    memory.save("X FC", plan)
    assert memory.path("X FC", "Career.fm") == tmp_path / "x-fc" / "plans" / "career-fm.json"
    assert memory.load("X FC", "Career.fm") == plan


def test_a_missing_or_damaged_file_is_ignored(tmp_path):
    memory = PlanMemory(tmp_path)
    assert memory.load("X FC", "Career.fm") is None
    path = memory.path("X FC", "Career.fm")
    path.parent.mkdir(parents=True)
    path.write_text("{", encoding="utf-8")
    assert memory.load("X FC", "Career.fm") is None
    path.write_text('{"groups": "an older format"}', encoding="utf-8")
    assert memory.load("X FC", "Career.fm") is None


def test_the_history_list_skips_plan_files(tmp_path):
    PlanMemory(tmp_path).save("X FC", remembered([[(1, "mentor"), (100, "mentee")]]))
    assert History(tmp_path).all("X FC") == []


def _audit(uid: int, role: str) -> PlayerAudit:
    return PlayerAudit(
        player=make_player(uid, 28 if role == "mentor" else 17),
        quality=14.0,
        influence=0.5,
        mentee_priority=0.8 if role == "mentee" else 0.0,
        role=role,
    )


def test_changes_name_who_left_was_flagged_or_aged_out():
    plan = remembered(
        [[(1, "mentor"), (5, "mentee"), (6, "mentee")], [(2, "mentor"), (7, "mentee")]]
    )
    report = AuditReport(
        "X",
        [_audit(1, "mentor"), _audit(6, "flagged"), _audit(2, "mentor"), _audit(7, "other")],
        AuditConfig(),
    )
    assert plan_changes(plan, report) == [
        "P5 has left the squad.",
        "P6 should now be kept out of mentoring.",
        "P7 is no longer a mentee.",
    ]


def test_a_mentor_who_no_longer_qualifies_is_named():
    plan = remembered([[(1, "mentor"), (100, "mentee"), (101, "mentee")]])
    report = AuditReport(
        "X", [_audit(1, "other"), _audit(100, "mentee"), _audit(101, "mentee")], AuditConfig()
    )
    assert plan_changes(plan, report) == ["P1 is no longer a mentor."]


def test_part1_plan_files_still_load(tmp_path):
    # Part 1 wrote plans without the club's name or the ticked steps.
    memory = PlanMemory(tmp_path)
    path = memory.path("X FC", "Career.fm")
    path.parent.mkdir(parents=True)
    path.write_text(
        '{"source": "Career.fm", "game_date": "2033-03-05", "saved_at": "2026-12-11T18:00:00",'
        ' "groups": [[{"uid": 1, "name": "P1", "role": "mentor"}]], "set_up": 0}',
        encoding="utf-8",
    )
    plan = memory.load("X FC", "Career.fm")
    assert plan is not None and plan.club == "" and plan.ticked == []


def test_tick_keys():
    from fm_mentor_opt.plan_memory import TICK_KEY

    for good in ("g:1,2,3", "out:7", "break:10,200"):
        assert TICK_KEY.fullmatch(good), good
    for bad in ("g:", "g:1,", "x:1", "g:1;2", "g:a", " g:1", "g:1\n", "G:1"):
        assert not TICK_KEY.fullmatch(bad), bad
