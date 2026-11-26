"""The plan for the in-game mod.

The mod runs `fm-mentor-opt game-plan` in the background when you click its button in FM:
this reads your most recent save, works out the groups and writes them where the mod
reads them. The mod applies them with FM's own "edit mentoring group" action, so it needs
FM's person ids and, for groups the plan keeps, which slot in FM's list they sit in. Kept
groups are left alone in game: rewriting them could reset how long they've been together.
"""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import time
from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from . import __version__
from .adapter import load_save, save_folders
from .models import Squad
from .report import build_report

GAME_PLAN_NAME = "game-plan.json"
FORMAT = 1


def build_game_plan(squad: Squad, report: dict[str, Any], source: str | None) -> dict[str, Any]:
    """Turn a build_report() result into what the mod needs, and nothing more."""
    current = [set(g.member_uids) for g in squad.mentoring_groups]
    groups = []
    for g in report["groups"]:
        uids = {m["uid"] for m in g["members"]}
        slot = next((i + 1 for i, members in enumerate(current) if members == uids), None)
        groups.append(
            {
                "keep": slot is not None,
                "slot": slot,  # 1-based position in FM's list, for kept groups
                "members": [
                    {"uid": m["uid"], "name": m["name"], "role": m["role"]} for m in g["members"]
                ],
            }
        )
    return {
        "format": FORMAT,
        "app_version": __version__,
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "club": squad.club_name,
        "game_date": squad.game_date.isoformat() if squad.game_date else None,
        "save": source,
        "save_group_count": len(squad.mentoring_groups),
        "groups": groups,
    }


def write_game_plan(folder: Path, plan: dict[str, Any]) -> Path:
    """Write atomically, so the mod never reads a half-written file."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / GAME_PLAN_NAME
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(plan, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)
    return path


def latest_save(folders: Iterable[Path]) -> Path | None:
    """The most recently written career save, ignoring FM's backups."""
    newest: tuple[float, Path] | None = None
    for folder in folders:
        if not folder.is_dir():
            continue
        for f in [*folder.glob("*.fm"), *folder.glob("*/*.fm")]:
            if "backup" in f.stem.lower():
                continue
            try:
                mtime = f.stat().st_mtime
            except OSError:
                continue
            if newest is None or mtime > newest[0]:
                newest = (mtime, f)
    return newest[1] if newest else None


def wait_until_written(
    path: Path,
    stable: float = 4.0,
    timeout: float = 90.0,
    clock: Callable[[], float] = time.time,
    sleep: Callable[[float], None] = time.sleep,
) -> None:
    """FM takes a few seconds to write a save; don't read it half-written."""
    deadline = clock() + timeout
    while clock() - path.stat().st_mtime < stable:
        if clock() > deadline:
            raise RuntimeError("FM is still writing the save. Try again in a moment.")
        sleep(0.5)


def make_game_plan(
    save: Path,
    out_dir: Path,
    settings: dict[str, int] | None = None,
    club_uid: int | None = None,
) -> tuple[dict[str, Any], Path]:
    """Read a copy of the save (never the original) and write the plan for the mod."""
    wait_until_written(save)
    with tempfile.TemporaryDirectory(prefix="fm-mentor-") as tmp:
        copy = Path(tmp) / "save.fm"
        shutil.copy2(save, copy)
        squad = load_save(copy, club_uid)
    plan = build_game_plan(squad, build_report(squad, **(settings or {})), save.name)
    plan["saved_at"] = datetime.fromtimestamp(save.stat().st_mtime, UTC).isoformat(
        timespec="seconds"
    )
    return plan, write_game_plan(out_dir, plan)


def default_folders(extra: Iterable[str] = ()) -> list[Path]:
    return [f for f, _ in save_folders()] + [Path(f) for f in extra]
