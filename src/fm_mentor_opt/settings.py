"""Small user settings kept between runs: extra save folders, and clubs picked by hand."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


class Settings:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.data: dict[str, Any] = {"extra_folders": [], "clubs": {}}
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                self.data.update(loaded)
        except (OSError, ValueError):
            pass  # first run, or a damaged file: start with defaults

    @property
    def extra_folders(self) -> list[str]:
        return [str(f) for f in self.data.get("extra_folders", [])]

    def add_folder(self, folder: Path) -> None:
        folders = self.extra_folders
        if str(folder).lower() not in {f.lower() for f in folders}:
            folders.append(str(folder))
        self.data["extra_folders"] = folders
        self._save()

    def remove_folder(self, folder: str) -> None:
        self.data["extra_folders"] = [f for f in self.extra_folders if f.lower() != folder.lower()]
        self._save()

    @staticmethod
    def _club_key(save: str | Path) -> str:
        return str(Path(save).resolve()).lower()

    def club_for(self, save: str | Path) -> int | None:
        """The club the user said they manage in this save, if the app had to ask."""
        entry = (self.data.get("clubs") or {}).get(self._club_key(save))
        return entry.get("uid") if isinstance(entry, dict) else None

    def remember_club(self, save: str | Path, uid: int, name: str) -> None:
        clubs = dict(self.data.get("clubs") or {})
        clubs[self._club_key(save)] = {"uid": uid, "name": name}
        self.data["clubs"] = clubs
        self._save()

    def forget_club(self, save: str | Path) -> None:
        clubs = dict(self.data.get("clubs") or {})
        clubs.pop(self._club_key(save), None)
        self.data["clubs"] = clubs
        self._save()

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.data, indent=2), encoding="utf-8")


def folder_from_input(text: str) -> Path:
    """Accept a pasted folder address or a full path to a .fm file, quotes and all."""
    raw = text.strip().strip('"').strip("'").strip()
    if not raw:
        raise ValueError("Paste the address of the folder your save is in.")
    path = Path(raw).expanduser()
    if path.suffix.lower() == ".fm" and path.is_file():
        return path.parent
    if not path.is_dir():
        raise ValueError(f'Couldn\'t find the folder "{raw}". Check the address and try again.')
    if not any(path.glob("*.fm")):
        raise ValueError("There are no FM saves (.fm files) in that folder.")
    return path
