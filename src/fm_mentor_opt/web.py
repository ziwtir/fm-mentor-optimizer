"""Local web app: a tiny JSON API plus one static page, on Python's built-in HTTP server.

No web framework on purpose: nothing extra to install, and it packages into a single
Windows .exe cleanly. It only listens on 127.0.0.1, so nothing is exposed to the network.
"""

from __future__ import annotations

import json
import platform
import shutil
import socket
import tempfile
import threading
import time
import traceback
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from pathlib import Path
from typing import Any
from urllib.parse import unquote

from . import __version__
from .adapter import (
    NoManagedClub,
    SaveLoad,
    find_saves,
    list_clubs,
    load_json,
    load_market,
    load_market_json,
    load_save,
    search_clubs,
    start_load,
)
from .audit import AuditConfig
from .desktop import Lifecycle, app_data_dir
from .history import CheckIn, History, club_key, earlier_than, history_points, sort_key
from .market import MAX_AGE, search_market, worth_considering
from .models import Market, Squad
from .plan_memory import TICK_KEY, PlanMemory, RememberedPlan, groups_done
from .progress import compare
from .report import about, build_report, market_json, plan_text, remember
from .settings import THEMES, Settings, folder_from_input
from .share import PNG_MAGIC, SHARE_LIMIT, save_share_card, share_card_folder

MAX_UPLOAD = 4 * 1024**3
LIMITS = {"max_mentee_age": (15, 25), "min_mentor_age": (18, 35), "max_group_size": (3, 8)}


class AppState:
    def save_plan(self) -> None:
        """Write the newest plan to its file. Never call it while holding `lock`."""
        with self.memory_lock:
            with self.lock:
                plan, demo, squad = self.last_plan, self.demo, self.squad
            if plan is None or demo or squad is None:
                return  # nothing to keep, or the sample squad (kept in memory only)
            try:
                self.memory.save(squad.club_name, plan)
            except OSError:
                pass  # can't write the app's folder: the plan and ticks still show until it closes

    def __init__(self, history: History, settings: Settings | None = None) -> None:
        self.settings = settings or Settings(Path(tempfile.gettempdir()) / "fm-mentor-unused.json")
        self.lock = threading.Lock()
        self.squad: Squad | None = None
        self.source: str | None = None
        self.lifecycle = Lifecycle()
        self.history = history
        # each save's last plan, beside its history (a throwaway folder when there's no history)
        self.memory = PlanMemory(
            history.root
            if history is not None
            else Path(tempfile.gettempdir()) / "fm-mentor-unused"
        )
        self.remembered: RememberedPlan | None = None  # read once per save opened
        self.ticked: set[str] = set()  # steps ticked by hand ("Done in FM") for this save
        self.last_plan: RememberedPlan | None = None  # the plan last shown, as saved
        self.edited: list[list[int]] | None = None  # the user's own plan for this save, if any
        self.current: CheckIn | None = None
        self.checkins: list[CheckIn] = []  # for the open club, oldest first
        self.baseline_id: str | None = None
        self.source_path: Path | None = None  # set when the save can be read again
        self.loaded_mtime: float | None = None
        self.club_lists: dict[str, list[dict[str, Any]]] = {}  # save path -> its clubs
        self.demo = False
        self.market: Market | None = None  # read once per loaded save, on request
        # One save in memory at a time: a big one holds over a gigabyte while it's read. Held
        # from opening a save until its game time is read, and for each market search.
        self.heavy = threading.Lock()
        # Plan files are written one at a time, each with the newest plan, so a tick and an
        # analysis racing can never leave an older plan on disk. Taken before `lock`, never inside.
        self.memory_lock = threading.Lock()
        self.load_id = 0  # goes up with every save opened, so late results can be dropped
        self.cancelled: set[str] = set()  # loads the page gave up on (its own tokens)
        self.progress: dict[str, Any] | None = None  # the save being read right now, if any
        self.extras_pending = False  # game time still being read in the background


STABLE_SECONDS = 4.0  # FM takes a moment to finish writing a save
# Seconds per MB to read a save's players before the app has timed one on this PC (a 346 MB
# FM27 save took 24 to 26 s); after each read it uses the last measured speed instead.
DEFAULT_READ_RATE = 0.075
MAX_LOAD_TOKEN = 64


class LoadCancelled(Exception):
    """The page cancelled this load: stop reading and drop what was read."""


