"""Mentoring-group optimizer.

Model
-----
A group passes on an influence-weighted average personality (its "signal"): high-influence
members dominate, and influence is squared so the hierarchy matters more than head count.
A mentee gains   priority * (signal - own quality)   (x1.1 if a mentor plays in the same unit).
A group's value is the sum of its mentees' gains; the plan's score is the sum over groups.

Constraints: each group has 3..max_group_size players (FM27 allows exactly 3), with
1..max_mentors_per_group mentors; nobody is in two groups; flagged players are never placed;
and no youngster is placed 2 or more above his group on Professionalism or Determination,
where those traits may slip (see traits.py). Every group value the search uses carries a large
penalty for each such youngster, and any that slips through is taken out at the end.

Search
------
1. For every possible number of groups k, seed k groups with the k best mentors. With groups
   of exactly three, also start from the best groups of three, taken greedily.
2. Greedily add mentees (highest priority first) where they gain most.
3. Repair groups below the minimum size, dissolving any that can't be filled.
4. Local search: move/swap mentees and mentors, and swap a youngster with a spare mentor (or a
   second mentor with a benched youngster), until no single change improves the score.
Keep the best start. Everything is sorted with uid tie-breaks, so results are deterministic.

Groups already set up in the save earn a bonus only when kept exactly as they are, so the plan
never leans on a group it says to break up. Together with a search that finds the best plan
from any start, that keeps a plan put while it's being followed: each group set up as listed
only adds to the plan's lead.
"""

from __future__ import annotations

import itertools
from collections.abc import Callable
from dataclasses import dataclass, field

from .audit import AuditReport, PlayerAudit
from .traits import PROTECTED, blocked_count, trait_risks

EPS = 1e-9


@dataclass
class Plan:
    groups: list[list[PlayerAudit]]
    unassigned_mentees: list[PlayerAudit] = field(default_factory=list)
    score: float = 0.0


# ---------------------------------------------------------------- scoring


def group_signal(members: list[PlayerAudit]) -> float:
    weights = [max(a.influence, 0.05) ** 2 for a in members]
    return sum(w * a.quality for w, a in zip(weights, members, strict=True)) / sum(weights)


def group_value(members: list[PlayerAudit]) -> float:
    if not members:
        return 0.0
    signal = group_signal(members)
    leader_units = {a.player.unit for a in members if a.mentee_priority == 0}
    value = 0.0
    for a in members:
        if a.mentee_priority > 0:
            affinity = 1.1 if a.player.unit in leader_units else 1.0
            value += a.mentee_priority * (signal - a.quality) * affinity
    return value


def plan_score(groups: list[list[PlayerAudit]]) -> float:
    return sum(group_value(g) for g in groups)


def score_existing(report: AuditReport, groups: list[list[int]]) -> float:
    """Score the groups currently set up in the save with the same model."""
    lookup = report.by_uid()
    return plan_score([[lookup[u] for u in g if u in lookup] for g in groups])


# ---------------------------------------------------------------- solver


def _is_mentor(a: PlayerAudit) -> bool:
    return a.role == "mentor"


def _mentor_count(g: list[PlayerAudit]) -> int:
    return sum(_is_mentor(a) for a in g)


GroupValue = Callable[[list[PlayerAudit]], float]

# Changing a group in FM is effort and can reset the relationship, so the plan only suggests
# changing a group that's already set up if it's clearly worth it. The bonus is for a group
# kept exactly as the save has it: the same senior and youngster with a new third player is
# still a change in FM, and counting it let a plan lean on a group it said to break up, then
# change its mind once you had.
KEEP_BONUS = 1.0

# Far more than any plan's value, so the search never trades the trait rule for a better score.
BLOCK_PENALTY = 1000.0


