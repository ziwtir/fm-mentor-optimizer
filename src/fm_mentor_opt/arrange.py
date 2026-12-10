"""Put a plan's groups in a steady order and name them the way FM does.

FM lists a club's mentoring groups by number and shows each one under the label the manager
typed, or "Mentoring Group N" when there isn't one. The plan follows FM: groups already set up
come first, in FM's order and under FM's names, then the new groups, strongest first.

The solver's own order changes whenever the groups in the save do, so numbering the plan's
groups 1, 2, 3 in that order made a reload after setting some of them up renumber the rest,
and its "Group 8" could be FM's Mentoring Group 8 or the plan's eighth group. New groups
therefore get no number: steps say "New group", and anything that points at one names its
mentor ("the new group with Marco Vell").
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from .audit import PlayerAudit
from .models import MentoringGroup, fm_group_name
from .solver import group_signal

__all__ = ["Arranged", "arrange", "fm_group_name", "group_names", "lead_mentor"]


def lead_mentor(group: Sequence[PlayerAudit]) -> PlayerAudit:
    """The mentor a group is known by: the one with the most say (the first one listed)."""
    mentors = [a for a in group if a.role == "mentor"] or list(group)
    return min(mentors, key=lambda a: (-a.influence, a.uid))


@dataclass(frozen=True)
class Arranged:
    groups: list[list[PlayerAudit]]
    names: list[str | None]  # FM's name for a group already set up; None for a new one
    refs: list[str]  # how a sentence points at each group


def arrange(groups: Sequence[list[PlayerAudit]], current: Sequence[MentoringGroup]) -> Arranged:
    """The plan's groups in FM's order, set-up ones first, each with its name and reference."""
    fm_order: dict[frozenset[int], tuple[bool, int, int]] = {}
    for position, g in enumerate(current):
        number = g.number if g.number is not None else 0
        fm_order.setdefault(frozenset(g.member_uids), (g.number is None, number, position))

    set_up: list[tuple[tuple[bool, int, int], list[PlayerAudit]]] = []
    new: list[list[PlayerAudit]] = []
    for g in groups:
        order = fm_order.get(frozenset(a.uid for a in g))
        if order is None:
            new.append(g)
        else:
            set_up.append((order, g))
    set_up.sort(key=lambda t: t[0])
    new.sort(
        key=lambda g: (
            -round(group_signal(g), 6),
            lead_mentor(g).player.name.casefold(),
            sorted(a.uid for a in g),
        )
    )

    ordered = [g for _, g in set_up] + new
    names, refs = group_names(ordered, current)
    return Arranged(ordered, names, refs)


def group_names(
    groups: Sequence[list[PlayerAudit]], current: Sequence[MentoringGroup]
) -> tuple[list[str | None], list[str]]:
    """Each group's FM name (None if it isn't set up) and how a sentence points at it, in the
    order given. Use arrange() for the plan's own order; this is for a plan kept as it is."""
    fm_names: dict[frozenset[int], str] = {}
    for position, g in enumerate(current):
        fm_names.setdefault(frozenset(g.member_uids), fm_group_name(g.label, g.number, position))
    names = [fm_names.get(frozenset(a.uid for a in g)) for g in groups]
    refs = [
        name if name is not None else f"the new group with {lead_mentor(g).player.name}"
        for g, name in zip(groups, names, strict=True)
    ]
    return names, refs
