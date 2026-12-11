import json
import threading
import urllib.request

import pytest

from fm_mentor_opt import desktop
from fm_mentor_opt.desktop import Lifecycle, already_running, find_app_browser, window_command
from fm_mentor_opt.web import create_server


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_lifecycle_waits_for_first_contact():
    clock = FakeClock()
    life = Lifecycle(first_contact=120, clock=clock)
    clock.now += 100
    assert not life.should_stop()
    clock.now += 30
    assert life.should_stop()


def test_lifecycle_survives_a_page_reload():
    clock = FakeClock()
    life = Lifecycle(bye_grace=6, clock=clock)
    life.ping()
    life.bye()  # reload: "bye" from the old page...
    clock.now += 1
    life.ping()  # ...then the new page pings
    clock.now += 10
    assert not life.should_stop()


def test_lifecycle_stops_after_window_closes():
    clock = FakeClock()
    life = Lifecycle(bye_grace=6, clock=clock)
    life.ping()
    life.bye()
    clock.now += 7
    assert life.should_stop()


def test_lifecycle_stops_when_heartbeat_goes_quiet():
    clock = FakeClock()
    life = Lifecycle(idle_timeout=180, clock=clock)
    life.ping()
    clock.now += 170  # a minimized window pings rarely: keep going
    assert not life.should_stop()
    clock.now += 20
    assert life.should_stop()


def test_prefers_edge_then_chrome(tmp_path, monkeypatch):
    monkeypatch.setattr(desktop.shutil, "which", lambda name: None)
    edge = tmp_path / "x86" / "Microsoft" / "Edge" / "Application" / "msedge.exe"
    chrome = tmp_path / "pf" / "Google" / "Chrome" / "Application" / "chrome.exe"
    chrome.parent.mkdir(parents=True)
    chrome.write_text("")
    env = {"ProgramFiles(x86)": str(tmp_path / "x86"), "ProgramFiles": str(tmp_path / "pf")}
    assert find_app_browser(env) == str(chrome)
    edge.parent.mkdir(parents=True)
    edge.write_text("")
    assert find_app_browser(env) == str(edge)


def test_no_browser_found(monkeypatch):
    monkeypatch.setattr(desktop.shutil, "which", lambda name: None)
    monkeypatch.setattr(desktop.sys, "platform", "win32")
    assert find_app_browser({}) is None


def test_window_command_uses_app_mode_and_own_profile(tmp_path):
    cmd = window_command("msedge.exe", "http://127.0.0.1:8765/", tmp_path)
    assert "--app=http://127.0.0.1:8765/" in cmd
    assert f"--user-data-dir={tmp_path}" in cmd


@pytest.fixture
def running(tmp_path):
    server, state = create_server(0, history_dir=tmp_path / "history")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server.server_address[1], state
    server.shutdown()
    server.server_close()


def post(port, path):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=b"", method="POST")
    with urllib.request.urlopen(req) as res:
        return json.loads(res.read())


def test_ping_and_bye_reach_the_lifecycle(running):
    port, state = running
    assert post(port, "/api/ping") == {"ok": True}
    assert state.lifecycle.last_ping is not None and state.lifecycle.bye_at is None
    post(port, "/api/bye")
    assert state.lifecycle.bye_at is not None


def test_detects_a_running_copy_of_the_app(running):
    port, _ = running
    assert already_running(port)


def test_run_app_quits_when_the_window_closes(monkeypatch, tmp_path):
    class FakeWindow:
        """Stays open for a few seconds, like a user closing the window after using it."""

        def __init__(self) -> None:
            self.calls = 0

        def poll(self):
            self.calls += 1
            return 0 if self.calls > 12 else None  # 0.5 s per poll: closes after ~6 s

    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(desktop, "native_window", lambda url: False)  # no pywebview
    monkeypatch.setattr(desktop, "open_window", lambda url: FakeWindow())
    done = threading.Event()
    thread = threading.Thread(target=lambda: (desktop.run_app(port=0), done.set()), daemon=True)
    thread.start()
    assert done.wait(timeout=15), "run_app should return once the window is closed"


def test_prefers_the_native_window(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    calls = []
    monkeypatch.setattr(desktop, "native_window", lambda url: calls.append(url) or True)
    monkeypatch.setattr(desktop, "open_window", lambda url: pytest.fail("should not fall back"))
    desktop.run_app(port=0)
    assert calls and calls[0].startswith("http://127.0.0.1:")


def test_falls_back_when_the_native_window_fails(monkeypatch, tmp_path):
    def broken(url):
        raise RuntimeError("WebView2 runtime missing")

    class ClosedWindow:
        def __init__(self) -> None:
            self.calls = 0

        def poll(self):
            self.calls += 1
            return 0 if self.calls > 12 else None

    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(desktop, "native_window", broken)
    fallback = []
    monkeypatch.setattr(desktop, "open_window", lambda url: fallback.append(url) or ClosedWindow())
    desktop.run_app(port=0)
    assert fallback, "should open the Edge/Chrome app window instead"
    assert (
        "WebView2 runtime missing"
        in (tmp_path / "FM-Mentor-Optimizer" / "window-error.log").read_text()
    )


def test_the_window_opens_in_the_saved_theme_colour(monkeypatch, tmp_path):
    import sys
    import types

    from fm_mentor_opt.settings import Settings

    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    opened = {}
    fake = types.SimpleNamespace(
        create_window=lambda *a, **kw: opened.update(kw), start=lambda: None
    )
    monkeypatch.setitem(sys.modules, "webview", fake)
    assert desktop.native_window("http://127.0.0.1:1/")
    assert opened["background_color"] == "#101315"  # nothing saved yet: Graphite
    Settings(desktop.app_data_dir() / "settings.json").set_theme("pitch")
    desktop.native_window("http://127.0.0.1:1/")
    assert opened["background_color"] == "#F4F5EF"
