"""Turn a squad into one JSON-ready analysis, shared by the web UI and `analyze --json`."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import asdict, replace
from datetime import date, datetime
from typing import Any

from . import __version__
from .arrange import arrange, fm_group_name
from .audit import INFLUENCE_WEIGHTS, AuditConfig, PlayerAudit, audit_squad, influence_parts
from .home import home_section
from .market import MarketResult
from .models import Player, Squad
from .plan_memory import (
    RememberedMember,
    RememberedPlan,
    group_key,
    groups_done,
    plan_changes,
    plan_moves,
)
from .prospects import action_text, assess_prospects
from .solver import Plan, group_signal, group_value, score_existing, solve
from .traits import PROTECTED, risk_text, trait_risks

UNIT_NAMES = {"GK": "Goalkeeper", "DEF": "Defender", "MID": "Midfielder", "ATT": "Attacker"}
MIN_SEASON_MINUTES = 450  # before the busiest player has 5 full games, it's too early to judge


def boost_word(lift: float | None) -> str:
    """How much a group would lift a youngster's personality, in words. Shared with the page."""
    if lift is None:
        return "–"
    if lift >= 5:
        return "Big boost"
    if lift >= 3:
        return "Good boost"
    if lift >= 1:
        return "Small boost"
    if lift > -1:
        return "Little change"
    return "Held back"


def strength_word(level: float) -> str:
    """A group's personality level, in words."""
    if level >= 16:
        return "Excellent role models"
    if level >= 14.5:
        return "Strong role models"
    if level >= 13:
        return "Good role models"
    return "Decent role models"


def playing_time(p: Player, leader_minutes: int) -> str | None:
    """ "regular", "some" or "barely": first-team minutes against the busiest player's.

    None when the save has no season statistics, or it's too early in the season to say.
    """
    if p.game_time is None or leader_minutes < MIN_SEASON_MINUTES:
        return None
    share = p.game_time.minutes / leader_minutes
    if share >= 0.5:
        return "regular"
    return "some" if share >= 0.15 else "barely"


def _player(a: PlayerAudit, leader_minutes: int = 0) -> dict[str, Any]:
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
        "morale": p.morale,
        "game_time": p.game_time.model_dump() if p.game_time else None,
        "playing": playing_time(p, leader_minutes),
        "promised_game_time": p.promised_game_time.isoformat() if p.promised_game_time else None,
        "squad_status": p.squad_status,
        "contract_end": p.contract_end.isoformat() if p.contract_end else None,
    }


def player_details(audits: list[PlayerAudit], with_influence: bool = True) -> dict[str, Any]:
    """Everything behind a player's scores, for the player panel. Keyed by uid as text."""
    parts = influence_parts([a.player for a in audits]) if with_influence else None
    out: dict[str, Any] = {}
    for i, a in enumerate(audits):
        p = a.player
        personality = {"determination": p.determination}
        if p.personality is not None:
            personality |= p.personality.model_dump()
        out[str(p.uid)] = {
            "personality": personality,
            "influence": (
                {
                    k: {"value": round(v, 2), "weight": INFLUENCE_WEIGHTS[k]}
                    for k, v in parts[i].items()
                }
                if parts is not None
                else None
            ),
            "current_ability": p.current_ability,
            "potential_ability": p.potential_ability,
            "reputation": p.reputation,
            "leadership": p.leadership,
            "squad_status": p.squad_status,
            "years_at_club": round(p.years_at_club, 1) if p.years_at_club is not None else None,
        }
    return out


def coverage(groups: list[list[PlayerAudit]]) -> dict[str, Any]:
    """How many mentees sit in a group, and how far above them their group's personality is."""
    lifts = [group_signal(g) - a.quality for g in groups if g for a in g if a.role == "mentee"]
    return {
        "mentored": len(lifts),
        "avg_lift": round(sum(lifts) / len(lifts), 2) if lifts else None,
    }


