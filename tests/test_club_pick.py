"""When a save doesn't say which club is yours, the app asks and remembers the answer."""

import json
import threading
from datetime import date
from types import SimpleNamespace as NS

import pytest
from test_load_save import fake_player
from test_web import call

from fm_mentor_opt.web import create_server


@pytest.fixture
def app(tmp_path, fake_fmsave):
    born = date(2000, 1, 1)
    players = [
        fake_player(1, "Vet", 31, born, "mc"),
        fake_player(2, "Kid", 17, date(2010, 3, 1), "stc", personality=9),
        fake_player(3, "Away", 25, born, "dc", club_uid=8),
    ]
    # fmsave's club records call their id `uid` (other tables say club_uid)
    all_clubs = [NS(uid=7, name="Bognor Regis Town"), NS(uid=8, name="Worthing")]
    fake_fmsave(players, clubs=[], all_clubs=all_clubs)  # the save doesn't say
    save = tmp_path / "saves" / "lower league.fm"
    save.parent.mkdir()
    save.write_bytes(b"fm")
    server, _ = create_server(0, history_dir=tmp_path / "data" / "history")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}", save
    server.shutdown()
    server.server_close()


def test_asks_for_the_club_then_remembers_it(app):
    base, save = app
    status, body = call(base + "/api/open", {"path": str(save)})
    asked = json.loads(body)
    assert status == 409 and asked["need_club"] and asked["path"] == str(save)

    status, body = call(base + "/api/clubs", {"path": str(save), "query": "bognor"})
    clubs = json.loads(body)["clubs"]
    assert status == 200 and [c["name"] for c in clubs] == ["Bognor Regis Town"]

    club = {"uid": clubs[0]["uid"], "name": clubs[0]["name"]}
    status, body = call(base + "/api/open", {"path": str(save), "club": club})
    report = json.loads(body)
    assert status == 200 and report["club"] == "Bognor Regis Town" and report["club_picked"]
    assert [p["name"] for p in report["squad"]] == ["Vet", "Kid"]

    # Next time (or after FM saves again) it opens straight away.
    status, body = call(base + "/api/open", {"path": str(save)})
    assert status == 200 and json.loads(body)["club"] == "Bognor Regis Town"
    status, body = call(base + "/api/reload", {})
    assert status == 200

    # "Not your club?" forgets it, so the app asks again.
    call(base + "/api/forget-club", {"path": str(save)})
    status, body = call(base + "/api/open", {"path": str(save)})
    assert status == 409 and json.loads(body)["need_club"]


def test_club_search_needs_a_real_save(app):
    base, save = app
    status, body = call(base + "/api/clubs", {"path": str(save.with_name("gone.fm")), "query": "x"})
    assert status == 400
