"""Search the transfer market for a mentor your squad is missing.

Uses the same model as the rest of the app. A signing is worth what he adds to the best
mentoring plan:

    gain = plan score with him - plan score without him

So a great personality adds nothing to a squad that already has enough good mentors. He adds
a lot where young players are left without a group, or stuck with a weak one.

How much say a new signing has is estimated the way the audit does it for everyone else, from
his age, reputation and leadership, the role his ability would earn him in your squad, and no
time at the club yet. Newcomers start low in the dressing room, so the model is cautious.

Every player in the database is checked cheaply first, then the most promising few dozen are
run through the full group planner.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .audit import (
    AuditConfig,
    AuditReport,
    PlayerAudit,
    audit_squad,
    influence_scores,
    personality_quality,
    personality_red_flags,
)
from .models import Market, MarketPlayer, Player, Squad
from .solver import group_value, solve

MAX_AGE = 34  # older than this and he may retire before the mentoring pays off
REPUTATION_REACH = 1.15  # skip players far more famous than anyone at your club
SHORTLIST = 40  # how many go through the full planner
SHOW = 10
MIN_GAIN = 0.05
BEST_VALUE_SHARE = 0.6  # "best value": cheapest signing that gets this share of the top gain


@dataclass
class Signing:
    candidate: MarketPlayer
    audit: PlayerAudit
    gain: float
    role: str  # "regular", "rotation" or "backup": where his ability puts him in your squad
    group: list[PlayerAudit] = field(default_factory=list)  # his group in the new plan
    best_value: bool = False

    @property
    def player(self) -> Player:
        return self.candidate.player

    @property
    def mentees(self) -> list[PlayerAudit]:
        return [a for a in self.group if a.role != "mentor"]

    @property
    def co_mentors(self) -> list[PlayerAudit]:
        return [a for a in self.group if a.role == "mentor" and a.uid != self.player.uid]


@dataclass
class MarketResult:
    signings: list[Signing]
    base_score: float
    searched: int  # players read from the save
    suitable: int  # good enough personality to mentor
    affordable: int  # ... and within budget and reach
    transfer_budget: int | None
    wage_budget: int | None


def worth_considering(p: Player, cfg: AuditConfig) -> bool:
    """Cheap first check, run on every player in the database: would he be a good mentor?"""
    if p.personality is None or p.age < cfg.min_mentor_age:
        return False
    quality = personality_quality(p, cfg)
    return quality >= cfg.min_mentor_quality and not personality_red_flags(p, quality, cfg)


def expected_role(p: Player, squad: Squad) -> str:
    """Where his current ability would put him in your first team."""
    better = sum(1 for x in squad.players if x.current_ability > p.current_ability)
    if better < 11:
        return "regular"
    if better < 18:
        return "rotation"
    return "backup"


def _quick_estimate(a: PlayerAudit, plan_groups, spare_mentees, max_group_size) -> float:
    """Best single change he'd make to the current plan, without re-planning everything."""
    best = 0.0
    for g in plan_groups:
        before = group_value(g)
        mentors = [m for m in g if m.role == "mentor"]
        for m in mentors:  # take this mentor's place
            best = max(best, group_value([a if x is m else x for x in g]) - before)
        if len(g) < max_group_size and len(mentors) < 2:
            best = max(best, group_value([*g, a]) - before)
    if spare_mentees:  # a new group with youngsters who have none
        ranked = sorted(
            spare_mentees, key=lambda m: (-m.mentee_priority * (a.quality - m.quality), m.uid)
        )
        best = max(best, group_value([a, *ranked[: max_group_size - 1]]))
    return best


def search_market(
    squad: Squad,
    market: Market,
    cfg: AuditConfig | None = None,
    transfer_budget: int | None = None,
    wage_budget: int | None = None,
    max_group_size: int = 3,
    max_age: int = MAX_AGE,
    remembered: list[list[int]] | None = None,
) -> MarketResult:
    """The signings that would improve your mentoring most, within budget. Best first.
    `remembered` is the last visit's plan, so the base plan is the one the app shows."""
    cfg = cfg or AuditConfig()
    report = audit_squad(squad, cfg)
    current = [g.member_uids for g in squad.mentoring_groups]
    plan = solve(report, max_group_size=max_group_size, current=current, remembered=remembered)
    ours = {p.uid for p in squad.players} | {p.uid for p in squad.prospects}
    reach = max((p.reputation for p in squad.players), default=0) * REPUTATION_REACH

    suitable = affordable = 0
    shortlist: list[tuple[float, MarketPlayer, PlayerAudit, str]] = []
    for c in market.candidates:
        p = c.player
        if p.uid in ours or p.age > max_age or not worth_considering(p, cfg):
            continue
        suitable += 1
        if c.fee is None:  # no transfer value in the save: can't tell if he's affordable
            continue
        if transfer_budget is not None and c.fee > transfer_budget:
            continue
        if wage_budget is not None and c.wage is not None and c.wage > wage_budget:
            continue
        if reach and p.reputation > reach:
            continue
        affordable += 1
        role = expected_role(p, squad)
        joined = p.model_copy(update={"squad_status": role, "years_at_club": 0.0})
        influence = influence_scores([*squad.players, joined])[-1]
        if influence < cfg.min_mentor_influence:
            continue  # wouldn't have enough say in the dressing room yet
        a = PlayerAudit(
            player=joined,
            quality=personality_quality(p, cfg),
            influence=influence,
            mentee_priority=0.0,
            role="mentor",
        )
        estimate = _quick_estimate(a, plan.groups, plan.unassigned_mentees, max_group_size)
        if estimate > 0:
            shortlist.append((estimate, c, a, role))

    shortlist.sort(key=lambda s: (-s[0], s[1].fee or 0, s[1].player.uid))
    signings = []
    for _, c, a, role in shortlist[:SHORTLIST]:
        with_him = AuditReport(report.club_name, [*report.players, a], cfg)
        new_plan = solve(
            with_him, max_group_size=max_group_size, current=current, remembered=remembered
        )
        gain = new_plan.score - plan.score
        if gain < MIN_GAIN:
            continue
        group = next((g for g in new_plan.groups if any(x.uid == a.uid for x in g)), [])
        signings.append(Signing(c, a, round(gain, 2), role, group))

    signings.sort(key=lambda s: (-s.gain, s.candidate.fee or 0, s.player.uid))
    signings = signings[:SHOW]
    if len(signings) > 1:
        good = [s for s in signings if s.gain >= signings[0].gain * BEST_VALUE_SHARE]
        cheapest = min(good, key=lambda s: (s.candidate.fee or 0, -s.gain))
        if cheapest is not signings[0] and (cheapest.candidate.fee or 0) < (
            signings[0].candidate.fee or 0
        ):
            cheapest.best_value = True

    return MarketResult(
        signings=signings,
        base_score=round(plan.score, 2),
        searched=market.searched,
        suitable=suitable,
        affordable=affordable,
        transfer_budget=transfer_budget,
        wage_budget=wage_budget,
    )
