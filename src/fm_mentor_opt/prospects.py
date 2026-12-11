"""Which youth and reserve players are worth promoting to the first team for mentoring.

FM only mentors first-team players, so a U18 or U21 player has to be moved up to join a
group. Moving every promising youngster up isn't practical, so this ranks them by what a
group would actually do for them, with the same model the solver uses:

    gain = mentee priority * (group personality - their personality)   (x1.1 same unit)

A youngster is worth promoting when that gain is meaningful and there's a place for them:
a spare mentor to start a new group with, a group with room, or a weaker-gaining mentee
they'd replace. Youngsters whose personality is already strong are "fine where they are".
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

from .audit import (
    AuditConfig,
    AuditReport,
    PlayerAudit,
    mentee_priority,
    personality_quality,
    personality_red_flags,
)
from .models import Squad
from .solver import Plan, group_signal
from .traits import blocked_count

STRONG_PERSONALITY = 14.0  # at or above this, mentoring adds little
MIN_GAIN = 2.0  # promoting costs a youngster his youth-team football, so the bar is high
REPLACE_MARGIN = 1.25  # to bump a first-team mentee, gain clearly more than they do
MIN_ROOM = 30  # potential minus current ability: below this there's little left to develop
SAME_UNIT_BONUS = 1.1
EPS = 1e-9


@dataclass
class Placement:
    gain: float
    lift: float
    group: int | None = None  # index into plan.groups, or None for a new group
    mentor: PlayerAudit | None = None  # the spare mentor, for a new group
    replaces: PlayerAudit | None = None  # the mentee whose place they'd take
    third: str | None = None  # new group of two: who could make it up to three


@dataclass
class Prospect:
    audit: PlayerAudit
    verdict: str  # "promote", "fine" (strong personality) or "skip"
    reason: str
    placement: Placement | None = None
    flags: list[str] = field(default_factory=list)

    @property
    def player(self):
        return self.audit.player


def _gain(a: PlayerAudit, signal: float, units: set[str]) -> tuple[float, float]:
    lift = signal - a.quality
    bonus = SAME_UNIT_BONUS if a.player.unit in units else 1.0
    return a.mentee_priority * lift * bonus, lift


def _options(
    a: PlayerAudit, plan: Plan, spare: list[PlayerAudit], max_group_size: int
) -> list[Placement]:
    """Every place this youngster could go, best first."""
    options = []
    for gi, g in enumerate(plan.groups):
        units = {m.player.unit for m in g if m.role == "mentor"}
        signal = group_signal(g)
        gain, lift = _gain(a, signal, units)
        if len(g) < max_group_size:
            if not blocked_count([*g, a]):  # never where his Professionalism or Determination slips
                options.append(Placement(gain, lift, group=gi))
            continue
        # Group full: only worth it if they'd gain more than the mentee they'd replace.
        mentees = [m for m in g if m.role != "mentor"]
        if not mentees:
            continue
        weakest = min(mentees, key=lambda m: (_gain(m, signal, units)[0], m.uid))
        if blocked_count([*(m for m in g if m is not weakest), a]):
            continue
        if gain > _gain(weakest, signal, units)[0] * REPLACE_MARGIN + EPS:
            options.append(Placement(gain, lift, group=gi, replaces=weakest))
    for m in spare:  # a mentor with no group yet: a new group around them
        if blocked_count([m, a]):
            continue
        gain, lift = _gain(a, m.quality, {m.player.unit})
        options.append(Placement(gain, lift, mentor=m))
    return sorted(options, key=lambda o: -o.gain)


def _why(a: PlayerAudit) -> str:
    p = a.player
    if p.potential_ability is not None and p.potential_ability - p.current_ability >= 60:
        return "Lots of potential still to come"
    if p.potential_ability is not None:
        return "Room to grow"
    return "Young, with time to develop"


def assess_prospects(
    squad: Squad,
    report: AuditReport,
    plan: Plan,
    cfg: AuditConfig,
    max_group_size: int = 3,
) -> list[Prospect]:
    """Rank the club's youth and reserve players for promotion. Best candidates first."""
    placed = {a.uid for g in plan.groups for a in g}
    spare = sorted(
        (a for a in report.with_role("mentor") if a.uid not in placed),
        key=lambda a: (-a.quality, a.uid),
    )

    audits = []
    for p in squad.prospects:
        if p.age > cfg.max_mentee_age:
            continue
        quality = personality_quality(p, cfg)
        audits.append(
            PlayerAudit(
                player=p,
                quality=quality,
                influence=0.05,  # a youngster has next to no say in the dressing room
                mentee_priority=mentee_priority(p, quality, cfg),
                role="mentee",
                flags=personality_red_flags(p, quality, cfg),
            )
        )

    results: list[Prospect] = []
    candidates = []
    for a in audits:
        if a.quality >= STRONG_PERSONALITY:
            results.append(
                Prospect(
                    a,
                    "fine",
                    f"Already a strong personality ({a.quality:.1f}/20). "
                    "Mentoring wouldn't add much.",
                )
            )
            continue
        p = a.player
        if p.potential_ability is not None and p.potential_ability - p.current_ability < MIN_ROOM:
            results.append(
                Prospect(a, "skip", "Close to his potential already, so not worth promoting.")
            )
            continue
        options = _options(a, plan, spare, max_group_size)
        candidates.append((a, options))

    # Hand out places greedily, biggest gain first, so two youngsters never get the same spot.
    candidates.sort(key=lambda c: (-(c[1][0].gain if c[1] else 0.0), c[0].uid))
    free = {gi: max_group_size - len(g) for gi, g in enumerate(plan.groups)}
    new_group_room = {m.uid: max_group_size - 1 for m in spare}
    replaced: set[int] = set()
    for a, options in candidates:
        chosen = None
        for o in options:
            if o.gain < MIN_GAIN:
                break
            if o.mentor is not None:
                if new_group_room[o.mentor.uid] > 0:
                    new_group_room[o.mentor.uid] -= 1
                    chosen = o
            elif o.replaces is not None:
                if o.replaces.uid not in replaced:
                    replaced.add(o.replaces.uid)
                    chosen = o
            elif free.get(o.group, 0) > 0:
                free[o.group] -= 1
                chosen = o
            if chosen:
                break
        if chosen:
            results.append(Prospect(a, "promote", _why(a), chosen, a.flags))
        elif options and options[0].gain >= MIN_GAIN:
            results.append(
                Prospect(a, "skip", "Would gain, but every group place is better used already.")
            )
        else:
            results.append(Prospect(a, "skip", "No group would change their personality much."))

    _complete_new_groups(results, plan)

    order = {"promote": 0, "fine": 1, "skip": 2}
    results.sort(
        key=lambda r: (
            order[r.verdict],
            -(r.placement.gain if r.placement else 0.0),
            -(r.player.potential_ability or 0),
            r.player.uid,
        )
    )
    return results


