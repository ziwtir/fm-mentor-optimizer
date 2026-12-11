"""Opening a save in two stages: the plan at once, game time in the background.

The background step brings the usual risks of threads. These tests pin each one down:
the one-save-in-memory lock is always released, late results for a replaced save are
dropped, the temporary copy is always deleted, and a second save waits its turn.
"""

import json
import os
import sys
import tempfile
import threading
import time
import types
from datetime import date
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
from conftest import FakeSave, FakeTable
from test_load_save import fake_player
from test_web import call

from fm_mentor_opt import web
from fm_mentor_opt.adapter import NoManagedClub, SaveLoad, load_save, start_load
from fm_mentor_opt.models import GameTime

BORN, KID = date(1996, 2, 1), date(2014, 3, 1)


def stat(uid, minutes):
    return NS(
        player_uid=uid,
        kind=NS(value="overall"),
        team_id=70,
        club_uid=7,
        starts=minutes // 90,
        substitute_appearances=0,
        minutes=minutes,
        average_rating=None,
    )


class SlowSave(FakeSave):
    """A save whose season statistics can be held back until a test lets them go."""

    def __init__(self, name="Test United", gate=None, stats_error=None):
        players = [
            fake_player(1, "Vet", 31, BORN, "mc"),
            fake_player(2, "Kid", 17, KID, "stc", personality=9),
        ]
        super().__init__(players, [], [NS(club_uid=7, club_name=name)])
        self.gate, self.stats_error = gate, stats_error
        self.stats_calls, self.closed = 0, False

    def player_season_stats(self):
        self.stats_calls += 1
        if self.gate is not None:
            assert self.gate.wait(10), "test never released the statistics"
        if self.stats_error:
            raise self.stats_error
        return FakeTable([stat(1, 1800), stat(2, 120)])

    def player_promises(self):
        return FakeTable()


def install(monkeypatch, opener):
    mod = types.ModuleType("fmsave")
    mod.open = opener
    monkeypatch.setitem(sys.modules, "fmsave", mod)


# ---------------------------------------------------------------- SaveLoad


def test_finish_adds_game_time_closes_and_cleans_up_once(monkeypatch):
    save, cleaned = SlowSave(), []
    install(monkeypatch, lambda path: save)
    staged = start_load("x.fm", cleanup=lambda: cleaned.append(1))
    assert staged.squad.players[0].game_time is None  # not read yet
    assert not save.closed and save.stats_calls == 0

    full = staged.finish()
    assert {p.name: p.game_time for p in full.players} == {
        "Vet": GameTime(starts=20, minutes=1800),
        "Kid": GameTime(starts=1, minutes=120),
    }
    assert save.closed and cleaned == [1]
    assert staged.finish() is staged.squad  # again: no error, nothing re-read
    staged.close()
    assert cleaned == [1] and save.stats_calls == 1


def test_close_without_finish_never_reads_statistics(monkeypatch):
    save, cleaned = SlowSave(), []
    install(monkeypatch, lambda path: save)
    staged = start_load("x.fm", cleanup=lambda: cleaned.append(1))
    staged.close()
    staged.close()
    assert save.closed and cleaned == [1] and save.stats_calls == 0
    assert staged.finish() is staged.squad


def test_failing_statistics_still_close_the_save(monkeypatch):
    save = SlowSave(stats_error=RuntimeError("unsupported layout"))
    install(monkeypatch, lambda path: save)
    full = start_load("x.fm").finish()
    assert all(p.game_time is None for p in full.players) and save.closed


def test_a_failed_open_runs_cleanup(monkeypatch):
    cleaned = []

    def broken(path):
        raise OSError("not a save")

    install(monkeypatch, broken)
    with pytest.raises(OSError):
        start_load("x.fm", cleanup=lambda: cleaned.append(1))
    assert cleaned == [1]


def test_no_club_closes_the_save_and_cleans_up(monkeypatch):
    save, cleaned = SlowSave(), []
    save._c = []  # the save names no managed club, and nothing else gives it away
    save._p = [fake_player(9, "Stranger", 28, BORN, "dc", club_uid=99)]
    install(monkeypatch, lambda path: save)
    with pytest.raises(NoManagedClub) as caught:
        start_load("x.fm", cleanup=lambda: cleaned.append(1))
    assert "between jobs" in str(caught.value)
    assert save.closed and cleaned == [1]


def test_load_save_reads_extras_unless_told_not_to(monkeypatch):
    saves = []

    def opener(path):
        saves.append(SlowSave())
        return saves[-1]

    install(monkeypatch, opener)
    assert load_save("x.fm").players[0].game_time is not None
    assert load_save("x.fm", extras=False).players[0].game_time is None
    assert [s.stats_calls for s in saves] == [1, 0] and all(s.closed for s in saves)


