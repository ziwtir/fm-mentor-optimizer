import json
import threading
import urllib.error
import urllib.request
from datetime import date

import pytest
from conftest import make_player

from fm_mentor_opt import web
from fm_mentor_opt.adapter import find_saves
from fm_mentor_opt.history import History
from fm_mentor_opt.models import Squad
from fm_mentor_opt.settings import Settings, folder_from_input


def post(url, body):
    req = urllib.request.Request(
        url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(req) as res:
            return res.status, json.loads(res.read())
    except urllib.error.HTTPError as err:
        return err.code, json.loads(err.read())


@pytest.fixture
def app(tmp_path, monkeypatch):
    # Never look at this PC's real FM folders. (Setting HOME isn't enough on Windows, where
    # Path.home() reads USERPROFILE and Documents comes from the shell.)
    monkeypatch.setattr("fm_mentor_opt.adapter.save_folders", lambda *a, **k: [])
    srv, state = web.create_server(0, history_dir=tmp_path / "app" / "history")
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}", tmp_path, state
    srv.shutdown()
    srv.server_close()


def test_add_a_folder_and_its_saves_appear(app):
    url, tmp, state = app
    saves_dir = tmp / "D drive" / "FM saves"
    saves_dir.mkdir(parents=True)
    (saves_dir / "MK Dons.fm").write_bytes(b"x")
    status, data = post(url + "/api/folders", {"path": f'"{saves_dir}"'})  # pasted with quotes
    assert status == 200
    assert [s["name"] for s in data["saves"]] == ["MK Dons"]
    assert data["saves"][0]["game"] == "FM saves"
    # remembered for next time
    assert Settings(tmp / "app" / "settings.json").extra_folders == [str(saves_dir)]


def test_pasting_the_save_file_path_adds_its_folder(app, tmp_path):
    url, tmp, _ = app
    saves_dir = tmp / "elsewhere"
    saves_dir.mkdir()
    (saves_dir / "career.fm").write_bytes(b"x")
    _, data = post(url + "/api/folders", {"path": str(saves_dir / "career.fm")})
    assert data["folders"] == [str(saves_dir)]


def test_helpful_errors(tmp_path):
    with pytest.raises(ValueError, match="Couldn't find"):
        folder_from_input(str(tmp_path / "nope"))
    with pytest.raises(ValueError, match="no FM saves"):
        folder_from_input(str(tmp_path))
    with pytest.raises(ValueError, match="Paste"):
        folder_from_input("   ")


def test_remove_a_folder(app):
    url, tmp, _ = app
    d = tmp / "saves"
    d.mkdir()
    (d / "a.fm").write_bytes(b"x")
    post(url + "/api/folders", {"path": str(d)})
    _, data = post(url + "/api/folders/remove", {"path": str(d)})
    assert data["folders"] == [] and data["saves"] == []


def test_same_save_is_not_listed_twice(tmp_path):
    games = tmp_path / "Documents" / "Sports Interactive" / "Football Manager 27" / "games"
    games.mkdir(parents=True)
    (games / "career.fm").write_bytes(b"x")
    assert len(find_saves(tmp_path, extra_folders=[str(games)])) == 1


def _squad(on, det):
    return Squad(club_name="MK Dons", players=[make_player(1, 18, det)], game_date=on)


def test_check_ins_from_different_saves_never_mix(tmp_path):
    history = History(tmp_path)
    history.record(_squad(date(2032, 8, 15), 10), "faketest.fm")
    history.record(_squad(date(2032, 8, 15), 14), "MK Dons career.fm")  # same club, same day
    history.record(_squad(date(2033, 3, 26), 15), "MK Dons career.fm")
    career = history.all("MK Dons", source="MK Dons career.fm")
    assert [c.squad.players[0].determination for c in career] == [14, 15]
    test = history.all("MK Dons", source="faketest.fm")
    assert [c.squad.players[0].determination for c in test] == [10]


def _fm_folder(root, *parts):
    d = root.joinpath(*parts)
    d.mkdir(parents=True)
    return d


def test_finds_saves_in_a_documents_folder_moved_to_another_drive(tmp_path):
    from fm_mentor_opt.adapter import save_folders

    moved = tmp_path / "D" / "Documents"
    games = _fm_folder(moved, "Sports Interactive", "Football Manager 27", "games")
    (games / "career.fm").write_bytes(b"x")
    folders = save_folders(tmp_path / "home", env={}, documents=moved)
    assert (games, "Football Manager 27") in folders


def test_finds_fm_cloud_saves(tmp_path):
    from fm_mentor_opt.adapter import save_folders

    local = tmp_path / "AppData" / "Local"
    cloud = _fm_folder(local, "Sports Interactive", "Football Manager 27", "cloud", "games")
    (cloud / "cloud career.fm").write_bytes(b"x")
    folders = save_folders(tmp_path / "home", env={"LOCALAPPDATA": str(local)})
    assert (cloud, "Football Manager 27 (cloud)") in folders


def test_finds_saves_sorted_into_subfolders(tmp_path):
    games = _fm_folder(tmp_path, "Documents", "Sports Interactive", "Football Manager 27", "games")
    (games / "top.fm").write_bytes(b"x")
    sub = games / "Wrexham"
    sub.mkdir()
    (sub / "wrexham.fm").write_bytes(b"x")
    assert {s["name"] for s in find_saves(tmp_path)} == {"top", "wrexham"}


def test_game_pass_style_folder_names_are_found(tmp_path):
    games = _fm_folder(
        tmp_path, "Documents", "Sports Interactive", "Football Manager 2027", "games"
    )
    (games / "career.fm").write_bytes(b"x")
    assert [s["game"] for s in find_saves(tmp_path)] == ["Football Manager 2027"]


def test_settings_remember_a_picked_club_per_save(tmp_path):
    save = tmp_path / "career.fm"
    save.write_bytes(b"fm")
    settings = Settings(tmp_path / "settings.json")
    assert settings.club_for(save) is None
    settings.remember_club(save, 7, "Bognor Regis Town")
    assert Settings(tmp_path / "settings.json").club_for(save) == 7  # survives a restart
    settings.forget_club(save)
    assert Settings(tmp_path / "settings.json").club_for(save) is None
