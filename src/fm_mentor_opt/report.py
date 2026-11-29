"""Turn a squad into one JSON-ready analysis, shared by the web UI and `analyze --json`."""

from __future__ import annotations

from typing import Any

from .audit import AuditConfig, PlayerAudit, audit_squad
from .market import MarketResult
from .models import Squad
from .prospects import action_text, assess_prospects
from .solver import group_signal, group_value, score_existing, solve


def _player(a: PlayerAudit) -> dict[str, Any]:
    p = a.player
    pers = p.personality
    return {
        "uid": p.uid,
        "name": p.name,
        "age": p.age,
        "unit": p.unit,
        "role": a.role,
        "quality": a.quality,
        "influence": a.influence,
        "priority": a.mentee_priority,
        "determination": p.determination,
        "professionalism": pers.professionalism if pers else None,
        "ambition": pers.ambition if pers else None,
        "controversy": pers.controversy if pers else None,
        "personality_known": pers is not None,
        "flags": a.flags,
    }


def coverage(groups: list[list[PlayerAudit]]) -> dict[str, Any]:
    """How many mentees sit in a group, and how far above them their group's personality is."""
    lifts = [group_signal(g) - a.quality for g in groups if g for a in g if a.role == "mentee"]
    return {
        "mentored": len(lifts),
        "avg_lift": round(sum(lifts) / len(lifts), 2) if lifts else None,
    }


def build_report(
    squad: Squad,
    max_mentee_age: int = 21,
    min_mentor_age: int = 24,
    max_group_size: int = 3,
) -> dict[str, Any]:
    cfg = AuditConfig(max_mentee_age=max_mentee_age, min_mentor_age=min_mentor_age)
    report = audit_squad(squad, cfg)
    current_uids = [g.member_uids for g in squad.mentoring_groups]
    plan = solve(report, max_group_size=max_group_size, current=current_uids)
    lookup = report.by_uid()
    existing = [set(g) for g in current_uids]
    together = {u: set(g) for g in current_uids for u in g}

    groups = []
    for g in plan.groups:
        signal = group_signal(g)
        uids = {a.uid for a in g}
        members = sorted(
            g,
            key=lambda a: (
                a.role != "mentor",
                -(a.influence if a.role == "mentor" else a.mentee_priority),
                a.uid,
            ),
        )
        groups.append(
            {
                "already": any(uids == e for e in existing),  # this exact group is in the save
                "value": round(group_value(g), 2),
                "signal": round(signal, 2),
                "members": [
                    _player(a)
                    | {
                        "lift": None if a.role == "mentor" else round(signal - a.quality, 2),
                        "stays": bool(together.get(a.uid, set()) & (uids - {a.uid})),
                    }
                    for a in members
                ],
            }
        )

    current = []
    current_members = []
    for g in squad.mentoring_groups:
        known = [lookup[u] for u in g.member_uids if u in lookup]
        current_members.append(known)
        current.append(
            {
                "label": g.label,
                "value": round(group_value(known), 2) if known else 0.0,
                "members": [_player(a) for a in known],
                "missing": len(g.member_uids) - len(known),
            }
        )

    prospects = assess_prospects(squad, report, plan, cfg, max_group_size)

    def prospect_json(x) -> dict[str, Any]:
        o = x.placement
        return _player(x.audit) | {
            "verdict": x.verdict,
            "reason": x.reason,
            "flags": x.flags,
            "action": action_text(x, plan),
            "lift": round(o.lift, 2) if o else None,
            "gain": round(o.gain, 2) if o else None,
            "current_ability": x.player.current_ability,
            "potential_ability": x.player.potential_ability,
        }

    return {
        "club": squad.club_name,
        "notes": squad.notes,
        "settings": {
            "max_mentee_age": max_mentee_age,
            "min_mentor_age": min_mentor_age,
            "max_group_size": max_group_size,
        },
        "left_out": squad.left_out,
        "counts": {
            "players": len(report.players),
            "mentors": len(report.with_role("mentor")),
            "mentees": len(report.with_role("mentee")),
            "flagged": len(report.with_role("flagged")),
            "unreadable": sum(not a.player.personality for a in report.players),
        },
        "score": {
            "current": (
                round(score_existing(report, [g.member_uids for g in squad.mentoring_groups]), 2)
                if squad.mentoring_groups
                else None
            ),
            "recommended": round(plan.score, 2),
        },
        "coverage": {
            "current": coverage(current_members) if squad.mentoring_groups else None,
            "recommended": coverage(plan.groups),
        },
        "flagged": [
            _player(a) for a in sorted(report.with_role("flagged"), key=lambda a: -a.influence)
        ],
        "groups": groups,
        "unplaced": [_player(a) for a in plan.unassigned_mentees],
        "prospects": {
            "promote": [prospect_json(x) for x in prospects if x.verdict == "promote"],
            "fine": [prospect_json(x) for x in prospects if x.verdict == "fine"],
            "skip": [prospect_json(x) for x in prospects if x.verdict == "skip"],
            "read": len(squad.prospects),  # youth/reserve players found, before the age filter
        },
        "current_groups": current,
        "squad": [_player(a) for a in sorted(report.players, key=lambda a: (-a.influence, a.uid))],
    }


def market_json(result: MarketResult) -> dict[str, Any]:
    """The market search, ready for the web page or `market --json`."""

    def signing(s) -> dict[str, Any]:
        c = s.candidate
        signal = group_signal(s.group) if s.group else None
        return _player(s.audit) | {
            "club": c.club_name,
            "free_agent": c.free_agent,
            "fee": c.fee,
            "wage": c.wage,
            "contract_end": c.contract_end.isoformat() if c.contract_end else None,
            "current_ability": c.player.current_ability,
            "gain": s.gain,
            "squad_role": s.role,
            "best_value": s.best_value,
            "mentees": [
                {
                    "name": a.player.name,
                    "age": a.player.age,
                    "unit": a.player.unit,
                    "lift": round(signal - a.quality, 2),
                }
                for a in s.mentees
            ],
            "co_mentors": [a.player.name for a in s.co_mentors],
        }

    return {
        "signings": [signing(s) for s in result.signings],
        "base_score": result.base_score,
        "searched": result.searched,
        "suitable": result.suitable,
        "affordable": result.affordable,
        "budget": {"transfer": result.transfer_budget, "wage": result.wage_budget},
    }