def keep_value(report: AuditReport, current: list[list[int]] | None, bonus: float) -> GroupValue:
    """group_value plus a bonus for each youngster in a group kept exactly as in the save."""
    exact = {frozenset(g) for g in current or [] if g}

    def value(g: list[PlayerAudit]) -> float:
        if not exact or not bonus or frozenset(a.uid for a in g) not in exact:
            return group_value(g)
        return group_value(g) + bonus * sum(1 for a in g if a.mentee_priority > 0)

    return value


def solve(
    report: AuditReport,
    max_group_size: int = 3,
    max_mentors_per_group: int = 2,
    min_group_size: int = 3,
    current: list[list[int]] | None = None,
    keep_bonus: float = KEEP_BONUS,
    remembered: list[list[int]] | None = None,
) -> Plan:
    """Best plan. With `current` (the save's groups), prefer keeping what's already set up;
    with `remembered` (the plan from the last visit), prefer keeping to that too."""
    mentors = sorted(report.with_role("mentor"), key=lambda a: (-a.quality * a.influence, a.uid))
    mentees = sorted(
        (a for a in report.with_role("mentee") if a.mentee_priority > 0),
        key=lambda a: (-a.mentee_priority, a.uid),
    )
    empty = Plan(groups=[], unassigned_mentees=mentees, score=0.0)
    if not mentors or not mentees or len(mentors) + len(mentees) < min_group_size:
        return empty

    kept = keep_value(report, [*(current or []), *(remembered or [])], keep_bonus)

    # A group's value depends only on who is in it, and the search revisits the same groups
    # many times (the market runs dozens of solves per search): work each one out once.
    values: dict[frozenset[int], float] = {}

    def gv(g: list[PlayerAudit]) -> float:
        key = frozenset(a.uid for a in g)
        v = values.get(key)
        if v is None:
            v = values[key] = kept(g) - BLOCK_PENALTY * blocked_count(g)
        return v

    limits = (max_group_size, max_mentors_per_group, min_group_size)
    candidates = [
        _build([[m] for m in mentors[:k]], mentors, mentees, gv, *limits)
        for k in range(1, min(len(mentors), len(mentees)) + 1)
    ]
    for start in (current, remembered):
        if start:
            candidates.append(
                _build(_seed_from(report, start, limits), mentors, mentees, gv, *limits)
            )
    if max_group_size == min_group_size == 3:
        seeds = _best_threes(mentors, mentees, gv, max_mentors_per_group)
        candidates.append(_build(seeds, mentors, mentees, gv, *limits))

    best, best_objective = empty, 0.0
    for plan in candidates:
        objective = sum(gv(g) for g in plan.groups)
        if plan.groups and objective > best_objective + EPS:
            best, best_objective = plan, objective
    return best


def _best_threes(
    mentors: list[PlayerAudit], mentees: list[PlayerAudit], gv: GroupValue, max_mentors: int
) -> list[list[PlayerAudit]]:
    """The best groups of three that don't share a player, best first: a start the k-mentor
    seeds can miss, as when a youngster who'd gain little is better left out for a mentor."""
    threes = [[m, a, b] for m in mentors for a, b in itertools.combinations(mentees, 2)]
    if max_mentors >= 2:
        threes += [[m, n, y] for m, n in itertools.combinations(mentors, 2) for y in mentees]
    scored = sorted(
        ((gv(t), sorted(a.uid for a in t), t) for t in threes), key=lambda s: (-s[0], s[1])
    )
    used: set[int] = set()
    seeds = []
    for value, _, t in scored:
        if value <= EPS:
            break
        if any(a.uid in used for a in t):
            continue
        seeds.append(t)
        used.update(a.uid for a in t)
    return seeds


