"""Run the app as a desktop program: its own window, and it quits when that window closes.

First choice is a real native window (pywebview: WebView2 inside a normal Windows window).
If that isn't available, the fallback is Edge or Chrome in "app mode": no tabs, no address
bar, own taskbar entry. We give it a dedicated profile folder so it runs as its own process,
which lets us notice when the user closes it. As a fallback (e.g. if the window was handed
to an already-running browser), the page sends a heartbeat and we stop when it goes quiet.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
import time
import traceback
import urllib.request
import webbrowser
from collections.abc import Callable, Mapping
from pathlib import Path

from .settings import THEME_BACKGROUNDS, Settings

APP_DIR_NAME = "FM-Mentor-Optimizer"


class Lifecycle:
    """Decides when the server should stop, based on what the page tells us."""

    def __init__(
        self,
        idle_timeout: float = 180.0,  # minimized windows only wake about once a minute
        bye_grace: float = 6.0,  # a page reload sends "bye" then pings again straight away
        first_contact: float = 120.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._clock = clock
        self.started = clock()
        self.last_ping: float | None = None
        self.bye_at: float | None = None
        self.idle_timeout, self.bye_grace, self.first_contact = (
            idle_timeout,
            bye_grace,
            first_contact,
        )

    def ping(self) -> None:
        self.last_ping = self._clock()
        self.bye_at = None

    def bye(self) -> None:
        self.bye_at = self._clock()

    def should_stop(self) -> bool:
        now = self._clock()
        if self.bye_at is not None and now - self.bye_at > self.bye_grace:
            return True
        if self.last_ping is None:
            return now - self.started > self.first_contact
        return now - self.last_ping > self.idle_timeout


def app_data_dir(env: Mapping[str, str] = os.environ) -> Path:
    base = env.get("LOCALAPPDATA") or str(Path.home() / ".local" / "share")
    return Path(base) / APP_DIR_NAME


def find_app_browser(env: Mapping[str, str] = os.environ) -> str | None:
    """Edge first (every Windows 10/11 PC has it), then Chrome."""
    candidates: list[Path] = []
    for key in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        base = env.get(key)
        if base:
            candidates.append(Path(base) / "Microsoft" / "Edge" / "Application" / "msedge.exe")
    for key in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        base = env.get(key)
        if base:
            candidates.append(Path(base) / "Google" / "Chrome" / "Application" / "chrome.exe")
    if sys.platform == "darwin":
        candidates += [
            Path("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"),
            Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
        ]
    for path in candidates:
        if path.is_file():
            return str(path)
    for name in ("msedge", "microsoft-edge", "google-chrome", "chromium", "chrome"):
        found = shutil.which(name)
        if found:
            return found
    return None


def window_command(browser: str, url: str, profile: Path) -> list[str]:
    return [
        browser,
        f"--app={url}",
        f"--user-data-dir={profile}",
        "--window-size=1320,900",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-features=Translate",
    ]


def open_window(url: str) -> subprocess.Popen | None:
    browser = find_app_browser()
    if browser is None:
        webbrowser.open(url)
        return None
    profile = app_data_dir() / "window"
    profile.mkdir(parents=True, exist_ok=True)
    return subprocess.Popen(
        window_command(browser, url, profile),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def already_running(port: int) -> bool:
    """True if our app already answers on this port (the user double-clicked it twice)."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/saves", timeout=0.8) as res:
            return "version" in json.loads(res.read())
    except Exception:  # noqa: BLE001 - anything else on the port just means "not us"
        return False


def window_background() -> str:
    """The saved theme's page colour, read from the settings file the server uses."""
    return THEME_BACKGROUNDS[Settings(app_data_dir() / "settings.json").theme]


def native_window(url: str) -> bool:
    """Show the app in a real native window (WebView2 inside a normal Windows window).

    Blocks until the user closes the window. Returns False if pywebview isn't available,
    so the caller can fall back to an Edge/Chrome app window.
    """
    try:
        import webview
    except ImportError:
        return False
    webview.create_window(
        "FM Mentoring Optimizer",
        url,
        width=1320,
        height=900,
        min_size=(960, 640),
        background_color=window_background(),
    )
    webview.start()
    return True


def _try_native_window(url: str) -> bool:
    try:
        return native_window(url)
    except Exception:  # noqa: BLE001 - e.g. WebView2 runtime missing: fall back, don't crash
        (app_data_dir() / "window-error.log").parent.mkdir(parents=True, exist_ok=True)
        (app_data_dir() / "window-error.log").write_text(traceback.format_exc(), encoding="utf-8")
        return False


def run_app(port: int = 8765, mode: str = "window") -> None:
    """mode: "window" (own app window), "browser" (a normal tab) or "none" (server only)."""
    from .web import create_server, sweep_temp

    if mode != "none" and already_running(port):
        url = f"http://127.0.0.1:{port}/"
        if mode == "browser":
            webbrowser.open(url)
        elif not _try_native_window(url):
            open_window(url)
        return

    sweep_temp()  # copies a previous run left behind when it was closed mid-read
    server, state = create_server(port)
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print(f"FM Mentoring Optimizer is running at {url}")

    try:
        if mode == "window" and _try_native_window(url):
            return  # the native window has been closed
        _wait_for_close(mode, url, state)
    finally:
        server.shutdown()
        server.server_close()


def _wait_for_close(mode: str, url: str, state) -> None:
    """Fallback path: Edge/Chrome app window or a browser tab, watched until it's closed."""
    proc = open_window(url) if mode == "window" else None
    if mode == "browser":
        webbrowser.open(url)
    print("Close the app window (or press Ctrl+C here) to quit.")

    started = time.monotonic()
    watching, checked = proc is not None, False
    try:
        while True:
            time.sleep(0.5)
            if watching and not checked and time.monotonic() - started > 5:
                checked = True
                # If the process already exited, the window was handed to another browser
                # process, so we can't watch it and rely on the page's heartbeat instead.
                watching = proc.poll() is None
            if watching and checked and proc.poll() is not None:
                break  # the user closed the window
            if mode != "none" and state.lifecycle.should_stop():
                break
    except KeyboardInterrupt:
        pass