def held_back(a: PlayerAudit, groups: list[list[PlayerAudit]]) -> list[str]:
    """Professionalism or Determination that would slip in every planned group, so he's left out."""
    if not groups:
        return []
    found: set[str] = set()
    for g in groups:
        traits = {r.trait for r in trait_risks([*g, a]) if r.uid == a.uid and r.trait in PROTECTED}
        if not traits:
            return []  # one group would take him: the trait rule isn't why he's out
        found |= traits
    return [t for t in PROTECTED if t in found]


def taken_out_of(squad: Squad, lookup: dict[int, PlayerAudit]) -> dict[int, str]:
    """Youngsters the trait rule takes out of a group already set up in FM, and why."""
    out: dict[int, str] = {}
    for position, g in enumerate(squad.mentoring_groups):
        known = [lookup[u] for u in g.member_uids if u in lookup]
        label = fm_group_name(g.label, g.number, position)
        for r in trait_risks(known, PROTECTED):
            out.setdefault(
                r.uid,
                f"Taken out of {label}: his {r.trait.capitalize()} ({r.own}) is well above "
                f"the group's ({r.group}).",
            )
    return out


def left_out_reason(
    a: PlayerAudit, groups: list[list[PlayerAudit]], taken_out: dict[int, str]
) -> str | None:
    """Why the trait rule leaves a youngster out of the plan; None when it isn't the rule."""
    if a.uid in taken_out:
        return taken_out[a.uid]
    held = held_back(a, groups)
    if held:
        return f"His {' and '.join(t.capitalize() for t in held)} would slip in every group."
    return None


GROUP_SIZE = 3  # FM27: a mentoring group is exactly three first-team players


def group_problems(g: list[PlayerAudit]) -> list[str]:
    """Why FM won't take a group as it is, or why it can't work. Empty when it's fine."""
    out = []
    if len(g) != GROUP_SIZE:
        out.append("FM needs exactly 3 players in a group.")
    if not any(a.role == "mentor" for a in g):
        out.append(
            "No one here can mentor: a mentor needs to be old enough, with a good personality."
        )
    return out


