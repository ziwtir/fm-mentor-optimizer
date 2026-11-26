"""Compare two check-ins of the same squad to see what mentoring did.

Youngsters who are in a mentoring group (in the later save) are compared with youngsters who
aren't. Personalities also change through age, the dressing room and coaches, so the gap
between the two groups is a fairer measure of mentoring than either number on its own.
"""

from __future__ import annotations

from statistics import mean
from typing import Any

from .audit import AuditConfig, personality_quality
from .models import Player, Squad

# Traits mentoring can move, in the order players care about. Controversy: lower is better.
TRAITS = (
    ("determination", "Determination"),
    ("professionalism", "Professionalism"),
    ("ambition", "Ambition"),
    ("pressure", "Pressure"),
    ("temperament", "Temperament"),
    ("sportsmanship", "Sportsmanship"),
    ("controversy", "Controversy"),
)
TOO_SOON_DAYS = 60


def _trait(p: Player, key: str) -> int | None:
    if key == "determination":
        return p.determination
    return getattr(p.personality, key) if p.personality else None


def _changes(before: Player, after: Player) -> list[dict[str, Any]]:
    out = []
    for key, label in TRAITS:
        b, a = _trait(before, key), _trait(after, key)
        if b is not None and a is not None and a != b:
            better = (a < b) if key == "controversy" else (a > b)
            out.append({"trait": label, "before": b, "after": a, "better": better})
    return out


def _row(before: Player, after: Player, cfg: AuditConfig) -> dict[str, Any]:
    q0, q1 = personality_quality(before, cfg), personality_quality(after, cfg)
    return {
        "uid": after.uid,
        "name": after.name,
        "age": after.age,
        "unit": after.unit,
        "before": q0,
        "after": q1,
        "change": round(q1 - q0, 2),
        "changes": _changes(before, after),
    }


def _average(rows: list[dict[str, Any]]) -> float | None:
    return round(mean(r["change"] for r in rows), 2) if rows else None


def verdict(mentored: float | None, others: float | None, days: int | None) -> str:
    if mentored is None:
        return (
            "None of your youngsters were in a mentoring group, so there's nothing to compare yet."
        )
    if days is not None and days < TOO_SOON_DAYS:
        return (
            f"It's only been {days} days of game time. Mentoring takes a few months to show, "
            "so treat these numbers as early signs."
        )
    if others is None:
        return "Every youngster was in a group, so there's no one to compare them with."
    gap = mentored - others
    if gap >= 0.5:
        return "Mentoring is working: youngsters in a group improved more than the rest."
    if gap <= -0.5:
        return "Youngsters in a group have done worse than the rest. Check who's mentoring them."
    return "No clear difference yet between youngsters in a group and the rest."


def _seniors_with(squad: Squad, uid: int, youngsters: set[int]) -> list[frozenset[int]]:
    """For each group in this save containing `uid`, the senior players in it.

    Who counts as a youngster is fixed at the start of the period, so a player who turns
    22 halfway through doesn't switch from mentee to mentor between check-ins.
    """
    return [
        frozenset(u for u in g.member_uids if u != uid and u not in youngsters)
        for g in squad.mentoring_groups
        if uid in g.member_uids
    ]


def compare(
    before: Squad,
    after: Squad,
    between: list[Squad] | tuple[Squad, ...] = (),
    max_mentee_age: int = 21,
) -> dict[str, Any]:
    """What changed from `before` to `after`, using every check-in in between for group history.

    Groups can change partway through. Each stretch between two check-ins is credited to
    the groups seen at its end: the app assumes you set groups up right after looking at a
    check-in, which is what happens when you follow the plan. Keeping the app open while
    playing records a check-in at every save, which keeps these stretches short.
    A youngster counts as mentored if they spent at least half the period in a group, and is
    shown with the mentors they had for longest.
    """
    cfg = AuditConfig(max_mentee_age=max_mentee_age)
    checks = [before, *between, after]
    stretches: list[tuple[float, Squad, Squad]] = []
    for prev, nxt in zip(checks, checks[1:], strict=False):
        days = (nxt.game_date - prev.game_date).days if prev.game_date and nxt.game_date else 0
        stretches.append((max(days, 0), prev, nxt))
    if not any(w for w, _, _ in stretches):  # no dates: every stretch counts the same
        stretches = [(1.0, a, b) for _, a, b in stretches]
    total = sum(w for w, _, _ in stretches) or 1.0
    per_month = 30.4 if before.game_date and after.game_date else None

    earlier = before.by_uid()
    # A youngster is judged by their age when they first appear in the period, so a player
    # who joins (or comes back from loan) partway through is still known to be young.
    first_age: dict[int, int] = {}
    for squad in checks:
        for player in squad.players:
            first_age.setdefault(player.uid, player.age)
    youngsters = {uid for uid, age in first_age.items() if age <= max_mentee_age}
    names = {p.uid: p.name for c in checks for p in c.players}
    # Groups that exist in the latest save keep their FM name; older ones are "Earlier group".
    labels: dict[frozenset[int], str] = {}
    for g in after.mentoring_groups:
        key = frozenset(u for u in g.member_uids if u not in youngsters)
        labels.setdefault(key, g.label)

    groups: dict[frozenset[int], dict[str, Any]] = {}
    others: list[dict[str, Any]] = []
    new_players = 0
    for p in after.players:
        old = earlier.get(p.uid)
        if old is None:
            new_players += 1
            continue
        if old.age > max_mentee_age:
            continue
        row = _row(old, p, cfg)
        time_with: dict[frozenset[int], float] = {}
        for weight, _start, end in stretches:
            for seniors in _seniors_with(end, p.uid, youngsters):
                time_with[seniors] = time_with.get(seniors, 0.0) + weight
        in_group = sum(time_with.values())
        if in_group / total < 0.5:
            others.append(row)
            continue
        key = max(time_with, key=lambda k: (time_with[k], sorted(k)))
        share = time_with[key] / total
        row["share"] = round(share, 2)
        if per_month and share < 0.95:
            row["months"] = [round(time_with[key] / per_month), round(total / per_month)]
        entry = groups.setdefault(
            key,
            {
                "label": labels.get(key, "Earlier group"),
                "current": key in labels,
                "seniors": [{"uid": u, "name": names.get(u, str(u))} for u in sorted(key)],
                "youngsters": [],
            },
        )
        entry["youngsters"].append(row)

    # Current groups first, in FM's order (Group 2 before Group 10), then earlier ones.
    def order(g: dict[str, Any]) -> tuple:
        digits = "".join(ch for ch in g["label"] if ch.isdigit())
        return (not g["current"], int(digits) if digits else 0, g["label"])

    group_list = sorted(groups.values(), key=order)
    for g in group_list:
        g["youngsters"].sort(key=lambda r: -r["change"])
        g["average"] = _average(g["youngsters"])
    others.sort(key=lambda r: -r["change"])

    mentored_rows = [r for g in group_list for r in g["youngsters"]]
    days = (
        (after.game_date - before.game_date).days if after.game_date and before.game_date else None
    )
    mentored_avg, others_avg = _average(mentored_rows), _average(others)
    return {
        "from": before.game_date.isoformat() if before.game_date else None,
        "to": after.game_date.isoformat() if after.game_date else None,
        "days": days,
        "checkins_used": len(checks),
        "mentored": {"count": len(mentored_rows), "average": mentored_avg},
        "others": {"count": len(others), "average": others_avg},
        "verdict": verdict(mentored_avg, others_avg, days),
        "groups": group_list,
        "not_in_group": others,
        "new_players": new_players,
    }
