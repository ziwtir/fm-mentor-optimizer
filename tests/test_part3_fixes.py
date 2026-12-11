"""Fixes from the part 3 review: hand ticks in the last-visit line, and safe plan-file writes."""

import json
import os
import threading
import time
from datetime import date

import pytest
from test_load_save import fake_player
from test_plan_memory import remembered
from test_web import call

from fm_mentor_opt import plan_memory
from fm_mentor_opt.plan_memory import PlanMemory, group_key
from fm_mentor_opt.web import create_server


@pytest.fixture
def app(tmp_path, fake_fmsave):
    born = date(2000, 1, 1)
    fake_fmsave(
        [
            fake_player(1, "Vet", 31, born, "mc", personality=14),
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


def test_last_visit_counts_hand_ticks(app):
    # An online save's groups are only ever ticked by hand: the plan screen's "Last visit"
    # line must count those ticks, as the meter and the start screen do.
    base, save, _ = app
    first = json.loads(call(base + "/api/open", {"path": str(save)})[1])
    key = "g:" + ",".join(str(u) for u in sorted(m["uid"] for m in first["groups"][0]["members"]))
    assert call(base + "/api/tick", {"key": key, "done": True})[0] == 200
    again = json.loads(call(base + "/api/open", {"path": str(save)})[1])
    assert again["memory"]["set_up"] == 1 and again["memory"]["total"] == len(first["groups"])


def test_two_quick_ticks_on_a_slow_disk_both_stay(app, monkeypatch):
    base, save, state = app
    call(base + "/api/open", {"path": str(save)})
    real = PlanMemory.save
    delays = iter([0.3, 0.0])

    def slow(self, club, plan):
        time.sleep(next(delays, 0.0))  # a disk (or virus scanner) that takes a moment
        real(self, club, plan)

    monkeypatch.setattr(PlanMemory, "save", slow)
    first = threading.Thread(
        target=lambda: call(base + "/api/tick", {"key": "out:1", "done": True})
    )
    first.start()
    time.sleep(0.1)
    call(base + "/api/tick", {"key": "out:4", "done": True})
    first.join()
    on_disk = state.memory.load("Test United", state.source)
    assert sorted(on_disk.ticked) == ["out:1", "out:4"]


def test_a_plan_file_is_written_whole(tmp_path, monkeypatch):
    memory = PlanMemory(tmp_path)
    old = remembered([[(1, "mentor"), (2, "mentee"), (3, "mentee")]])
    memory.save("Test United", old)

    def broken_replace(src, dst):
        raise OSError("disk full")

    monkeypatch.setattr(plan_memory.os, "replace", broken_replace)
    newer = old.model_copy(update={"ticked": [group_key([1, 2, 3])]})
    with pytest.raises(OSError):
        memory.save("Test United", newer)
    monkeypatch.setattr(plan_memory.os, "replace", os.replace)
    kept = memory.load("Test United", old.source)
    assert kept is not None and kept.ticked == []  # the old plan, whole
    folder = memory.path("Test United", old.source).parent
    assert [p.name for p in folder.iterdir()] == [memory.path("Test United", old.source).name]
