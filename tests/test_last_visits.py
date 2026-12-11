"""The start screen says how each save looked last time (IdeaStart board)."""

import json
import threading
from datetime import date, datetime

import pytest
from test_web import call

from fm_mentor_opt.plan_memory import PlanMemory, RememberedMember, RememberedPlan
from fm_mentor_opt.web import create_server, last_visits


def plan(source="Career.fm", groups=((1, 100, 101), (2, 102, 103)), **kw):
    return RememberedPlan(
        source=source,
        game_date=date(2033, 2, 17),
        saved_at=kw.pop("saved_at", datetime(2026, 12, 11, 18, 0)),
        groups=[
            [
                RememberedMember(uid=u, name=f"P{u}", role="mentor" if i == 0 else "mentee")
                for i, u in enumerate(g)
            ]
            for g in groups
        ],  # fmt: skip
        set_up=kw.pop("set_up", 0),
        **kw,
    )


def test_a_save_opened_before_says_how_far_it_got(tmp_path):
    PlanMemory(tmp_path).save(
        "MK Dons", plan(club="Milton Keynes Dons", already=["g:1,100,101"], ticked=["g:2,102,103"])
    )
    assert last_visits(tmp_path) == {
        "career-fm": {
            "club": "Milton Keynes Dons",
            "game_date": "2033-02-17",
            "groups": 2,
            "done": 2,
        }
    }


def test_the_newest_plan_for_a_save_wins(tmp_path):
    PlanMemory(tmp_path).save("Old Club", plan(club="Old Club", saved_at=datetime(2026, 1, 1)))
    PlanMemory(tmp_path).save("New Club", plan(club="New Club", groups=((1, 100),)))
    assert last_visits(tmp_path)["career-fm"]["club"] == "New Club"


def test_part1_plan_files_count_their_set_up_groups(tmp_path):
    path = PlanMemory(tmp_path).path("X FC", "Career.fm")
    path.parent.mkdir(parents=True)
    path.write_text(
        '{"source": "Career.fm", "game_date": null, "saved_at": "2026-12-11T18:00:00",'
        ' "groups": [[{"uid": 1, "name": "P1", "role": "mentor"}]], "set_up": 1}',
        encoding="utf-8",
    )
    assert last_visits(tmp_path)["career-fm"] == {
        "club": "", "game_date": None, "groups": 1, "done": 1,
    }  # fmt: skip


def test_damaged_plan_file_is_ignored(tmp_path):
    PlanMemory(tmp_path).save("X FC", plan())
    bad = tmp_path / "y-fc" / "plans" / "other-fm.json"
    bad.parent.mkdir(parents=True)
    bad.write_text("{", encoding="utf-8")
    assert set(last_visits(tmp_path)) == {"career-fm"}
    assert last_visits(tmp_path / "missing") == {}


@pytest.fixture
def server(tmp_path):
    server, state = create_server(0, history_dir=tmp_path / "data" / "history")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}", state
    server.shutdown()
    server.server_close()


def test_saves_list_part1_plan_files(server, tmp_path):
    base, state = server
    folder = tmp_path / "saves"
    folder.mkdir()
    (folder / "Career.fm").write_bytes(b"fm")
    (folder / "Fresh start.fm").write_bytes(b"fm")
    PlanMemory(state.history.root).save("X FC", plan(set_up=1))
    saves = json.loads(call(base + "/api/folders", {"path": str(folder)})[1])["saves"]
    last = {s["name"]: s["last"] for s in saves}
    assert last["Career"] == {"club": "", "game_date": "2033-02-17", "groups": 2, "done": 1}


def test_saves_never_opened_have_no_last(server, tmp_path):
    base, _ = server
    folder = tmp_path / "saves"
    folder.mkdir()
    (folder / "Fresh start.fm").write_bytes(b"fm")
    saves = json.loads(call(base + "/api/folders", {"path": str(folder)})[1])["saves"]
    assert [s["last"] for s in saves if s["name"] == "Fresh start"] == [None]