def _complete_new_groups(results: list[Prospect], plan: Plan) -> None:
    """FM groups need three players. A spare mentor with one youngster needs one more."""
    by_mentor: dict[int, list[Prospect]] = {}
    for r in results:
        if r.verdict == "promote" and r.placement.mentor is not None:
            by_mentor.setdefault(r.placement.mentor.uid, []).append(r)
    spare_mentees = [a for a in plan.unassigned_mentees]
    for group in by_mentor.values():
        if len(group) >= 2:
            continue
        r = group[0]
        # never a youngster the trait rule holds back: he's often why he's unplaced
        fits = [t for t in spare_mentees if not blocked_count([r.placement.mentor, r.audit, t])]
        if fits:
            spare_mentees.remove(fits[0])
            r.placement.third = fits[0].player.name
        else:
            r.placement.third = "another young player"


def action_text(p: Prospect, plan: Plan, refs: Sequence[str]) -> str | None:
    """What to do in the game, in plain words.

    `refs` says how to point at each of the plan's groups, in plan.groups order: FM's name for
    one already set up, "the new group with <mentor>" otherwise (arrange.group_names).
    """
    o = p.placement
    if o is None:
        return None
    if o.mentor is not None:
        third = f" and {o.third}" if o.third else ""
        return f"Promote, then start a new group with {o.mentor.player.name}{third}"
    if o.replaces is not None:
        return f"Promote, then take {o.replaces.player.name}'s place in {refs[o.group]}"
    return f"Promote, then add to {refs[o.group]}"
