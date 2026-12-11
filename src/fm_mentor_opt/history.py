"""Check-ins: a small record of the squad each time a save is opened.

FM saves only hold each player's personality as it is now, so to see what mentoring changed
we keep our own history. One JSON file per club per in-game date, a few KB each, stored in
the app's folder on this PC (never uploaded anywhere).
"""

from __future__ import annotations

import re
from datetime import date, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ValidationError

from .models import Squad


class CheckIn(BaseModel):
    id: str
    taken_at: datetime
    source: str
    squad: Squad

    @property
    def when(self) -> date | None:
        return self.squad.game_date


def club_key(club_name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", club_name.lower()).strip("-") or "club"


class History:
    def __init__(self, root: Path) -> None:
        self.root = root

    def _folder(self, club_name: str) -> Path:
        return self.root / club_key(club_name)

    def record(self, squad: Squad, source: str) -> CheckIn:
        """Save a check-in. Opening the same save on the same in-game day replaces it."""
        now = datetime.now().replace(microsecond=0)
        check_id = squad.game_date.isoformat() if squad.game_date else now.strftime("t%Y%m%d%H%M%S")
        check = CheckIn(id=check_id, taken_at=now, source=source, squad=squad)
        folder = self._folder(squad.club_name)
        folder.mkdir(parents=True, exist_ok=True)
        name = f"{club_key(source)}__{check_id}.json"  # one file per save file per day
        (folder / name).write_text(check.model_dump_json(), encoding="utf-8")
        return check

    def all(self, club_name: str, source: str | None = None) -> list[CheckIn]:
        """Readable check-ins for a club, oldest first; only one save file's if `source` is set.

        Different saves of the same club (a test copy, FM's backup, the real career) are
        different careers, so their check-ins must never be compared with each other.
        """
        checks = []
        for f in self._folder(club_name).glob("*.json"):
            try:
                check = CheckIn.model_validate_json(f.read_text(encoding="utf-8"))
            except (ValidationError, ValueError, OSError):
                continue  # a damaged or old-format file shouldn't break the app
            if source is None or check.source == source:
                checks.append(check)
        return sorted(checks, key=sort_key)


def sort_key(check: CheckIn) -> tuple:
    return (check.when or date.max, check.taken_at)


def earlier_than(checks: list[CheckIn], current: CheckIn) -> list[CheckIn]:
    """Check-ins from before `current` in game time, oldest first."""
    return [c for c in checks if c.id != current.id and sort_key(c) < sort_key(current)]


def history_points(checks: list[CheckIn], cfg: Any) -> dict[str, list[list[Any]]]:
    """Each player's personality at every dated check-in, oldest first, keyed by uid as text."""
    from .audit import personality_quality

    out: dict[str, list[list[Any]]] = {}
    for check in checks:
        if check.when is None:
            continue
        for p in check.squad.players:
            if p.personality is None:
                continue
            point = [check.when.isoformat(), round(personality_quality(p, cfg), 1)]
            out.setdefault(str(p.uid), []).append(point)
    return out
