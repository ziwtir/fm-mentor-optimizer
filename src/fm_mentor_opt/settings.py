"""Small user settings kept between runs: extra save folders, clubs picked by hand, the theme."""

from __future__ import annotations

import json
import os
import tempfile
import threading
from pathlib import Path
from typing import Any

from .files import replace_file

# The looks the user can pick, in the order the picker lists them, and each one's page colour
# (the window paints it before the page loads, so opening the app doesn't flash another theme).
THEMES: dict[str, str] = {"graphite": "Graphite", "kit": "Home kit", "pitch": "Pitch by day"}
THEME_BACKGROUNDS: dict[str, str] = {"graphite": "#101315", "kit": "#0B2629", "pitch": "#F4F5EF"}
DEFAULT_THEME = "graphite"


class Settings:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()  # the server saves from several threads at once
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

    @property
    def theme(self) -> str:
        """The picked theme, or Graphite if none was picked or the file names one we don't know."""
        key = self.data.get("theme")
        return key if isinstance(key, str) and key in THEMES else DEFAULT_THEME

    def set_theme(self, key: str) -> None:
        if not isinstance(key, str) or key not in THEMES:
            raise ValueError(f"Unknown theme: {key!r}")
        self.data["theme"] = key
        self._save()

    @property
    def read_rate(self) -> float | None:
        """Seconds per MB the last save took to read its players, or None before the first."""
        value = self.data.get("read_rate")
        if isinstance(value, bool) or not isinstance(value, int | float):
            return None
        return float(value) if 0 < value < 10 else None

    def set_read_rate(self, rate: float) -> None:
        if not 0 < rate < 10:
            raise ValueError(f"Not a reading speed: {rate!r}")
        self.data["read_rate"] = round(rate, 4)
        self._save()

    def _save(self) -> None:
        """Write the whole file at once: a reader (or a crash) never sees half of it."""
        with self._lock:
            text = json.dumps(self.data, indent=2)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".settings-", suffix=".tmp")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    f.write(text)
                replace_file(tmp, self.path)
            except BaseException:
                Path(tmp).unlink(missing_ok=True)
                raise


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