# ---------------------------------------------------------------- the app


@pytest.fixture
def app(tmp_path):
    saves = tmp_path / "saves"
    saves.mkdir()
    for name in ("first.fm", "second.fm", "broken.fm"):
        (saves / name).write_bytes(b"fm")
    server, state = web.create_server(0, history_dir=tmp_path / "data" / "history")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}", saves, state
    server.shutdown()
    server.server_close()


def wait_until(check, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.02)
    return False


def extras_pending(base):
    _, body = call(base + "/api/extras")
    return json.loads(body)["pending"]


def test_the_plan_comes_first_and_game_time_follows(app, monkeypatch):
    base, saves, state = app
    gate = threading.Event()
    install(monkeypatch, lambda path: SlowSave(gate=gate))

    status, body = call(base + "/api/open", {"path": str(saves / "first.fm")})
    report = json.loads(body)
    assert status == 200 and report["club"] == "Test United"  # while statistics are held
    assert all(p["game_time"] is None for p in report["squad"])
    assert extras_pending(base)

    gate.set()
    assert wait_until(lambda: not extras_pending(base))
    _, body = call(base + "/api/analyze", {})
    minutes = {p["name"]: p["game_time"]["minutes"] for p in json.loads(body)["squad"]}
    assert minutes == {"Vet": 1800, "Kid": 120}
    assert state.heavy.acquire(timeout=1)  # released by the background step
    state.heavy.release()


def test_a_second_save_waits_and_the_first_ones_late_result_is_dropped(app, monkeypatch):
    base, saves, state = app
    gate = threading.Event()

    def opener(path):
        # The app reads a temporary copy; which save it was shows in the copy's folder name.
        return SlowSave(name="Second FC") if opened else SlowSave(name="First FC", gate=gate)

    opened = []

    def recording(path):
        save = opener(path)
        opened.append(save)
        return save

    install(monkeypatch, recording)
    call(base + "/api/open", {"path": str(saves / "first.fm")})
    second: dict = {}
    t = threading.Thread(
        target=lambda: second.update(r=call(base + "/api/open", {"path": str(saves / "second.fm")}))
    )
    t.start()
    time.sleep(0.3)
    assert "r" not in second  # waiting: the first save is still in memory
    assert len(opened) == 1

    gate.set()
    t.join(5)
    status, body = second["r"]
    assert status == 200 and json.loads(body)["club"] == "Second FC"
    assert wait_until(lambda: not extras_pending(base))
    _, body = call(base + "/api/analyze", {})
    assert json.loads(body)["club"] == "Second FC"  # First FC's late result didn't land
    assert all(s.closed for s in opened)


def test_the_lock_is_released_after_errors(app, monkeypatch):
    base, saves, state = app

    def broken(path):
        raise OSError("not a save")

    install(monkeypatch, broken)
    status, _ = call(base + "/api/open", {"path": str(saves / "broken.fm")})
    assert status == 422
    install(monkeypatch, lambda path: SlowSave(stats_error=RuntimeError("bad statistics")))
    status, _ = call(base + "/api/open", {"path": str(saves / "first.fm")})
    assert status == 200
    assert wait_until(lambda: not extras_pending(base))
    assert state.heavy.acquire(timeout=1)
    state.heavy.release()


def test_temporary_copies_are_deleted(app, monkeypatch):
    base, saves, state = app
    install(monkeypatch, lambda path: SlowSave())
    before = set(Path(tempfile.gettempdir()).glob(web.TEMP_PREFIX + "*"))
    call(base + "/api/open", {"path": str(saves / "first.fm")})
    assert wait_until(lambda: not extras_pending(base))
    assert wait_until(
        lambda: set(Path(tempfile.gettempdir()).glob(web.TEMP_PREFIX + "*")) <= before
    )


def test_finish_extras_survives_a_crash():
    state = web.AppState(history=None)  # type: ignore[arg-type]
    state.heavy.acquire()
    state.load_id, state.extras_pending = 3, True

    class Exploding(SaveLoad):
        def __init__(self):
            self.closed = 0

        def finish(self):
            raise MemoryError("out of memory")  # an Exception: caught, the plan stays up

        def close(self):
            self.closed += 1

    staged = Exploding()
    web.finish_extras(state, staged, 3)
    assert staged.closed == 1 and not state.extras_pending
    assert state.heavy.acquire(timeout=1)  # released

    class Interrupted(Exploding):
        def finish(self):
            raise KeyboardInterrupt  # not an Exception: passes through, lock still released

    with pytest.raises(KeyboardInterrupt):
        web.finish_extras(state, Interrupted(), 3)
    assert state.heavy.acquire(timeout=1)


