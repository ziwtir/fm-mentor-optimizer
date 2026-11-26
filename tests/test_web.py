"""Run the real local server on a free port and talk to it over HTTP."""

import json
import threading
import urllib.error
import urllib.request

import pytest

from fm_mentor_opt.adapter import build_notes, find_saves
from fm_mentor_opt.web import create_server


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
