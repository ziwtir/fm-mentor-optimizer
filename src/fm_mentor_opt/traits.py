"""Traits a youngster may lose in his mentoring group.

A group pulls each member's personality towards its level. On a single trait that level is
worked out the way the solver works out the group's personality: an average weighted by each
member's influence, squared. A youngster 2 or more above it on a trait that matters may see
that trait slip. Professionalism and Determination matter most, so the solver never places a
youngster where either would; Ambition only gets a warning.

These are the app's assumptions from community testing, not figures SI publishes.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from .audit import PlayerAudit
from .models import Player

WATCHED: tuple[str, ...] = ("professionalism", "determination", "ambition")
PROTECTED: tuple[str, ...] = ("professionalism", "determination")
SLIP = 2


@dataclass(frozen=True)
class TraitRisk:
    uid: int
    name: str
    trait: str
    own: int
    group: int  # the group's level, rounded half up


def trait_value(p: Player, trait: str) -> int | None:
    """The player's value for a trait; None when his hidden personality couldn't be read."""
    if trait == "determination":
        return p.determination  # a visible attribute, always known
    return getattr(p.personality, trait) if p.personality is not None else None


def trait_level(members: Sequence[PlayerAudit], trait: str) -> float | None:
    """The group's level on a trait, skipping members whose value isn't known.

    None when no mentor's value is known: the level would then come from the youngsters alone.
    """
    values = [(a, trait_value(a.player, trait)) for a in members]
    if not any(v is not None for a, v in values if a.role == "mentor"):
        return None
    known = [(max(a.influence, 0.05) ** 2, v) for a, v in values if v is not None]
    return sum(w * v for w, v in known) / sum(w for w, _ in known)


def trait_risks(
    members: Sequence[PlayerAudit], traits: tuple[str, ...] = WATCHED
) -> list[TraitRisk]:
    """Each youngster's traits (watched ones by default) 2 or more above the group's level."""
    levels = {t: trait_level(members, t) for t in traits}
    risks = []
    for a in members:
        if a.mentee_priority <= 0:
            continue
        for trait in traits:
            own, level = trait_value(a.player, trait), levels[trait]
            if own is None or level is None:
                continue
            group = int(level + 0.5)
            if own - group >= SLIP:
                risks.append(TraitRisk(a.uid, a.player.name, trait, own, group))
    return risks


def blocked_count(members: Sequence[PlayerAudit]) -> int:
    """How many youngsters in the group break the rule on Professionalism or Determination."""
    return len({r.uid for r in trait_risks(members, PROTECTED)})


def risk_text(r: TraitRisk) -> str:
    return (
        f"{r.name}'s {r.trait.capitalize()} ({r.own}) is well above his group's ({r.group}), "
        "so it may slip."
    )
