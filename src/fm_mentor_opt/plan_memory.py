"""The last plan for each save, kept between visits so the app sticks to it.

One small JSON file per save file, in a `plans` folder inside the club's history folder (so the
history list, which only reads the club folder itself, never sees it). Stored on this PC only.
"""

from __future__ import annotations

import os
import re
import threading
from datetime import date, datetime
from pathlib import Path

from pydantic import BaseModel, ValidationError

from .audit import AuditReport
from .files import replace_file
from .history import club_key


class RememberedMember(BaseModel):
    uid: int
    name: str
    role: str  # "mentor" or "mentee", as the plan had him


class RememberedPlan(BaseModel):
    source: str
    game_date: date | None
    saved_at: datetime
    groups: list[list[RememberedMember]]
    set_up: int  # groups already set up in FM at the time
    # Steps the user ticked by hand ("Done in FM"), as tick keys. Part 1's files have none.
    ticked: list[str] = []
    club: str = ""  # the club's name as the app shows it, for the start screen
    already: list[str] = []  # tick keys of the groups FM already had set up at the time
    edited: list[list[int]] | None = (
        None  # the user's own plan (by uid), used instead of the solver's
    )


def group_key(uids) -> str:
    """A group's tick key: "g:" and its players' uids in ascending order."""
    return "g:" + ",".join(str(u) for u in sorted(uids))


def groups_done(plan: RememberedPlan) -> int:
    """How many of the plan's groups were done: set up in FM, or ticked "Done in FM" by hand."""
    keys = {group_key(m.uid for m in g) for g in plan.groups}
    done = len(keys & (set(plan.already) | set(plan.ticked)))
    return done if plan.already else max(done, plan.set_up)  # part 1 kept only a count


# A ticked step: a group to set up (g), players to take out (out) or a group to break up
# (break), each named by its players' uids in ascending order.
TICK_KEY = re.compile(r"(g|out|break):\d+(,\d+)*")


class PlanMemory:
    def __init__(self, root: Path) -> None:
        self.root = root

    def path(self, club_name: str, source: str) -> Path:
        return self.root / club_key(club_name) / "plans" / f"{club_key(source)}.json"

    def load(self, club_name: str, source: str) -> RememberedPlan | None:
        """The remembered plan, or None when there isn't one we can read."""
        try:
            text = self.path(club_name, source).read_text(encoding="utf-8")
            return RememberedPlan.model_validate_json(text)
        except (OSError, ValidationError, ValueError):
            return None  # first visit, or a damaged or older file: plan from scratch

    def save(self, club_name: str, plan: RememberedPlan) -> None:
        path = self.path(club_name, plan.source)
        path.parent.mkdir(parents=True, exist_ok=True)
        # Written whole or not at all: a half-written file would lose the plan and every tick.
        temp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        try:
            temp.write_text(plan.model_dump_json(), encoding="utf-8")
            replace_file(temp, path)
        except BaseException:
            temp.unlink(missing_ok=True)
            raise


def plan_changes(remembered: RememberedPlan, report: AuditReport) -> list[str]:
    """What changed for the remembered plan's players since the last visit, one line each."""
    lookup = report.by_uid()
    lines = []
    for group in remembered.groups:
        for m in group:
            now = lookup.get(m.uid)
            if now is None:
                lines.append(f"{m.name} has left the squad.")
            elif now.role == "flagged":
                lines.append(f"{m.name} should now be kept out of mentoring.")
            elif m.role in ("mentee", "mentor") and now.role != m.role:
                lines.append(f"{m.name} is no longer a {m.role}.")
    return lines


def plan_moves(remembered: RememberedPlan, groups: list[list[tuple[int, str]]]) -> list[str]:
    """How the plan itself moved since the last visit: who joined it, and how many groups are
    new or changed (a signing, a sale, or simply a better plan)."""
    before = {m.uid for g in remembered.groups for m in g}
    joined = [f"{name} joins the plan." for g in groups for uid, name in g if uid not in before]
    old = {frozenset(m.uid for m in g) for g in remembered.groups}
    changed = sum(1 for g in groups if frozenset(uid for uid, _ in g) not in old)
    if not changed:
        return joined
    verb = "group is" if changed == 1 else "groups are"
    return [*joined, f"{changed} {verb} new or changed since your last visit."]
