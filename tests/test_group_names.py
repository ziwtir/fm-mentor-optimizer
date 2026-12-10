"""Groups go by the names FM shows, and the plan keeps its order between reloads.

FM lists a club's mentoring groups by number and shows the label the manager typed, or
"Mentoring Group N" when there isn't one. The plan used to number its own groups 1, 2, 3 in
whatever order the solver returned them, so "Group 8" could mean FM's Mentoring Group 8 in one
step and the plan's eighth group in the next, and a reload after setting some groups up
renumbered the rest.
"""

from importlib import resources

import pytest

from fm_mentor_opt import report as report_module
from fm_mentor_opt.adapter import load_json
from fm_mentor_opt.arrange import fm_group_name
from fm_mentor_opt.models import MentoringGroup, Squad
from fm_mentor_opt.report import build_report, plan_text
from fm_mentor_opt.solver import Plan

DEMO = str(resources.files("fm_mentor_opt").joinpath("data/demo_squad.json"))
PAGE = resources.files("fm_mentor_opt").joinpath("static/index.html").read_text("utf-8")


def uids(group: dict) -> list[int]:
    return [m["uid"] for m in group["members"]]


def with_groups(squad: Squad, groups: list[MentoringGroup]) -> Squad:
    return squad.model_copy(update={"mentoring_groups": groups})


@pytest.mark.parametrize(
    ("label", "number", "position", "expected"),
    [
        ("", 8, 0, "Mentoring Group 8"),
        (None, 11, 3, "Mentoring Group 11"),
        ("TA Luka Vušković", 1, 0, "TA Luka Vušković"),
        ("", None, 2, "Mentoring Group 3"),
    ],
)
def test_a_group_goes_by_the_name_fm_shows(label, number, position, expected):
    assert fm_group_name(label, number, position) == expected


def test_groups_already_set_up_come_first_in_fms_order_under_fms_names():
    squad = load_json(DEMO)
    plan = build_report(with_groups(squad, []))["groups"]
    a, b = uids(plan[3]), uids(plan[1])
    fm = [
        MentoringGroup(label="Mentoring Group 11", member_uids=a, number=11),
        MentoringGroup(label="TA Marco", member_uids=b, number=4),
    ]
    r = build_report(with_groups(squad, fm))

    assert [g["name"] for g in r["groups"][:2]] == ["TA Marco", "Mentoring Group 11"]
    assert [sorted(uids(g)) for g in r["groups"][:2]] == [sorted(b), sorted(a)]
    assert all(g["already"] for g in r["groups"][:2])
    assert all(g["name"] is None and not g["already"] for g in r["groups"][2:])


def test_new_groups_are_listed_strongest_first():
    r = build_report(with_groups(load_json(DEMO), []))
    signals = [g["signal"] for g in r["groups"]]
    assert signals == sorted(signals, reverse=True)


def test_the_order_does_not_depend_on_the_order_the_solver_returns(monkeypatch):
    squad = load_json(DEMO)
    fm = [MentoringGroup(label="", member_uids=uids(build_report(squad)["groups"][2]), number=7)]
    squad = with_groups(squad, [g.model_copy(update={"label": "Mentoring Group 7"}) for g in fm])
    expected = build_report(squad)

    real_solve = report_module.solve

    def reversed_solve(*args, **kwargs) -> Plan:
        plan = real_solve(*args, **kwargs)
        return Plan(list(reversed(plan.groups)), plan.unassigned_mentees, plan.score)

    monkeypatch.setattr(report_module, "solve", reversed_solve)
    again = build_report(squad)

    assert [uids(g) for g in again["groups"]] == [uids(g) for g in expected["groups"]]
    assert [g["name"] for g in again["groups"]] == [g["name"] for g in expected["groups"]]
    assert [x["action"] for x in again["prospects"]["promote"]] == [
        x["action"] for x in expected["prospects"]["promote"]
    ]


def test_new_groups_are_referred_to_by_their_mentor():
    r = build_report(with_groups(load_json(DEMO), []))
    first = r["groups"][0]
    mentor = next(m["name"] for m in first["members"] if m["role"] == "mentor")
    assert first["ref"] == f"the new group with {mentor}"


def test_promotion_tips_name_the_group_without_a_plan_number():
    r = build_report(load_json(DEMO))
    actions = [x["action"] for x in r["prospects"]["promote"]]
    assert actions, "the demo squad has youth players worth promoting"
    refs = [g["ref"] for g in r["groups"]]
    for action in actions:
        assert "Group 1" not in action and "Group 2" not in action
        assert any(ref in action for ref in refs) or "start a new group" in action


def test_the_text_plan_uses_the_same_names():
    squad = load_json(DEMO)
    first = uids(build_report(squad)["groups"][0])
    fm = [MentoringGroup(label="TA Marco", member_uids=first, number=3)]
    text = plan_text(build_report(with_groups(squad, fm)))
    lines = text.splitlines()
    assert any(line.startswith("TA Marco: ") and "(already set up)" in line for line in lines)
    assert any(line.startswith("New group: ") for line in lines)
    assert not any(line.startswith("Group ") for line in lines)


def test_the_page_never_numbers_the_plans_own_groups():
    script = PAGE[PAGE.index("<script>") : PAGE.rindex("</script>")]
    assert "Group ${" not in script