def build_report(
    squad: Squad,
    max_mentee_age: int = 21,
    min_mentor_age: int = 24,
    max_group_size: int = 3,
    remembered: RememberedPlan | None = None,
    previous: Squad | None = None,
    edited: list[list[int]] | None = None,
    compare_suggested: bool = False,
) -> dict[str, Any]:
    """The plan and everything the screens show. `previous` is the last check-in's squad.

    With `edited` (the user's own groups) the solver doesn't run, unless `compare_suggested`
    asks for the suggested plan too, to say when it would now put more youngsters in groups.
    """
    cfg = AuditConfig(max_mentee_age=max_mentee_age, min_mentor_age=min_mentor_age)
    report = audit_squad(squad, cfg)
    current_uids = [g.member_uids for g in squad.mentoring_groups]
    last = [[m.uid for m in g] for g in remembered.groups] if remembered else None
    if edited is None:
        plan = solve(report, max_group_size=max_group_size, current=current_uids, remembered=last)
    else:  # the user's own plan, used as it is and scored the same way
        by = report.by_uid()
        mine = [g for g in ([by[u] for u in group if u in by] for group in edited) if g]
        placed = {a.uid for g in mine for a in g}
        unplaced = [a for a in report.with_role("mentee") if a.uid not in placed]
        plan = Plan(groups=mine, unassigned_mentees=unplaced)
    # FM's order and names, so a reload doesn't renumber groups (prospects index this order).
    arranged = arrange(plan.groups, squad.mentoring_groups)
    plan = replace(plan, groups=arranged.groups)
    lookup = report.by_uid()
    leader = max((p.game_time.minutes for p in squad.players if p.game_time), default=0)

    def pj(a: PlayerAudit) -> dict[str, Any]:
        return _player(a, leader)

    existing = [set(g) for g in current_uids]
    together = {u: set(g) for g in current_uids for u in g}

    groups = []
    warnings = []
    for gi, g in enumerate(plan.groups):
        signal = group_signal(g)
        risks = trait_risks(g)
        warnings += [asdict(r) | {"text": risk_text(r)} for r in risks]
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
                "name": arranged.names[gi],  # FM's name when already set up, else None
                "ref": arranged.refs[gi],  # how a sentence points at it
                "value": round(group_value(g), 2),
                "signal": round(signal, 2),
                "strength": strength_word(signal),
                "problems": group_problems(g),  # what FM won't take; the solver never makes these
                "members": [
                    pj(a)
                    | {
                        "lift": None if a.role == "mentor" else round(signal - a.quality, 2),
                        "boost": None if a.role == "mentor" else boost_word(signal - a.quality),
                        "stays": bool(together.get(a.uid, set()) & (uids - {a.uid})),
                        "risks": [r.trait for r in risks if r.uid == a.uid],
                    }
                    for a in members
                ],
            }
        )

    current = []
    current_members = []
    for position, g in enumerate(squad.mentoring_groups):
        known = [lookup[u] for u in g.member_uids if u in lookup]
        current_members.append(known)
        current.append(
            {
                "label": fm_group_name(g.label, g.number, position),
                "value": round(group_value(known), 2) if known else 0.0,
                "members": [pj(a) for a in known],
                "missing": len(g.member_uids) - len(known),
                "slips": [risk_text(r) for r in trait_risks(known, PROTECTED)],
            }
        )
    taken_out = taken_out_of(squad, lookup)

    def left_out(a: PlayerAudit) -> dict[str, Any]:
        reason = left_out_reason(a, plan.groups, taken_out)
        return pj(a) | {"held_back": held_back(a, plan.groups), "reason": reason}

    # A group FM won't take (only an edited plan has them) doesn't mentor anyone yet.
    valid = [g for g in plan.groups if not group_problems(g)]
    stuck = [a for g in plan.groups if group_problems(g) for a in g if a.role == "mentee"]
    unplaced = [left_out(a) for a in plan.unassigned_mentees] + [
        pj(a) | {"held_back": [], "reason": "His group isn't one FM will take yet."} for a in stuck
    ]
    suggested_note = None
    if edited is not None and compare_suggested:
        suggested = solve(
            report, max_group_size=max_group_size, current=current_uids, remembered=last
        )
        more = coverage(suggested.groups)["mentored"] - coverage(valid)["mentored"]
        if more > 0:
            suggested_note = (
                f"The suggested plan would put {more} more youngster{'s' if more != 1 else ''} "
                "in groups FM will take."
            )

    prospects = assess_prospects(squad, report, plan, cfg, max_group_size)

    def prospect_json(x) -> dict[str, Any]:
        o = x.placement
        return pj(x.audit) | {
            "verdict": x.verdict,
            "reason": x.reason,
            "flags": x.flags,
            "action": action_text(x, plan, arranged.refs),
            "lift": round(o.lift, 2) if o else None,
            "gain": round(o.gain, 2) if o else None,
            "current_ability": x.player.current_ability,
            "potential_ability": x.player.potential_ability,
        }

    promise_names = {p.uid: p.name for p in [*squad.players, *squad.prospects]}
    promise_names |= {x.uid: x.name for x in squad.loans if x.uid not in promise_names}
    out = {
        "club": squad.club_name,
        "notes": squad.notes,
        "settings": {
            "max_mentee_age": max_mentee_age,
            "min_mentor_age": min_mentor_age,
            "max_group_size": max_group_size,
        },
        "left_out": squad.left_out,
        "loans": [x.model_dump(mode="json") for x in squad.loans],
        "promises": [
            x.model_dump(mode="json") | {"name": promise_names.get(x.uid)} for x in squad.promises
        ],
        "trait_warnings": warnings,
        "memory": None
        if remembered is None or not remembered.groups  # nothing to compare against
        else {
            "game_date": remembered.game_date.isoformat() if remembered.game_date else None,
            "set_up": groups_done(remembered),  # set up in FM or ticked by hand, like the meter
            "total": len(remembered.groups),
            "changes": plan_changes(remembered, report)
            + plan_moves(
                remembered, [[(m["uid"], m["name"]) for m in g["members"]] for g in groups]
            ),
        },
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
            "recommended": coverage(valid),
        },
        "flagged": [pj(a) for a in sorted(report.with_role("flagged"), key=lambda a: -a.influence)],
        "groups": groups,
        "edited": edited is not None,
        "suggested_note": suggested_note,
        "unplaced": unplaced,
        # youngsters the trait rule leaves out: why a plan can place fewer, or score lower, than now
        "held_out": sum(
            1 for a in plan.unassigned_mentees if left_out_reason(a, plan.groups, taken_out)
        ),
        "prospects": {
            "promote": [prospect_json(x) for x in prospects if x.verdict == "promote"],
            "fine": [prospect_json(x) for x in prospects if x.verdict == "fine"],
            "skip": [prospect_json(x) for x in prospects if x.verdict == "skip"],
            "read": len(squad.prospects),  # youth/reserve players found, before the age filter
        },
        "current_groups": current,
        "groups_read": squad.groups_read,
        "squad": [pj(a) for a in sorted(report.players, key=lambda a: (-a.influence, a.uid))],
        "details": player_details(report.players)
        | player_details([x.audit for x in prospects], with_influence=False),
        "game_date": squad.game_date.isoformat() if squad.game_date else None,
        "season_started": leader >= MIN_SEASON_MINUTES,
        "leader_minutes": leader,
        "thresholds": {  # for drawing the squad map's zones
            "min_mentor_quality": cfg.min_mentor_quality,
            "min_mentor_influence": cfg.min_mentor_influence,
            "toxic_quality": cfg.toxic_quality,
            "toxic_influence": cfg.toxic_influence,
        },
        "about": about(squad),
    }
    out["home"] = home_section(out, remembered, previous, cfg)
    return out


