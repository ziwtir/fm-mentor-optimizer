"""Fixes from the review of part 2 (themes and the split page)."""

import json
import ntpath
import re
import threading
import time
import urllib.error
import urllib.request
from pathlib import PureWindowsPath

import pytest
from page_files import STATIC

from fm_mentor_opt.settings import Settings
from fm_mentor_opt.web import create_server, static_file

CSS = (STATIC / "css" / "base.css").read_text("utf-8")

# ---------------------------------------------------------------- the file route on Windows

# A Windows disk, so the Windows path rules (drive letters, "C:..") can be checked on any OS.
DISK = {
    r"c:\app\static\css\base.css": b"x{}",
    r"c:\app\static\fonts\f\f.ttf": b"ttf",
    r"d:\secrets.txt": b"SECRET",
    r"c:\users\me\notes.txt": b"NOTES",
}


class WinPath(PureWindowsPath):
    def _key(self) -> str:
        drive, rest = ntpath.splitdrive(str(self))
        rest = rest if rest.startswith("\\") else "\\" + rest  # "D:x" is relative to D:'s root
        return ntpath.normpath(drive + rest).lower()

    def read_bytes(self) -> bytes:
        try:
            return DISK[self._key()]
        except KeyError:
            raise FileNotFoundError(str(self)) from None

    def _children(self):
        here = self._key().rstrip("\\") + "\\"
        return {k[len(here) :].split("\\")[0] for k in DISK if k.startswith(here)}

    def is_file(self) -> bool:
        return self._key() in DISK

    def is_dir(self) -> bool:
        return bool(self._children())

    def iterdir(self):
        return [self / name for name in sorted(self._children())]


ROOT = WinPath(r"C:\app\static")


def test_the_windows_root_serves_its_own_files():
    assert static_file("/css/base.css", ROOT) == (b"x{}", "text/css; charset=utf-8")
    assert static_file("/fonts/f/f.ttf", ROOT)[0] == b"ttf"


@pytest.mark.parametrize(
    "path",
    [
        "/css/D:/secrets.txt",
        "/fonts/D:/secrets.txt",
        "/css/C:../C:../C:../users/me/notes.txt",
        "/css/C:..",
        "/fonts/CON.ttf",
        "/css/NUL.css",
        "/js/aux.js",
    ],
)
def test_no_drive_letter_or_device_name_leaves_the_folder(path):
    assert static_file(path, ROOT) is None


# ---------------------------------------------------------------- only this app's own pages


@pytest.fixture
def server_port(tmp_path):
    server, _ = create_server(0, history_dir=tmp_path / "history")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server.server_address[1]
    server.shutdown()
    server.server_close()


def raw(port, path, body=None, headers=None):
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}{path}",
        data=None if body is None else json.dumps(body).encode(),
        headers={"Content-Type": "application/json", **(headers or {})},
    )
    try:
        with urllib.request.urlopen(req) as res:
            return res.status
    except urllib.error.HTTPError as err:
        return err.code


def test_a_page_from_another_site_is_turned_away(server_port):
    # DNS rebinding: a website's own name pointed at 127.0.0.1. The Host header gives it away.
    assert raw(server_port, "/api/saves", headers={"Host": f"evil.example:{server_port}"}) == 403
    assert raw(server_port, "/css/base.css", headers={"Host": "evil.example"}) == 403
    # A cross-site form or fetch: the browser names the page it came from.
    origin = {"Origin": "http://evil.example"}
    assert raw(server_port, "/api/theme", {"theme": "kit"}, headers=origin) == 403
    assert raw(server_port, "/api/demo", {}, headers={"Origin": "null"}) == 403


def test_the_apps_own_window_is_let_in(server_port):
    assert raw(server_port, "/api/saves") == 200
    assert raw(server_port, "/api/saves", headers={"Host": f"localhost:{server_port}"}) == 200
    me = {"Origin": f"http://127.0.0.1:{server_port}"}
    assert raw(server_port, "/api/theme", {"theme": "kit"}, headers=me) == 200


# ---------------------------------------------------------------- settings.json never breaks


def test_settings_are_never_seen_half_written(tmp_path):
    path = tmp_path / "settings.json"
    settings = Settings(path)
    settings.add_folder(tmp_path)
    stop, broken, failed = threading.Event(), [], []

    def write():
        try:
            for i in range(300):
                settings.set_theme(("graphite", "kit", "pitch")[i % 3])
        except OSError as e:  # on Windows: "Access is denied" while the reader has it open
            failed.append(e)

    def read():
        while not stop.is_set():
            try:
                json.loads(path.read_text(encoding="utf-8"))
            except ValueError:
                broken.append(1)
            except OSError:
                pass
            # A breath between reads, as nothing reads the settings nonstop: on Windows the
            # file can't be replaced while it's open, and a reader that never lets go is no PC.
            time.sleep(0.001)

    reader = threading.Thread(target=read)
    reader.start()
    writers = [threading.Thread(target=write) for _ in range(4)]
    for w in writers:
        w.start()
    for w in writers:
        w.join()
    stop.set()
    reader.join()
    assert not broken, f"{len(broken)} reads saw a half-written file"
    assert not failed, failed[0]
    assert Settings(path).extra_folders == [str(tmp_path)]


# ---------------------------------------------------------------- reading the page


def test_long_titles_wrap_instead_of_scrolling():
    # "Borussia Mönchengladbach", "Lazaros Christodoulopoulos": Figtree and Rubik have no
    # condensed width, so a long word must be allowed to break.
    assert re.search(r"h1, h2, h3 \{[^}]*overflow-wrap: anywhere", CSS)
    assert re.search(r"\.panel header > div \{[^}]*min-width: 0", CSS)


def test_no_control_hides_its_focus_ring():
    assert "outline: none" not in CSS and "outline: 0" not in CSS


def test_placeholders_are_readable():
    rule = re.search(r"::placeholder \{([^}]*)\}", CSS)
    assert rule and "var(--muted)" in rule.group(1) and "opacity: 1" in rule.group(1)


def test_controls_are_44px_tall():
    for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", CSS):
        m = re.search(r"min-height: (\d+)px", body)
        if m and re.search(r"\b(input|select)\b", sel) and "checkbox" not in sel:
            assert int(m.group(1)) >= 44, sel.strip()