def _seed_from(
    report: AuditReport, current: list[list[int]], limits: tuple[int, int, int]
) -> list[list[PlayerAudit]]:
    """The save's groups, minus anyone the plan can't use (flagged, too old to mentor...)."""
    max_size, max_mentors, _ = limits
    lookup = report.by_uid()
    seeds, used = [], set()
    for g in current:
        members = [
            lookup[u]
            for u in g
            if u in lookup
            and u not in used
            and lookup[u].role in ("mentor", "mentee")
            and (lookup[u].role == "mentor" or lookup[u].mentee_priority > 0)
        ]
        mentors = [a for a in members if _is_mentor(a)][:max_mentors]
        if not mentors:
            continue
        group = (mentors + [a for a in members if not _is_mentor(a)])[:max_size]
        used.update(a.uid for a in group)
        seeds.append(group)
    return seeds


def _build(
    groups: list[list[PlayerAudit]],
    mentors: list[PlayerAudit],
    mentees: list[PlayerAudit],
    gv: GroupValue,
    max_size: int,
    max_mentors: int,
    min_size: int,
) -> Plan:
    groups = [list(g) for g in groups]
    placed = {a.uid for g in groups for a in g}
    spare = [m for m in mentors if m.uid not in placed]
    pool: list[PlayerAudit] = []

    # 2. greedy placement of everyone not already in a group
    for m in (m for m in mentees if m.uid not in placed):
        target, best_gain = None, EPS
        for g in groups:
            if len(g) < max_size:
                gain = gv([*g, m]) - gv(g)
                if gain > best_gain:
                    target, best_gain = g, gain
        (target if target is not None else pool).append(m)

    # 3. repair groups that are too small
    for g in groups:
        while len(g) < min_size:
            options = list(pool)
            if _mentor_count(g) < max_mentors:
                options += spare
            if not options:
                break
            pick = max(options, key=lambda c: (gv([*g, c]) - gv(g), -c.uid))
            g.append(pick)
            (spare if _is_mentor(pick) else pool).remove(pick)
    for g in [g for g in groups if len(g) < min_size]:
        groups.remove(g)
        for a in g:
            (spare if _is_mentor(a) else pool).append(a)
    pool.sort(key=lambda a: (-a.mentee_priority, a.uid))
    spare.sort(key=lambda a: (-a.quality * a.influence, a.uid))

    # 4. local search
    for _ in range(500):
        if not _improve_once(groups, pool, spare, gv, max_size, max_mentors, min_size):
            break

    if _drop_blocked(groups, pool, spare, min_size):  # the backstop moved someone: refill
        for _ in range(500):
            if not _improve_once(groups, pool, spare, gv, max_size, max_mentors, min_size):
                break
        _drop_blocked(groups, pool, spare, min_size)
    return Plan(groups=groups, unassigned_mentees=pool, score=plan_score(groups))


def _drop_blocked(
    groups: list[list[PlayerAudit]],
    pool: list[PlayerAudit],
    spare: list[PlayerAudit],
    min_size: int,
) -> bool:
    """Take out any youngster the trait rule forbids; dissolve a group left too small.
    Returns True when anything changed."""
    changed = False
    for g in list(groups):
        while True:
            bad = [r.uid for r in trait_risks(g) if r.trait in PROTECTED]
            if not bad:
                break
            out = next(a for a in g if a.uid == bad[0])
            g.remove(out)  # one at a time: the group's level moves with each change
            pool.append(out)
            changed = True
        if len(g) < min_size or not any(_is_mentor(a) for a in g):
            changed = True
            groups.remove(g)
            for a in g:
                (spare if _is_mentor(a) else pool).append(a)
    pool.sort(key=lambda a: (-a.mentee_priority, a.uid))
    spare.sort(key=lambda a: (-a.quality * a.influence, a.uid))
    return changed


