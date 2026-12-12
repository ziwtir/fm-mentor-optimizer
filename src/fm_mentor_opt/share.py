"""Saving the share card image. The app writes it itself: pywebview blocks browser downloads."""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
SHARE_LIMIT = 5 * 1024 * 1024  # bytes: a 1200-pixel card is well under this


def share_card_name(club: str, game_date: date | None) -> str:
    """A file name Windows accepts: characters it forbids become "-", no trailing dots."""
    safe = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "-", club).strip(" .") or "club"
    when = f" {game_date.isoformat()}" if game_date else ""
    return f"Mentoring plan {safe}{when}.png"


def share_card_folder(home: Path | None = None) -> Path:
    """The user's Pictures folder, else Downloads, else their home folder."""
    home = home or Path.home()
    for name in ("Pictures", "Downloads"):
        if (home / name).is_dir():
            return home / name
    return home


def save_share_card(data: bytes, club: str, game_date: date | None, folder: Path) -> Path:
    """Write the card without replacing an earlier one: a second card gets " (2)"."""
    name = share_card_name(club, game_date)
    path = folder / name
    n = 2
    while path.exists():
        path = folder / f"{name[:-4]} ({n}).png"
        n += 1
    path.write_bytes(data)
    return path
