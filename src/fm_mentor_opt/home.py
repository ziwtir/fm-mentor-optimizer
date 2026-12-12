"""Home, "since your last save": what changed and what needs doing, most useful first.

The order is the design doc's: a promise coming due, a youngster who lost his group, loanees
not playing, a mentor leaving or ageing, then the rest. Everything here is worked out from the
report the plan screen already has, the plan remembered from the last visit, and the last
check-in, so Home never reads the save again.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from pydantic import BaseModel

from .audit import AuditConfig, personality_quality
from .models import Squad
from .plan_memory import RememberedPlan

KINDS = (
    "promise",
    "lost_group",
    "blocked",
    "loans",
    "mentor",
    "keep_out",
    "traits",
    "barely",
    "promote",
)
LEVELS = ("act", "soon", "info")
PROMISE_SOON = 60  # days: a promise due within this shows on Home
PROMISE_ACT = 14  # days: ... and within this it's "Act now"
LOAN_BARELY = 450  # minutes this season at the loan club, as on Loan watch
CONTRACT_SOON = 183  # days: a mentor's contract ending within about six months
MENTOR_OLD = 33  # a mentor this old may retire soon
CHANGE_SHOWN = 0.5  # personality points: smaller moves are noise between two saves


class Alert(BaseModel):
    level: str  # "act", "soon" or "info"
    kind: str
    title: str
    body: str
    uids: list[int] = []
    action: str | None = None  # "player", "loans", "promises" or "plan"


def _day(iso: str | None) -> date | None:
    return date.fromisoformat(iso) if iso else None


def _short(d: date) -> str:
    return f"{d.day} {d:%b}"


def _names(names: list[str], most: int = 4) -> str:
    shown = names[:most]
    text = ", ".join(shown[:-1]) + (" and " if len(shown) > 1 else "") + shown[-1]
    return text + (f" and {len(names) - most} more" if len(names) > most else "")


PROMISE_WORDS = {"playing_time": "Playing time", "position_and_role": "Position and role"}


def _promise_alerts(report: dict[str, Any], today: date | None) -> list[Alert]:
    if today is None:
        return []
    squad = {p["uid"]: p for p in report.get("squad", [])}
    by_player: dict[int, list[dict[str, Any]]] = {}
    for p in report.get("promises", []):
        due = _day(p.get("deadline"))
        if due is None or not 0 <= (due - today).days <= PROMISE_SOON:
            continue
        by_player.setdefault(p["uid"], []).append(p)
    out = []
    for uid, promises in by_player.items():
        due = min(_day(p["deadline"]) for p in promises)
        days = (due - today).days
        name = promises[0].get("name") or "A player who has left"
        barely = squad.get(uid, {}).get("playing") == "barely"
        playing_time = any(p["kind"] == "playing_time" for p in promises)
        level = "act" if days <= PROMISE_ACT or (playing_time and barely) else "soon"
        what = ". ".join(
            sorted({PROMISE_WORDS.get(p["kind"], "A promise FM doesn't name") for p in promises})
        )
        many = f"{len(promises)} promises" if len(promises) > 1 else "Promise"
        left = "Due today" if days == 0 else f"{days} day{'s' if days != 1 else ''} left"
        body = f"{what}. {left}." + (" He's barely playing." if barely else "")
        out.append(
            Alert(
                level=level,
                kind="promise",
                title=f"{many} to {name} due {_short(due)}",
                body=body,
                uids=[uid],
                action="promises",
            )
        )
    return out


def _lost_group_alerts(report: dict[str, Any], remembered: RememberedPlan | None) -> list[Alert]:
    if remembered is None or report.get("groups_read") is False:
        return []
    from .plan_memory import group_key

    in_groups = {m["uid"] for g in report.get("current_groups", []) for m in g.get("members", [])}
    squad = {p["uid"]: p for p in report.get("squad", [])}
    set_up = set(remembered.already)
    out = []
    for g in remembered.groups:
        if group_key(m.uid for m in g) not in set_up:
            continue
        for m in g:
            if m.role == "mentor" or m.uid not in squad or m.uid in in_groups:
                continue
            out.append(
                Alert(
                    level="soon",
                    kind="lost_group",
                    title=f"{squad[m.uid]['name']} lost his group",
                    body="He was in a group you'd set up in FM, and he's in none now. "
                    "Find him a new mentor.",
                    uids=[m.uid],
                    action="plan",
                )
            )
    return out


def _loan_alerts(report: dict[str, Any]) -> list[Alert]:
    if not report.get("season_started"):
        return []
    barely = sorted(
        (x for x in report.get("loans", []) if x["minutes"] < LOAN_BARELY),
        key=lambda x: x["minutes"],
    )
    if not barely:
        return []
    names = [f"{x['name']} ({x.get('club') or 'loan club'}, {x['minutes']} min)" for x in barely]
    n = len(barely)
    title = f"{n} loanee{'s are' if n != 1 else ' is'} barely playing"
    return [
        Alert(
            level="soon",
            kind="loans",
            title=title,
            body=_names(names) + ".",
            uids=[x["uid"] for x in barely],
            action="loans",
        )
    ]


def _mentor_alerts(report: dict[str, Any], today: date | None) -> list[Alert]:
    out = []
    for g in report.get("groups", []):
        mentees = [m["name"] for m in g["members"] if m["role"] != "mentor"]
        for m in g["members"]:
            if m["role"] != "mentor":
                continue
            ends = _day(m.get("contract_end"))
            who = f"He mentors {_names(mentees)}." if mentees else ""
            if today and ends and 0 <= (ends - today).days <= CONTRACT_SOON:
                out.append(
                    Alert(
                        level="soon",
                        kind="mentor",
                        title=f"{m['name']}'s contract ends {_short(ends)}",
                        body=f"{who} Plan who takes the group if he leaves.".strip(),
                        uids=[m["uid"]],
                        action="player",
                    )
                )
            elif (m.get("age") or 0) >= MENTOR_OLD:
                out.append(
                    Alert(
                        level="info",
                        kind="mentor",
                        title=f"{m['name']} is {m['age']}",
                        body=f"{who} Mentors this old may retire soon: "
                        "plan who takes his group.".strip(),
                        uids=[m["uid"]],
                        action="player",
                    )
                )
    return out


def _rest(report: dict[str, Any]) -> list[Alert]:
    out = []
    flagged = {p["uid"] for p in report.get("flagged", [])}
    bad = [
        m
        for g in report.get("current_groups", [])
        for m in g.get("members", [])
        if m["uid"] in flagged
    ]
    if bad:
        names = list(dict.fromkeys(m["name"] for m in bad))
        out.append(
            Alert(
                level="act",
                kind="keep_out",
                title=f"Take {_names(names)} out of mentoring",
                body="Bad habits with a big say in the dressing room: "
                "they drag youngsters' personalities down.",
                uids=list(dict.fromkeys(m["uid"] for m in bad)),
                action="plan",
            )
        )
    warnings = report.get("trait_warnings", [])
    if warnings:
        kids = list(dict.fromkeys(w["uid"] for w in warnings))  # one youngster, several traits
        n = len(kids)
        out.append(
            Alert(
                level="info",
                kind="traits",
                title=f"{n} youngster{'s' if n != 1 else ''} may lose a trait",
                body=warnings[0]["text"],
                uids=kids,
                action="plan",
            )
        )
    if report.get("season_started"):
        barely = [
            p
            for p in report.get("squad", [])
            if p.get("role") == "mentee" and p.get("playing") == "barely"
        ]
        if barely:
            n = len(barely)
            out.append(
                Alert(
                    level="info",
                    kind="barely",
                    title=f"{n} mentee{'s are' if n != 1 else ' is'} barely playing",
                    body=f"{_names([p['name'] for p in barely])}. "
                    "Games help a mentor's habits rub off.",
                    uids=[p["uid"] for p in barely],
                    action="plan",
                )
            )
    promote = (report.get("prospects") or {}).get("promote", [])
    if promote:
        p = promote[0]
        out.append(
            Alert(
                level="info",
                kind="promote",
                title=f"{p['name']} is worth calling up",
                body="He'd gain most from a group, and FM only mentors first-team players.",
                uids=[p["uid"]],
                action="player",
            )
        )
    return out


def _blocked_alerts(report: dict[str, Any]) -> list[Alert]:
    """Groups in the user's own plan that FM won't take, e.g. after a mentor was sold."""
    out = []
    for g in report.get("groups", []):
        if not g.get("problems"):
            continue
        members = g.get("members", [])
        mentors = [m for m in members if m.get("role") == "mentor"]
        lead = (mentors or members or [None])[0]
        title = g.get("name") or f"New group with {lead['name'] if lead else 'no one'}"
        out.append(
            Alert(
                level="act",
                kind="blocked",
                title=f"{title} needs fixing",
                body=" ".join(g["problems"]),
                uids=[m["uid"] for m in members],
                action="plan",
            )
        )
    return out


def home_alerts(report: dict[str, Any], remembered: RememberedPlan | None) -> list[Alert]:
    today = _day(report.get("game_date"))
    alerts = [
        *_promise_alerts(report, today),
        *_lost_group_alerts(report, remembered),
        *_blocked_alerts(report),
        *_loan_alerts(report),
        *_mentor_alerts(report, today),
        *_rest(report),
    ]
    # Most urgent first, as the page says; within a level, the design doc's order.
    return sorted(alerts, key=lambda a: (LEVELS.index(a.level), KINDS.index(a.kind)))


def squad_glance(report: dict[str, Any]) -> dict[str, Any]:
    left = report.get("left_out") or {}
    played = [p for p in report.get("squad", []) if p.get("game_time")]
    top = max(played, key=lambda p: p["game_time"]["minutes"], default=None)
    return {
        "first_team": (report.get("counts") or {}).get("players", 0),
        # The loan list is the real count: the plan's read never sees loanees.
        "on_loan": len(report.get("loans", [])) or left.get("loaned_out", 0),
        "other_teams": left.get("other_teams", 0),
        "most_minutes": {"name": top["name"], "minutes": top["game_time"]["minutes"]}
        if top
        else None,
    }


def changed_since(report: dict[str, Any], previous: Squad | None, cfg: AuditConfig) -> list[str]:
    """Personality moves of half a point or more, and who joined or left the first team."""
    if previous is None:
        return []
    now = {p["uid"]: p for p in report.get("squad", [])}
    before = {p.uid: p for p in previous.players}
    moves = []
    for uid, p in now.items():
        old = before.get(uid)
        if old is None or old.personality is None or p.get("quality") is None:
            continue
        was = personality_quality(old, cfg)
        delta = p["quality"] - was
        if abs(delta) >= CHANGE_SHOWN:
            way = "up" if delta > 0 else "down"
            moves.append(
                (
                    abs(delta),
                    f"{p['name']}’s personality went {way} from {was:.1f} to {p['quality']:.1f}.",
                )
            )
    lines = [text for _, text in sorted(moves, key=lambda m: -m[0])[:5]]
    joined = [p["name"] for uid, p in now.items() if uid not in before]
    left = [p.name for uid, p in before.items() if uid not in now]
    if joined:
        lines.append(f"{_names(joined)} joined the first team.")
    if left:
        lines.append(f"{_names(left)} left the first team.")
    return lines


def home_section(
    report: dict[str, Any],
    remembered: RememberedPlan | None,
    previous: Squad | None,
    cfg: AuditConfig,
) -> dict[str, Any]:
    alerts = home_alerts(report, remembered)
    groups = report.get("groups", [])
    all_set = (
        len(groups)
        if groups
        and report.get("groups_read") is not False
        and all(g.get("already") for g in groups)
        else 0
    )
    return {
        "alerts": [a.model_dump() for a in alerts],
        "count": sum(a.level in ("act", "soon") for a in alerts),
        "glance": squad_glance(report),
        "changed": changed_since(report, previous, cfg),
        "first_visit": previous is None,
        "all_set": all_set,
    }
