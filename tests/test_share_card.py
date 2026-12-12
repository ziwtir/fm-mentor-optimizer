"""The share card is saved by the app itself (pywebview blocks browser downloads)."""

import json
import threading
import urllib.error
import urllib.request
from datetime import date

import pytest
from test_load_save import fake_player
from test_web import call

import fm_mentor_opt.web as web
from fm_mentor_opt.share import save_share_card, share_card_folder, share_card_name

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


def test_share_card_saved_with_a_safe_name(tmp_path):
    name = share_card_name('A/B:C*?"<>|', date(2033, 3, 5))
    assert not any(c in name for c in '<>:"/\\|?*') and name.endswith(" 2033-03-05.png")
    assert name.startswith("Mentoring plan A-B-C")
    first = save_share_card(PNG, "MK Dons", date(2033, 3, 5), tmp_path)
    second = save_share_card(PNG, "MK Dons", date(2033, 3, 5), tmp_path)
    assert first.name == "Mentoring plan MK Dons 2033-03-05.png"
    assert second.name == "Mentoring plan MK Dons 2033-03-05 (2).png"
    assert first.read_bytes() == PNG


def test_a_save_with_no_date_still_gets_a_name():
    assert share_card_name("MK Dons", None) == "Mentoring plan MK Dons.png"


def test_share_card_folder_prefers_pictures(tmp_path):
    assert share_card_folder(tmp_path) == tmp_path  # nothing else there: home
    (tmp_path / "Downloads").mkdir()
    assert share_card_folder(tmp_path) == tmp_path / "Downloads"
    (tmp_path / "Pictures").mkdir()
    assert share_card_folder(tmp_path) == tmp_path / "Pictures"


@pytest.fixture
def app(tmp_path, fake_fmsave, monkeypatch):
    fake_fmsave([fake_player(1, "Vet", 31, date(2000, 1, 1), "mc", personality=14)])
    save = tmp_path / "saves" / "career.fm"
    save.parent.mkdir()
    save.write_bytes(b"fm")
    out = tmp_path / "out"
    out.mkdir()
    monkeypatch.setattr(web, "share_card_folder", lambda: out)
    server, state = web.create_server(0, history_dir=tmp_path / "data" / "history")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}", save, out
    server.shutdown()
    server.server_close()


def post_png(base, data, kind="image/png"):
    req = urllib.request.Request(
        base + "/api/share-card", data=data, headers={"Content-Type": kind}
    )
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def test_share_card_saves_into_the_folder(app):
    base, save, out = app
    call(base + "/api/open", {"path": str(save)})
    status, body = post_png(base, PNG)
    assert status == 200 and (out / body["name"]).read_bytes() == PNG and body["folder"] == str(out)


def test_share_card_refuses_non_png(app):
    base, save, _ = app
    call(base + "/api/open", {"path": str(save)})
    assert post_png(base, b"hello there")[0] == 400
    assert post_png(base, PNG, kind="text/plain")[0] == 400


def test_share_card_size_limit(app):
    base, save, out = app
    call(base + "/api/open", {"path": str(save)})
    status, body = post_png(base, PNG + b"\x00" * (5 * 1024 * 1024))
    assert status == 400 and not list(out.iterdir())


def test_share_card_needs_a_save(app):
    base, _, _ = app
    assert post_png(base, PNG)[0] == 409
