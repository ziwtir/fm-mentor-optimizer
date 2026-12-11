"""Run the real local server on a free port and talk to it over HTTP."""

import json
import threading
import urllib.error
import urllib.request
from datetime import date

import pytest
from test_load_save import fake_player

from fm_mentor_opt.adapter import build_notes, find_saves
from fm_mentor_opt.web import create_server, static_file


@pytest.fixture
def base_url(tmp_path):
    server, _ = create_server(0, history_dir=tmp_path / "history")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def call(url, body=None, headers=None, raw=None):
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    req = urllib.request.Request(
        url, data=data, headers=headers or {"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(req) as res:
            return res.status, res.read()
    except urllib.error.HTTPError as err:
        return err.code, err.read()


def test_serves_the_page(base_url):
    status, body = call(base_url + "/")
    assert status == 200 and b"Mentoring Optimizer" in body


def test_analyze_before_opening_a_save(base_url):
    status, body = call(base_url + "/api/analyze", {})
    assert status == 409 and "Open a save" in json.loads(body)["error"]


def test_demo_then_change_settings(base_url):
    status, body = call(base_url + "/api/demo", {})
    report = json.loads(body)
    assert status == 200 and report["club"] == "Sample FC" and report["groups"]

    status, body = call(base_url + "/api/analyze", {"max_group_size": 3})
    report = json.loads(body)
    assert status == 200
    assert all(len(g["members"]) <= 3 for g in report["groups"])


def test_rejects_out_of_range_settings(base_url):
    call(base_url + "/api/demo", {})
    status, body = call(base_url + "/api/analyze", {"max_group_size": 40})
    assert status == 400 and "between 3 and 8" in json.loads(body)["error"]


def test_rejects_paths_that_are_not_saves(base_url, tmp_path):
    not_a_save = tmp_path / "notes.txt"
    not_a_save.write_text("hi")
    status, body = call(base_url + "/api/open", {"path": str(not_a_save)})
    assert status == 400 and ".fm" in json.loads(body)["error"]


def test_upload_rejects_wrong_file_type(base_url):
    status, body = call(
        base_url + "/api/upload",
        raw=b"hello",
        headers={"X-Filename": "photo.png", "Content-Type": "application/octet-stream"},
    )
    assert status == 400


def test_unknown_route(base_url):
    assert call(base_url + "/api/nope")[0] == 404


def test_find_saves(tmp_path):
    games = tmp_path / "Documents" / "Sports Interactive" / "Football Manager 27" / "games"
    games.mkdir(parents=True)
    (games / "Career.fm").write_bytes(b"x" * 10)
    (games / "last save overwrite backup.fm").write_bytes(b"x")
    (games / "readme.txt").write_text("not a save")
    saves = find_saves(tmp_path)
    assert {s["name"] for s in saves} == {"Career", "last save overwrite backup"}
    assert {s["game"] for s in saves} == {"Football Manager 27"}
    assert [s["is_backup"] for s in saves if s["name"] == "Career"] == [False]


def test_notes_explain_unverified_builds():
    msg = ("test_save.fm was saved by FM27 build 27.1.1+2511875, an unverified build: "
           "fmsave 0.14.5 has no full set of layouts for it.")  # fmt: skip
    notes = build_notes([msg], skipped=["Somebody"])
    assert "27.1.1+2511875" in notes[0]
    assert "Somebody" in notes[1]
    assert build_notes([], []) == []


@pytest.fixture
def app(tmp_path, fake_fmsave):
    born = date(2000, 1, 1)
    fake_fmsave(
        [
            fake_player(1, "Vet", 31, born, "mc", personality=14),  # 15 flags his Controversy
            fake_player(2, "Kid", 17, date(2010, 3, 1), "stc", personality=9),
            fake_player(4, "Kid 2", 18, date(2009, 3, 1), "mc", personality=9),
        ]
    )
    save = tmp_path / "saves" / "career.fm"
    save.parent.mkdir()
    save.write_bytes(b"fm")
    server, state = create_server(0, history_dir=tmp_path / "data" / "history")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}", save, state
    server.shutdown()
    server.server_close()


def test_the_last_visit_is_remembered(app):
    base, save, state = app
    first = json.loads(call(base + "/api/open", {"path": str(save)})[1])
    assert first["groups"] and first["memory"] is None
    second = json.loads(call(base + "/api/open", {"path": str(save)})[1])
    assert second["memory"] == {
        "game_date": second["memory"]["game_date"],
        "set_up": 0,
        "total": len(first["groups"]),
        "changes": [],
    }
    assert state.memory.path("Test United", state.source).exists()


def test_a_settings_change_keeps_the_last_visit(app):
    base, save, _ = app
    call(base + "/api/open", {"path": str(save)})
    opened = json.loads(call(base + "/api/open", {"path": str(save)})[1])
    changed = json.loads(call(base + "/api/analyze", {"max_mentee_age": 20})[1])
    assert changed["memory"] == opened["memory"]


def test_a_damaged_plan_file_still_shows_the_plan(app):
    base, save, state = app
    first = json.loads(call(base + "/api/open", {"path": str(save)})[1])
    state.memory.path("Test United", state.source).write_text("{", encoding="utf-8")
    again = json.loads(call(base + "/api/open", {"path": str(save)})[1])
    assert again["memory"] is None
    assert [g["members"] for g in again["groups"]] == [g["members"] for g in first["groups"]]


def _static_root(tmp_path):
    files = {
        "css/a.css": "x{}",
        "js/b.js": "let b",
        "fonts/f/F.ttf": "ttf",
        "fonts/f/OFL.txt": "ofl",
        "index.html": "<p>",
        "secret.json": "{}",
    }
    for rel, body in files.items():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(body)
    return tmp_path


def test_static_files_are_served_with_their_types(tmp_path):
    root = _static_root(tmp_path)
    assert static_file("/css/a.css", root) == (b"x{}", "text/css; charset=utf-8")
    assert static_file("/js/b.js", root)[1] == "text/javascript; charset=utf-8"
    assert static_file("/fonts/f/F.ttf", root)[1] == "font/ttf"
    assert static_file("/fonts/f/OFL.txt", root)[1] == "text/plain; charset=utf-8"


@pytest.mark.parametrize(
    "path",
    [
        "/css/../secret.json",
        "/css/%2e%2e/secret.json",
        "/js/..%2fsecret.json",
        "/js\\..\\secret.json",
        "/secret.json",
        "/index.html",
        "/css//a.css",
        "/css/missing.css",
        "/css/a.css.bak",
        "/data/demo_squad.json",
        "/fonts/f/F.ttf?x=1",
        "/fonts/../../web.py",
    ],
)
def test_nothing_else_is_served(tmp_path, path):
    assert static_file(path, _static_root(tmp_path)) is None


def test_the_server_sends_404_for_unknown_files(base_url):
    status, _ = call(base_url + "/css/nope.css")  # no body: a GET
    assert status == 404


def test_the_page_comes_in_the_saved_theme(base_url):
    status, body = call(base_url + "/")
    assert b'<html lang="en" data-theme="graphite">' in body
    status, body = call(base_url + "/api/theme", {"theme": "kit"})
    assert status == 200 and json.loads(body) == {"theme": "kit"}
    status, body = call(base_url + "/")
    assert status == 200 and b'<html lang="en" data-theme="kit">' in body


def test_an_unknown_theme_is_refused(base_url):
    for theme in ("neon", ["kit"], None):
        status, body = call(base_url + "/api/theme", {"theme": theme})
        assert (
            status == 400
            and json.loads(body)["error"] == "Pick Graphite, Home kit or Pitch by day."
        )
    status, body = call(base_url + "/")
    assert b'data-theme="graphite"' in body


def test_ticks_survive_reopening(app):
    base, save, state = app
    call(base + "/api/open", {"path": str(save)})
    status, body = call(base + "/api/tick", {"key": "g:1,2,4", "done": True})
    assert status == 200 and json.loads(body) == {"ticked": ["g:1,2,4"]}
    again = json.loads(call(base + "/api/open", {"path": str(save)})[1])
    assert again["ticked"] == ["g:1,2,4"]
    call(base + "/api/tick", {"key": "g:1,2,4", "done": False})
    assert json.loads(call(base + "/api/open", {"path": str(save)})[1])["ticked"] == []


def test_a_settings_change_keeps_the_ticks(app):
    base, save, _ = app
    call(base + "/api/open", {"path": str(save)})
    call(base + "/api/tick", {"key": "out:1", "done": True})
    changed = json.loads(call(base + "/api/analyze", {"max_mentee_age": 20})[1])
    assert changed["ticked"] == ["out:1"]
    assert json.loads(call(base + "/api/open", {"path": str(save)})[1])["ticked"] == ["out:1"]


def test_tick_rejects_bad_input(app):
    base, save, _ = app
    assert call(base + "/api/tick", {"key": "g:1", "done": True})[0] == 409  # nothing open
    call(base + "/api/open", {"path": str(save)})
    for body in (
        {"key": "g:1;rm", "done": True},
        {"key": "x:1", "done": True},
        {"key": "g:1", "done": "yes"},
        {"key": ["g:1"], "done": True},
        {"done": True},
    ):
        assert call(base + "/api/tick", body)[0] == 400, body


def test_demo_ticks_stay_in_memory(base_url, tmp_path):
    call(base_url + "/api/demo", {})
    status, body = call(base_url + "/api/tick", {"key": "g:1,2,3", "done": True})
    assert status == 200
    assert json.loads(call(base_url + "/api/analyze", {})[1])["ticked"] == ["g:1,2,3"]
    assert not list((tmp_path / "history").rglob("plans/*.json"))