def save_status(state: AppState, now: float | None = None) -> dict[str, Any]:
    """Has FM written a newer version of the open save, and has it finished writing?"""
    path, loaded = state.source_path, state.loaded_mtime
    if path is None or loaded is None:
        return {"reloadable": False, "changed": False}
    try:
        mtime = path.stat().st_mtime
    except OSError:
        return {"reloadable": False, "changed": False}
    now = time.time() if now is None else now
    return {"reloadable": True, "changed": mtime > loaded and now - mtime >= STABLE_SECONDS}


def demo_checkins(squad: Squad) -> list[CheckIn]:
    """The sample squad ships with one earlier check-in so the Progress tab has a story."""
    raw = json.loads(_asset("data/demo_history.json"))
    earlier = [CheckIn.model_validate(c) for c in raw]
    now = CheckIn(
        id="sample-now", taken_at=earlier[-1].taken_at, source="Sample squad", squad=squad
    )
    return [*earlier, now]


def last_visits(history_root: Path) -> dict[str, dict[str, Any]]:
    """How each save looked when it was last opened here, keyed by club_key(save file name).

    Read from the plan files kept beside the history (one per save file); the newest wins when
    two clubs' folders hold a plan for the same file name. Damaged files are skipped.
    """
    newest: dict[str, RememberedPlan] = {}
    try:
        files = list(history_root.glob("*/plans/*.json"))
    except OSError:
        return {}
    for f in files:
        try:
            plan = RememberedPlan.model_validate_json(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        key = f.stem
        if key not in newest or plan.saved_at > newest[key].saved_at:
            newest[key] = plan
    return {
        key: {
            "club": plan.club,
            "game_date": plan.game_date.isoformat() if plan.game_date else None,
            "groups": len(plan.groups),
            "done": groups_done(plan),
        }
        for key, plan in newest.items()
    }


def progress_payload(state: AppState, max_mentee_age: int) -> dict[str, Any]:
    current = state.current
    earlier = earlier_than(state.checkins, current) if current else []
    options = [
        {
            "id": c.id,
            "date": c.when.isoformat() if c.when else None,
            "taken_at": c.taken_at.isoformat(),
        }
        for c in earlier
    ]
    payload: dict[str, Any] = {
        "today": current.when.isoformat() if current and current.when else None,
        "checkins": options,
        "baseline": None,
        "result": None,
    }
    if not earlier or state.squad is None:
        return payload
    chosen = next((c for c in earlier if c.id == state.baseline_id), earlier[0])
    payload["baseline"] = chosen.id
    between = [c.squad for c in earlier if sort_key(c) > sort_key(chosen)]
    payload["result"] = compare(
        chosen.squad, state.squad, between=between, max_mentee_age=max_mentee_age
    )
    return payload


def _asset_path(name: str):
    return resources.files("fm_mentor_opt").joinpath(name)


def _asset(name: str) -> bytes:
    return resources.files("fm_mentor_opt").joinpath(name).read_bytes()


def themed_page(theme: str) -> bytes:
    """The page, already in the user's theme, so it never paints in another one first."""
    page = _asset("static/index.html")
    return page.replace(b'<html lang="en">', f'<html lang="en" data-theme="{theme}">'.encode(), 1)


# The page's own files, by extension. Only these types, and only from these folders, are served.
STATIC_TYPES: dict[str, str] = {
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".ttf": "font/ttf",
    ".txt": "text/plain; charset=utf-8",
}
STATIC_FOLDERS = ("css", "js", "fonts")


def _static_index(root) -> dict[str, Any]:
    """Every file the page may ask for, by its URL: the files that really are in static/css,
    static/js and static/fonts, with a type we serve. Built from the folder, never from the URL."""
    index: dict[str, Any] = {}

    def walk(folder, url: str, depth: int) -> None:
        try:
            entries = list(folder.iterdir())
        except (OSError, ValueError):
            return
        for entry in entries:
            name = entry.name
            if entry.is_dir():
                if depth < 3:
                    walk(entry, f"{url}/{name}", depth + 1)
            elif "." in name and "." + name.rsplit(".", 1)[-1].lower() in STATIC_TYPES:
                index[f"{url}/{name}"] = entry

    for top in STATIC_FOLDERS:
        walk(root.joinpath(top), f"/{top}", 1)
    return index


_STATIC_INDEXES: dict[str, dict[str, Any]] = {}


def static_file(url_path: str, root) -> tuple[bytes, str] | None:
    """A style, script or font file of the page, or None for anything else.

    `root` is the package's `static` folder (a Path or an importlib Traversable). The URL is only
    ever looked up among the files found in that folder, so no part of it (a drive letter such
    as "D:", "C:..", a device name such as "CON", "..", "%2e") is ever turned into a path.
    """
    key = str(root)
    index = _STATIC_INDEXES.get(key)
    if index is None:
        index = _STATIC_INDEXES[key] = _static_index(root)
    target = index.get(url_path)
    if target is None:
        return None
    try:
        return target.read_bytes(), STATIC_TYPES["." + url_path.rsplit(".", 1)[-1].lower()]
    except (OSError, ValueError):
        return None


# The app's own window, and nobody else's page. A website can point its own name at 127.0.0.1
# (DNS rebinding) or send a form here; the Host and Origin headers give both away.
LOCAL_HOSTS = ("127.0.0.1", "localhost")


def _host_name(value: str) -> str:
    value = value.strip().lower()
    if value.startswith("["):
        return value.split("]", 1)[0] + "]"
    return value.rsplit(":", 1)[0] if value.count(":") == 1 else value


def from_this_app(host: str | None, origin: str | None) -> bool:
    if host is not None and _host_name(host) not in LOCAL_HOSTS:
        return False
    if origin is not None:
        rest = origin.strip().lower()
        if not rest.startswith("http://"):
            return False  # "null" (a sandboxed page or a file), https, anything else
        if _host_name(rest[len("http://") :].split("/", 1)[0]) not in LOCAL_HOSTS:
            return False
    return True


def read_save_copy(src: Path, club_uid: int | None = None) -> Squad:
    """Read from a temporary copy so a save FM is writing to is never touched or locked."""
    with tempfile.TemporaryDirectory(prefix=TEMP_PREFIX) as tmp:
        copy = Path(tmp) / "save.fm"
        shutil.copyfile(src, copy)
        return load_save(copy, club_uid)


def finish_extras(state: AppState, staged: SaveLoad, load_id: int) -> None:
    """Background: read game time for the save just opened, then let the next read go.

    Owns state.heavy, which _load acquired, and always releases it. A result for a save the
    user has since replaced is dropped.
    """
    try:
        try:
            full: Squad | None = staged.finish()
        except Exception:  # noqa: BLE001 - game time is optional; the plan is already up
            staged.close()
            full = None
        with state.lock:
            if state.load_id == load_id:
                if full is not None:
                    state.squad = full
                state.extras_pending = False
    finally:
        state.heavy.release()


TEMP_PREFIX = "fm-mentor-"


def sweep_temp(max_age_hours: float = 12, now: float | None = None) -> int:
    """Delete save copies left behind when the app was closed mid-read. Returns how many.

    Only folders with the app's own prefix, and only old ones, so a second running copy of
    the app never loses a save it is reading.
    """
    now = time.time() if now is None else now
    removed = 0
    try:
        entries = list(Path(tempfile.gettempdir()).glob(TEMP_PREFIX + "*"))
    except OSError:
        return 0
    for entry in entries:
        try:
            if entry.is_dir() and now - entry.stat().st_mtime > max_age_hours * 3600:
                shutil.rmtree(entry, ignore_errors=True)
                removed += 1
        except OSError:
            continue
    return removed


def start_copy_load(src: Path, club_uid: int | None = None, stage=None) -> SaveLoad:
    """Like read_save_copy, but leaves the copy open for the season extras.

    The temporary copy is deleted when the SaveLoad finishes or is closed.
    """
    if stage is not None:
        stage("copy", {})
    tmp = Path(tempfile.mkdtemp(prefix=TEMP_PREFIX))

    def cleanup() -> None:
        shutil.rmtree(tmp, ignore_errors=True)

    try:
        copy = tmp / "save.fm"
        shutil.copyfile(src, copy)
    except BaseException:
        cleanup()
        raise
    return start_load(copy, club_uid, cleanup=cleanup, stage=stage)  # cleans up if it fails


def clubs_in_copy(src: Path) -> list[dict[str, Any]]:
    with tempfile.TemporaryDirectory(prefix=TEMP_PREFIX) as tmp:
        copy = Path(tmp) / "save.fm"
        shutil.copyfile(src, copy)
        return list_clubs(copy)


# Read every possible mentor once, whatever the age settings, so changing them is instant.
MARKET_MIN_AGE = LIMITS["min_mentor_age"][0]


def market_in_copy(src: Path, club_uid: int) -> Market:
    """Read the whole database from a temporary copy, like read_save_copy."""
    cfg = AuditConfig(min_mentor_age=MARKET_MIN_AGE)
    with tempfile.TemporaryDirectory(prefix=TEMP_PREFIX) as tmp:
        copy = Path(tmp) / "save.fm"
        shutil.copyfile(src, copy)
        return load_market(
            copy, club_uid, MARKET_MIN_AGE, MAX_AGE, keep=lambda p: worth_considering(p, cfg)
        )


def budget_from(body: dict[str, Any], key: str) -> int | None:
    """A budget typed by the user. Empty means no limit."""
    value = (body.get("budget") or {}).get(key)
    if value in (None, ""):
        return None
    value = int(float(value))
    if value < 0:
        raise ValueError("A budget can't be negative.")
    return value


def bug_report(message: str, exc: BaseException | None = None) -> str:
    """What to paste into a bug report: versions, the error, and where it happened.

    Frames are trimmed to package/file names, so no folder (or Windows user name) leaks into
    a public post.
    """
    info = about()
    lines = [
        f"Mentoring Optimizer {info['app']}",
        f"Save reader (fmsave) {info['fmsave'] or 'not installed'}",
        f"{platform.system()} {platform.release()}, Python {platform.python_version()}",
        "",
        message,
    ]
    if exc is not None and exc.__traceback__ is not None:
        for frame in traceback.extract_tb(exc.__traceback__)[-5:]:
            where = "/".join(Path(frame.filename).parts[-2:])
            lines.append(f"  at {where}:{frame.lineno} in {frame.name}")
    return "\n".join(lines)


def load_token(body: dict[str, Any]) -> str | None:
    """The page's own name for this load, so it can cancel it."""
    token = body.get("load")
    return token if isinstance(token, str) and 0 < len(token) <= MAX_LOAD_TOKEN else None


def settings_from(body: dict[str, Any]) -> dict[str, int]:
    settings = {}
    for key, (lo, hi) in LIMITS.items():
        if key in body:
            value = int(body[key])
            if not lo <= value <= hi:
                raise ValueError(f"{key.replace('_', ' ')} must be between {lo} and {hi}.")
            settings[key] = value
    return settings


MOVED = "That player isn't in the squad any more. Reload the plan."


def edited_groups(value: Any, squad: Squad) -> list[list[int]]:
    """The groups a page sent for an edited plan, checked against the squad (ValueError if not)."""
    if not isinstance(value, list) or len(value) > 40:
        raise ValueError("Couldn't read that plan. Reload it and try again.")
    known = {p.uid for p in squad.players}
    seen: set[int] = set()
    out = []
    for group in value:
        if not isinstance(group, list) or not group or len(group) > 10:
            raise ValueError("Couldn't read that plan. Reload it and try again.")
        for uid in group:
            if isinstance(uid, bool) or not isinstance(uid, int) or uid not in known or uid in seen:
                raise ValueError(MOVED)
            seen.add(uid)
        out.append(list(group))
    return out


def make_handler(state: AppState) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        server_version = f"fm-mentor-opt/{__version__}"

        def log_message(self, *args: Any) -> None:  # keep the console quiet
            pass

        # ------------------------------------------------------------ helpers
        def _send(self, status: int, body: bytes, content_type: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, payload: Any, status: int = 200) -> None:
            self._send(status, json.dumps(payload).encode(), "application/json")

        def _error(self, message: str, status: int = 400, exc: BaseException | None = None) -> None:
            self._json({"error": message, "report": bug_report(message, exc)}, status)

        def _body_json(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length") or 0)
            return json.loads(self.rfile.read(length) or b"{}") if length else {}

        def _analysis(self, settings: dict[str, int] | None = None) -> None:
            with state.lock:
                squad = state.squad
                if squad is None:
                    return self._error("Open a save first.", HTTPStatus.CONFLICT)
                earlier = earlier_than(state.checkins, state.current) if state.current else []
                previous = earlier[-1].squad if earlier else None  # for Home's "changed since"
                report = build_report(
                    squad,
                    **(settings or {}),
                    remembered=state.remembered,
                    previous=previous,
                    edited=state.edited,
                    compare_suggested=True,
                )
                report["ticked"] = sorted(state.ticked)
                if state.source:
                    state.last_plan = remember(
                        report, state.source, squad.game_date, state.ticked, state.edited
                    )
                report["source"] = state.source
                report["reloadable"] = state.source_path is not None
                report["club_picked"] = bool(
                    state.source_path and state.settings.club_for(state.source_path) is not None
                )
                # The app worked the club out itself, so let the user correct it.
                report["club_guessed"] = bool(state.source_path and squad.club_guessed)
                report["path"] = str(state.source_path) if state.source_path else None
                report["progress"] = progress_payload(state, report["settings"]["max_mentee_age"])
                report["plan_text"] = plan_text(report)
                report["history_points"] = history_points(state.checkins, AuditConfig())
                report["extras_pending"] = state.extras_pending
            state.save_plan()  # keep this plan for the next visit; the last visit stays on show
            self._json(report)

        def _load(
            self,
            loader,
            source: str,
            settings: dict[str, int],
            demo: bool = False,
            path: Path | None = None,
            keep_baseline: bool = False,
            token: str | None = None,
            size_mb: float | None = None,
        ) -> None:
            """Read a save with `loader(stage)` and show its plan.

            `stage(name, info)` reports progress for GET /api/progress and stops the read
            (LoadCancelled) once the page has cancelled this load's token.
            """
            mtime = path.stat().st_mtime if path else None  # before reading: don't miss a save
            if size_mb is None and path is not None:
                size_mb = round(path.stat().st_size / 1_048_576, 1)
            started = time.monotonic()
            rate = state.settings.read_rate or DEFAULT_READ_RATE
            mine = {
                "load": token,
                "stage": "waiting",
                "started": started,
                "stage_started": started,
                "size_mb": size_mb,
                "estimate": round(rate * size_mb, 1) if size_mb is not None else None,
                "club": None,
                "players": None,
            }
            with state.lock:
                state.progress = mine
            timing: dict[str, float] = {}

            def cancelled() -> bool:
                return token is not None and token in state.cancelled

            def stage(name: str, info: dict[str, Any]) -> None:
                now = time.monotonic()
                with state.lock:
                    if cancelled():
                        raise LoadCancelled
                    timing[name] = now
                    if state.progress is mine:
                        mine.update(stage=name, stage_started=now)
                        mine.update({k: v for k, v in info.items() if k in ("club", "players")})

            state.heavy.acquire()  # one save in memory at a time: wait for any read still going
            staged: SaveLoad | None = None
            handed_over = False  # True once the extras thread owns the lock and the save
            try:
                try:
                    if cancelled():
                        raise LoadCancelled
                    result = loader(stage)
                except LoadCancelled:
                    return self._json({"cancelled": True})  # not an error: the page asked for it
                except NoManagedClub as exc:
                    if path is None:  # an uploaded copy: we can't search it again later
                        return self._error(f"{exc} Pick the save from the list instead.")
                    # Ask the user which club is theirs instead of stopping here.
                    return self._json(
                        {"error": str(exc), "need_club": True, "path": str(path)},
                        HTTPStatus.CONFLICT,
                    )
                except ValueError as exc:
                    return self._error(str(exc))
                except Exception as exc:  # noqa: BLE001 - shown to the user, not swallowed
                    return self._error(
                        "Couldn't read this save. If FM27 was just patched, the save reader may "
                        f"need an update. Details: {type(exc).__name__}: {exc}",
                        HTTPStatus.UNPROCESSABLE_ENTITY,
                        exc,
                    )
                staged = result if isinstance(result, SaveLoad) else None
                squad = staged.squad if staged is not None else result
                with state.lock:
                    if cancelled():  # cancelled after the last stage: drop it all the same
                        return self._json(
                            {"cancelled": True}
                        )  # not an error: the page asked for it
                    state.load_id += 1
                    load_id = state.load_id
                    state.extras_pending = staged is not None
                    baseline = state.baseline_id if keep_baseline else None
                    state.squad, state.source, state.baseline_id = squad, source, baseline
                    state.source_path, state.loaded_mtime = path, mtime
                    state.demo, state.market = demo, None
                    state.remembered = None if demo else state.memory.load(squad.club_name, source)
                    state.ticked = set(state.remembered.ticked) if state.remembered else set()
                    state.edited = state.remembered.edited if state.remembered else None
                    state.last_plan = None
                    if demo:
                        state.checkins = demo_checkins(squad)
                        state.current = state.checkins[-1]
                    else:
                        try:
                            state.current = state.history.record(squad, source)
                            state.checkins = state.history.all(squad.club_name, source=source)
                        except OSError:  # can't write the history folder: still show the plan
                            state.current, state.checkins = None, []
                if staged is not None:
                    threading.Thread(
                        target=finish_extras, args=(state, staged, load_id), daemon=True
                    ).start()
                    handed_over = True
                if size_mb and size_mb >= 1 and "players" in timing and "groups" in timing:
                    try:  # how fast this PC reads players, for the next estimate
                        state.settings.set_read_rate(
                            (timing["groups"] - timing["players"]) / size_mb
                        )
                    except (OSError, ValueError):
                        pass
            finally:
                with state.lock:
                    if state.progress is mine:
                        state.progress = None
                if not handed_over:
                    if staged is not None:
                        staged.close()
                    state.heavy.release()
            self._analysis(settings)

        def _progress(self) -> None:
            with state.lock:
                p = state.progress
                if p is None:
                    return self._json({"stage": None})
                now = time.monotonic()
                self._json(
                    {
                        "load": p["load"],
                        "stage": p["stage"],
                        "elapsed": round(now - p["started"], 1),
                        "stage_elapsed": round(now - p["stage_started"], 1),
                        "size_mb": p["size_mb"],
                        "estimate": p["estimate"],
                        "club": p["club"],
                        "players": p["players"],
                    }
                )

        # ------------------------------------------------------------ routes
        def _stranger(self) -> bool:
            """A request from another website's page: refused before anything happens."""
            if from_this_app(self.headers.get("Host"), self.headers.get("Origin")):
                return False
            self._error("Forbidden", HTTPStatus.FORBIDDEN)
            return True

        def do_GET(self) -> None:  # noqa: N802
            if self._stranger():
                return
            state.lifecycle.ping()
            if self.path in ("/", "/index.html"):
                return self._send(
                    200, themed_page(state.settings.theme), "text/html; charset=utf-8"
                )
            if self.path == "/api/save-status":
                with state.lock:
                    return self._json(save_status(state))
            if self.path == "/api/saves":
                return self._saves()
            if self.path == "/api/progress":  # how far the save being opened has got
                return self._progress()
            if self.path == "/api/extras":  # is game time still being read?
                with state.lock:
                    return self._json({"pending": state.extras_pending, "load_id": state.load_id})
            found = static_file(self.path, resources.files("fm_mentor_opt").joinpath("static"))
            if found is not None:
                return self._send(200, *found)
            self._error("Not found", HTTPStatus.NOT_FOUND)

        def _saves(self) -> None:
            folders = state.settings.extra_folders
            saves = find_saves(extra_folders=folders)
            visits = last_visits(state.history.root)
            for s in saves:
                s["last"] = visits.get(club_key(Path(s["path"]).name))
            self._json(
                {
                    "saves": saves,
                    "folders": folders,
                    "version": __version__,
                }
            )

        def do_POST(self) -> None:  # noqa: N802
            if self._stranger():
                return
            if self.path == "/api/bye":  # the page is closing (or reloading)
                state.lifecycle.bye()
                return self._json({"ok": True})
            state.lifecycle.ping()
            if self.path == "/api/ping":
                return self._json({"ok": True})
            try:
                if self.path == "/api/upload":
                    return self._upload()
                if self.path == "/api/share-card":
                    return self._share_card()
                body = self._body_json()
                settings = settings_from(body)
            except (ValueError, json.JSONDecodeError) as exc:
                return self._error(str(exc))

            if self.path == "/api/folders":
                try:
                    folder = folder_from_input(str(body.get("path", "")))
                except ValueError as exc:
                    return self._error(str(exc))
                state.settings.add_folder(folder)
                return self._saves()
            if self.path == "/api/folders/remove":
                state.settings.remove_folder(str(body.get("path", "")))
                return self._saves()
            if self.path == "/api/open":
                path = Path(str(body.get("path", "")))
                if path.suffix.lower() != ".fm" or not path.is_file():
                    return self._error("That file isn't an FM save (.fm) or no longer exists.")
                club = body.get("club")
                if isinstance(club, dict) and club.get("uid") is not None:
                    uid = int(club["uid"])
                    state.settings.remember_club(path, uid, str(club.get("name", "")))
                else:
                    uid = state.settings.club_for(path)
                return self._load(
                    lambda stage: start_copy_load(path, uid, stage),
                    path.name,
                    settings,
                    path=path,
                    token=load_token(body),
                )
            if self.path == "/api/theme":
                theme = body.get("theme")
                if not isinstance(theme, str) or theme not in THEMES:
                    return self._error("Pick Graphite, Home kit or Pitch by day.")
                try:
                    state.settings.set_theme(theme)
                except OSError as exc:
                    return self._error("Couldn't save the theme.", 500, exc)
                return self._json({"theme": theme})
            if self.path == "/api/cancel":
                token = body.get("load")
                if not isinstance(token, str) or not 0 < len(token) <= MAX_LOAD_TOKEN:
                    return self._error("Nothing to cancel.")
                with state.lock:
                    if len(state.cancelled) > 1000:  # a long session: forget the oldest ones
                        state.cancelled.clear()
                    state.cancelled.add(token)
                    if state.progress is not None and state.progress["load"] == token:
                        state.progress = None
                return self._json({"cancelled": token})
            if self.path == "/api/tick":
                return self._tick(body)
            if self.path == "/api/score":
                return self._score(body, settings)
            if self.path == "/api/plan":
                return self._plan(body, settings)
            if self.path == "/api/forget-club":
                state.settings.forget_club(Path(str(body.get("path", ""))))
                return self._json({"ok": True})
            if self.path == "/api/clubs":
                return self._clubs(Path(str(body.get("path", ""))), str(body.get("query", "")))
            if self.path == "/api/reload":
                with state.lock:
                    path, source = state.source_path, state.source
                if path is None:
                    return self._error(
                        "This save can't be reloaded. Pick it from the list instead."
                    )
                if not path.is_file():
                    return self._error("The save file has been moved or deleted.")
                uid = state.settings.club_for(path)
                return self._load(
                    lambda stage: start_copy_load(path, uid, stage),
                    source,
                    settings,
                    path=path,
                    keep_baseline=True,
                )
            if self.path == "/api/demo":
                demo = Path(str(resources.files("fm_mentor_opt").joinpath("data/demo_squad.json")))
                return self._load(
                    lambda stage: load_json(demo),
                    "Sample squad",
                    settings,
                    demo=True,
                    token=load_token(body),
                )
            if self.path == "/api/market":
                return self._market(body, settings)
            if self.path == "/api/analyze":
                if "baseline" in body:
                    with state.lock:
                        state.baseline_id = str(body["baseline"])
                return self._analysis(settings)
            self._error("Not found", HTTPStatus.NOT_FOUND)

        def _market(self, body: dict[str, Any], settings: dict[str, int]) -> None:
            with state.lock:
                squad, market, path = state.squad, state.market, state.source_path
                demo, load_id = state.demo, state.load_id
                last = state.remembered  # compare signings against the plan the app shows
            if squad is None:
                return self._error("Open a save first.", HTTPStatus.CONFLICT)
            if market is None:
                if demo:
                    market = load_market_json(Path(str(_asset_path("data/demo_market.json"))))
                elif path is None:
                    return self._error(
                        "The market can only be searched for a save picked from the list."
                    )
                elif squad.club_uid is None or not path.is_file():
                    return self._error("Open the save again, then search the market.")
                else:
                    try:
                        with state.heavy:  # after any game time still being read
                            market = market_in_copy(path, squad.club_uid)
                    except Exception as exc:  # noqa: BLE001 - shown to the user
                        return self._error(
                            "Couldn't search this save's players. "
                            f"Details: {type(exc).__name__}: {exc}",
                            HTTPStatus.UNPROCESSABLE_ENTITY,
                            exc,
                        )
                with state.lock:
                    if state.load_id == load_id:  # the user didn't open another save meanwhile
                        state.market = market
            try:
                if "budget" in body:
                    transfer, wage = budget_from(body, "transfer"), budget_from(body, "wage")
                else:  # first search: start from the budget in the save
                    transfer, wage = market.transfer_budget, market.wage_room
            except (TypeError, ValueError):
                return self._error("Budgets must be whole numbers, or empty for no limit.")
            cfg = AuditConfig(
                max_mentee_age=settings.get("max_mentee_age", 21),
                min_mentor_age=settings.get("min_mentor_age", 24),
            )
            result = search_market(
                squad,
                market,
                cfg,
                transfer_budget=transfer,
                wage_budget=wage,
                max_group_size=settings.get("max_group_size", 3),
                remembered=[[m.uid for m in g] for g in last.groups] if last else None,
            )
            payload = market_json(result)
            payload["save_budget"] = {
                "transfer": market.transfer_budget,
                "wage": market.wage_room,
            }
            self._json(payload)

        def _tick(self, body: dict[str, Any]) -> None:
            """Tick or untick a step of the plan by hand; remembered with the save's plan."""
            key, done = body.get("key"), body.get("done")
            if (
                not isinstance(key, str)
                or not TICK_KEY.fullmatch(key)
                or not isinstance(done, bool)
            ):
                return self._error("Couldn't tick that step. Reload the save and try again.")
            with state.lock:
                if state.squad is None:
                    return self._error("Open a save first.", HTTPStatus.CONFLICT)
                (state.ticked.add if done else state.ticked.discard)(key)
                ticked = sorted(state.ticked)
                plan = state.last_plan
                if plan is not None:
                    plan = state.last_plan = plan.model_copy(update={"ticked": ticked})
            state.save_plan()  # the newest plan, after any write still in flight
            self._json({"ticked": ticked})

        def _share_card(self) -> None:
            """Save the share card the page drew, into Pictures (else Downloads, else home)."""
            length = int(self.headers.get("Content-Length") or 0)
            if not 0 < length <= SHARE_LIMIT:
                # Read what was sent (up to a cap) so the page gets this answer, not a broken pipe.
                left = min(max(length, 0), 8 * SHARE_LIMIT)
                while left > 0:
                    chunk = self.rfile.read(min(left, 65536))
                    if not chunk:
                        break
                    left -= len(chunk)
                return self._error("That picture is too big to save. Try Share card again.")
            if self.headers.get("Content-Type", "").split(";")[0].strip() != "image/png":
                self.rfile.read(length)
                return self._error("That isn't a picture the app made. Try Share card again.")
            data = self.rfile.read(length)
            if not data.startswith(PNG_MAGIC):
                return self._error("That isn't a picture the app made. Try Share card again.")
            with state.lock:
                squad = state.squad
            if squad is None:
                return self._error("Open a save first.", HTTPStatus.CONFLICT)
            try:
                path = save_share_card(data, squad.club_name, squad.game_date, share_card_folder())
            except OSError as exc:
                return self._error(
                    "Couldn't save the card. Check there's room on the disk.", 500, exc
                )
            self._json({"path": str(path), "folder": str(path.parent), "name": path.name})

        def _score(self, body: dict[str, Any], settings: dict[str, int]) -> None:
            """Score a plan being edited, without keeping it: the same numbers as the report."""
            with state.lock:
                squad = state.squad
            if squad is None:
                return self._error("Open a save first.", HTTPStatus.CONFLICT)
            try:
                groups = edited_groups(body.get("groups"), squad)
            except ValueError as exc:
                return self._error(str(exc))
            r = build_report(squad, **settings, edited=groups)
            self._json(
                {"groups": r["groups"], "warnings": r["trait_warnings"], "coverage": r["coverage"]}
            )

        def _plan(self, body: dict[str, Any], settings: dict[str, int]) -> None:
            """Keep the user's own plan (groups), or go back to the suggested one (null)."""
            with state.lock:
                squad = state.squad
            if squad is None:
                return self._error("Open a save first.", HTTPStatus.CONFLICT)
            try:
                groups = (
                    None if body.get("groups") is None else edited_groups(body["groups"], squad)
                )
            except ValueError as exc:
                return self._error(str(exc))
            with state.lock:
                state.edited = groups
            self._analysis(settings)

        def _clubs(self, path: Path, query: str) -> None:
            if path.suffix.lower() != ".fm" or not path.is_file():
                return self._error("That save no longer exists.")
            key = str(path.resolve()).lower()
            with state.lock:
                clubs = state.club_lists.get(key)
            if clubs is None:  # the first search reads the save once; later ones are instant
                try:
                    clubs = clubs_in_copy(path)
                except Exception as exc:  # noqa: BLE001 - shown to the user
                    return self._error(
                        f"Couldn't read the clubs in this save: {type(exc).__name__}: {exc}",
                        HTTPStatus.UNPROCESSABLE_ENTITY,
                    )
                with state.lock:
                    state.club_lists[key] = clubs
            self._json({"clubs": search_clubs(clubs, query), "total": len(clubs)})

        def _upload(self) -> None:
            name = Path(unquote(self.headers.get("X-Filename", "upload.fm"))).name
            length = int(self.headers.get("Content-Length") or 0)
            if not name.lower().endswith(".fm"):
                return self._error("Drop an FM save file (it ends in .fm).")
            if not 0 < length <= MAX_UPLOAD:
                return self._error("That file is empty or too large to be a save.")
            with tempfile.TemporaryDirectory(prefix=TEMP_PREFIX) as tmp:
                dest = Path(tmp) / "save.fm"
                with dest.open("wb") as f:
                    remaining = length
                    while remaining:
                        chunk = self.rfile.read(min(remaining, 1 << 20))
                        if not chunk:
                            break
                        f.write(chunk)
                        remaining -= len(chunk)
                self._load(
                    lambda stage: load_save(dest, stage=stage),
                    name,
                    {},
                    token=self.headers.get("X-Load") or None,
                    size_mb=round(length / 1_048_576, 1),
                )

    return Handler


def _free_port(preferred: int) -> int:
    for port in range(preferred, preferred + 50):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
    return 0


def create_server(
    port: int = 8765, history_dir: Path | None = None, settings_path: Path | None = None
) -> tuple[ThreadingHTTPServer, AppState]:
    root = app_data_dir()
    if history_dir is not None and settings_path is None:
        settings_path = history_dir.parent / "settings.json"  # tests: keep everything together
    state = AppState(
        History(history_dir or root / "history"),
        Settings(settings_path or root / "settings.json"),
    )
    server = ThreadingHTTPServer(
        ("127.0.0.1", _free_port(port) if port else 0), make_handler(state)
    )
    return server, state