def about(squad: Squad | None = None) -> dict[str, Any]:
    """Versions, for bug reports: the app, the save reader and the FM build of the save."""
    try:
        from importlib.metadata import version

        reader = version("fmsave")
    except Exception:  # noqa: BLE001 - not installed (sample squad only)
        reader = None
    return {
        "app": __version__,
        "fmsave": reader,
        "fm_build": squad.fm_build if squad else None,
    }


def remember(
    r: dict[str, Any],
    source: str,
    game_date: date | None,
    ticked: Iterable[str] = (),
    edited: list[list[int]] | None = None,
) -> RememberedPlan:
    """The plan just shown, and the steps ticked by hand, to keep for the next visit."""
    return RememberedPlan(
        source=source,
        club=r["club"],
        ticked=sorted(set(ticked)),
        already=[
            group_key(m["uid"] for m in g["members"]) for g in r["groups"] if g.get("already")
        ],
        game_date=game_date,
        saved_at=datetime.now().replace(microsecond=0),
        groups=[
            [RememberedMember(uid=m["uid"], name=m["name"], role=m["role"]) for m in g["members"]]
            for g in r["groups"]
        ],
        set_up=sum(1 for g in r["groups"] if g.get("already")),
        edited=edited,
    )


def plan_text(r: dict[str, Any]) -> str:
    """The plan as plain text, to paste into notes, a forum post or a message."""
    unit = UNIT_NAMES
    lines = [f"Mentoring plan for {r['club']}", ""]
    for g in r["groups"]:
        if g.get("problems"):
            continue  # FM won't take it as it is: not part of the plan to copy
        done = "  (already set up)" if g.get("already") else ""
        lines.append(f"{g.get('name') or 'New group'}: {g['strength']}{done}")
        for m in g["members"]:
            who = f"{m['name']} ({m['age']}, {unit.get(m['unit'], m['unit'])})"
            if m["role"] == "mentor":
                lines.append(f"  Mentor  {who}, personality {m['quality']:.1f}")
            else:
                slips = "".join(f", {t.capitalize()} may slip" for t in m.get("risks", []))
                lines.append(f"  Mentee  {who}, {m['boost'].lower()}{slips}")
        lines.append("")
    if r["flagged"]:
        names = ", ".join(f["name"] for f in r["flagged"])
        lines += [f"Keep out of mentoring: {names}", ""]
    promote = r["prospects"]["promote"]
    if promote:
        lines.append("Worth promoting:")
        lines += [f"  {x['name']} ({x['age']}): {x['action']}" for x in promote]
        lines.append("")
    lines.append(f"Made with Mentoring Optimizer v{r['about']['app']}")
    return "\n".join(lines)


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