def test_sweep_temp_only_removes_old_app_folders(tmp_path, monkeypatch):
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path))
    old, fresh = tmp_path / "fm-mentor-old", tmp_path / "fm-mentor-new"
    other = tmp_path / "someone-else"
    for folder in (old, fresh, other):
        folder.mkdir()
        (folder / "save.fm").write_bytes(b"x")
    day_ago = time.time() - 24 * 3600
    os.utime(old, (day_ago, day_ago))
    os.utime(other, (day_ago, day_ago))
    assert web.sweep_temp() == 1
    assert not old.exists() and fresh.exists() and other.exists()


# ---------------------------------------------------------------- loading in stages


def test_stages_are_reported_in_order(monkeypatch):
    seen = []
    install(monkeypatch, lambda path: SlowSave())
    start_load("x.fm", stage=lambda name, info: seen.append((name, info))).close()
    assert seen == [("club", {}), ("players", {"club": "Test United"}), ("groups", {"players": 2})]


class GatedSave(SlowSave):
    """Holds the players stage until the test lets it go."""

    def __init__(self, gate, **kw):
        super().__init__(**kw)
        self.players_gate = gate

    def players(self):
        assert self.players_gate.wait(10), "test never released the players"
        return super().players()


def progress(base):
    return json.loads(call(base + "/api/progress")[1])


def test_progress_reports_the_stage(app, monkeypatch):
    base, saves, state = app
    gate = threading.Event()
    install(monkeypatch, lambda path: GatedSave(gate))
    done = {}
    t = threading.Thread(
        target=lambda: done.update(
            r=call(base + "/api/open", {"path": str(saves / "first.fm"), "load": "a1"})
        )
    )
    t.start()
    assert wait_until(lambda: progress(base)["stage"] == "players")
    p = progress(base)
    assert p["load"] == "a1" and p["club"] == "Test United"
    assert p["size_mb"] == 0.0 and isinstance(p["estimate"], (int, float))
    assert p["stage_elapsed"] >= 0 and p["elapsed"] >= p["stage_elapsed"]
    gate.set()
    t.join(5)
    assert done["r"][0] == 200
    assert progress(base) == {"stage": None}


def test_a_cancelled_read_never_replaces_the_next_save(app, monkeypatch):
    base, saves, state = app
    gate = threading.Event()
    opened = []

    def opener(path):
        save = SlowSave(name="Second FC") if opened else GatedSave(gate, name="First FC")
        opened.append(save)
        return save

    install(monkeypatch, opener)
    first, second = {}, {}
    a = threading.Thread(
        target=lambda: first.update(
            r=call(base + "/api/open", {"path": str(saves / "first.fm"), "load": "a1"})
        )
    )
    a.start()
    assert wait_until(lambda: progress(base)["stage"] == "players")
    assert call(base + "/api/cancel", {"load": "a1"})[0] == 200
    b = threading.Thread(
        target=lambda: second.update(
            r=call(base + "/api/open", {"path": str(saves / "second.fm"), "load": "b1"})
        )
    )
    b.start()
    gate.set()
    a.join(5)
    b.join(5)
    status, body = first["r"]
    assert status == 200 and json.loads(body) == {"cancelled": True}
    status, body = second["r"]
    assert status == 200 and json.loads(body)["club"] == "Second FC"
    assert wait_until(lambda: not extras_pending(base))
    assert json.loads(call(base + "/api/analyze", {})[1])["club"] == "Second FC"
    assert all(s.closed for s in opened)
    assert state.heavy.acquire(timeout=1)
    state.heavy.release()


def test_a_cancel_that_arrives_first_still_cancels(app, monkeypatch):
    # The page posts Cancel straight after Open; the two can reach the app in either order.
    base, saves, state = app
    install(monkeypatch, lambda path: SlowSave())
    assert call(base + "/api/cancel", {"load": "early"})[0] == 200
    status, body = call(base + "/api/open", {"path": str(saves / "first.fm"), "load": "early"})
    assert status == 200 and json.loads(body) == {"cancelled": True}
    assert call(base + "/api/analyze", {})[0] == 409  # nothing was opened


def test_cancel_needs_a_load(app):
    base, _, _ = app
    for body in ({}, {"load": 5}, {"load": "x" * 200}):
        assert call(base + "/api/cancel", body)[0] == 400, body


def test_the_players_stage_time_is_remembered(app, monkeypatch):
    base, saves, state = app
    big = saves / "big.fm"
    with big.open("wb") as f:
        f.truncate(3 * 1024 * 1024)  # 3 MB, so the rate is worth keeping

    class Sleepy(SlowSave):
        def players(self):
            time.sleep(0.3)  # 0.3 s for 3 MB
            return super().players()

    install(monkeypatch, lambda path: Sleepy())
    assert state.settings.read_rate is None
    assert call(base + "/api/open", {"path": str(big)})[0] == 200
    assert 0.09 <= state.settings.read_rate <= 0.2