def _improve_once(groups, pool, spare, gv, max_size, max_mentors, min_size) -> bool:
    """Apply the first single change that improves the score. Returns False at a local optimum."""

    def better(old_groups, new_groups) -> bool:
        return sum(gv(g) for g in new_groups) > sum(gv(g) for g in old_groups) + EPS

    for gi, g in enumerate(groups):
        for a in list(g):
            mentee = not _is_mentor(a)
            # move a mentee to another group, or out of mentoring entirely
            if mentee and len(g) > min_size:
                without = [x for x in g if x is not a]
                for h in groups[gi + 1 :] + groups[:gi]:
                    if len(h) < max_size and better([g, h], [without, [*h, a]]):
                        g.remove(a)
                        h.append(a)
                        return True
                if better([g], [without]):
                    g.remove(a)
                    pool.append(a)
                    return True
            # swap with a member of another group (same kind: mentee<->mentee, mentor<->mentor)
            for h in groups[gi + 1 :]:
                for b in list(h):
                    if _is_mentor(b) != _is_mentor(a):
                        continue
                    new_g = [b if x is a else x for x in g]
                    new_h = [a if x is b else x for x in h]
                    if better([g, h], [new_g, new_h]):
                        g[g.index(a)] = b
                        h[h.index(b)] = a
                        return True
            # swap with someone not currently in a group
            bench = spare if _is_mentor(a) else pool
            for b in list(bench):
                new_g = [b if x is a else x for x in g]
                if better([g], [new_g]):
                    g[g.index(a)] = b
                    bench[bench.index(b)] = a
                    return True
            # drop a second mentor
            if not mentee and _mentor_count(g) > 1 and len(g) > min_size:
                without = [x for x in g if x is not a]
                if better([g], [without]):
                    g.remove(a)
                    spare.append(a)
                    return True

        # add someone from the bench
        if len(g) < max_size:
            bench = list(pool) + (list(spare) if _mentor_count(g) < max_mentors else [])
            for b in bench:
                if better([g], [[*g, b]]):
                    g.append(b)
                    (spare if _is_mentor(b) else pool).remove(b)
                    return True

    # swap with someone of the other kind who isn't in a group, within the mentor limits: a
    # spare mentor for a youngster who gains little, or a benched youngster for a second mentor
    for g in groups:
        mentors_in = _mentor_count(g)
        for a in list(g):
            if not _is_mentor(a) and mentors_in < max_mentors:
                bench, back = spare, pool
            elif _is_mentor(a) and mentors_in > 1:
                bench, back = pool, spare
            else:
                continue
            for b in list(bench):
                new_g = [b if x is a else x for x in g]
                if better([g], [new_g]):
                    g[g.index(a)] = b
                    bench.remove(b)
                    back.append(a)
                    return True

    # open a new group: a spare mentor with the benched youngsters who'd gain most. Without it,
    # a group the trait rule forced apart is never rebuilt from other players.
    best: tuple[float, list[PlayerAudit]] | None = None
    if min_size >= 2:
        for m in spare:
            for others in itertools.combinations(pool, min_size - 1):
                new = [m, *others]
                value = gv(new)
                if value > EPS and (best is None or value > best[0] + EPS):
                    best = (value, new)
    if best is not None:
        groups.append(best[1])
        spare.remove(best[1][0])
        for a in best[1][1:]:
            pool.remove(a)
        return True

    # hand a group to a spare mentor and build a new group around the mentor it frees: two
    # changes that each look worse alone, as when the trait rule keeps a youngster from one
    # mentor but not another
    if min_size >= 2 and spare and len(pool) >= min_size - 1:
        around: dict[int, list[PlayerAudit] | None] = {}
        for g in groups:
            for a in [x for x in g if _is_mentor(x)]:
                if a.uid not in around:
                    starts = [[a, *o] for o in itertools.combinations(pool, min_size - 1)]
                    good = [h for h in starts if gv(h) > EPS]
                    around[a.uid] = max(good, key=gv) if good else None
                new_h = around[a.uid]
                if new_h is None:
                    continue
                for b in spare:
                    new_g = [b if x is a else x for x in g]
                    if better([g], [new_g, new_h]):
                        g[g.index(a)] = b
                        spare.remove(b)
                        groups.append(list(new_h))
                        for y in new_h[1:]:
                            pool.remove(y)
                        return True
    return False
