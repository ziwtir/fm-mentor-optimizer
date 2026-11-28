"""The plan the in-game mod asks for (`fm-mentor-opt game-plan`)."""

import json

import pytest
from conftest import FIXTURE

from fm_mentor_opt.adapter import load_json
from fm_mentor_opt.cli import main
from fm_mentor_opt.game_plan import (
    GAME_PLAN_NAME,
    build_game_plan,
    latest_save,
    wait_until_written,
    write_game_plan,
)
from fm_mentor_opt.models import MentoringGroup
from fm_mentor_opt.report import build_report


def test_plan_has_fm_ids_names_and_roles(squad):
    plan = build_game_plan(squad, build_report(squad), "career.fm")
    assert plan["format"] == 2 and plan["club"] == squad.club_name and plan["save"] == "career.fm"
    assert plan["save_group_count"] == len(squad.mentoring_groups)
    by_uid = squad.by_uid()
    for g in plan["groups"]:
        assert 1 <= len(g["members"]) <= 3
        for m in g["members"]:
            assert by_uid[m["uid"]].name == m["name"]
            assert m["role"] in {"mentor", "mentee", "other", "flagged"}


def test_kept_groups_remember_their_slot(squad):
    report = build_report(squad)
    first = [m["uid"] for m in report["groups"][0]["members"]]
    other = [p.uid for p in squad.players if p.uid not in first][:3]
    # The save already has the recommended first group, in FM's second slot.
    squad = squad.model_copy(
        update={
            "mentoring_groups": [
                MentoringGroup(label="Mentoring Group 2", member_uids=other, number=2),
                # FM's id 5: groups 1, 3 and 4 were deleted earlier, the ids don't shift.
                MentoringGroup(
                    label="Mentoring Group 5", member_uids=list(reversed(first)), number=5
                ),
            ]
        }
    )
    plan = build_game_plan(squad, build_report(squad), "career.fm")
    kept = [g for g in plan["groups"] if g["keep"]]
    assert {m["uid"] for m in kept[0]["members"]} == set(first)
    assert kept[0]["slot"] == 5
    assert all(g["slot"] is None for g in plan["groups"] if not g["keep"])
    assert [g["number"] for g in plan["current_groups"]] == [2, 5]
    assert plan["current_groups"][0]["uids"] == other


def test_find_save_by_name_looks_one_folder_down(tmp_path):
    from fm_mentor_opt.game_plan import find_save_by_name

    _fake_save(tmp_path, "games/Ritwiz Aryan - Ajman.fm")
    mk = _fake_save(tmp_path, "last save overwrite backup.fm")
    folders = [tmp_path / "saves"]
    assert find_save_by_name(folders, "last save overwrite backup") == mk
    assert find_save_by_name(folders, "Last Save Overwrite Backup.fm") == mk
    assert find_save_by_name(folders, "Ritwiz Aryan - Ajman.fm").name == "Ritwiz Aryan - Ajman.fm"
    assert find_save_by_name(folders, "nope.fm") is None


def test_wait_for_save_refuses_a_save_that_never_happened(tmp_path):
    from fm_mentor_opt.game_plan import wait_for_save

    save = _fake_save(tmp_path, age=600)  # last written 10 minutes ago
    now = [save.stat().st_mtime + 600]
    with pytest.raises(RuntimeError, match="hasn't written"):
        wait_for_save(
            save,
            saved_after=now[0] - 30,
            timeout=3,
            clock=lambda: now[0],
            sleep=lambda s: now.__setitem__(0, now[0] + s),
        )
    wait_for_save(save, saved_after=save.stat().st_mtime - 1)  # already written: returns


def test_write_is_atomic_and_readable(tmp_path, squad):
    path = write_game_plan(tmp_path / "app", build_game_plan(squad, build_report(squad), None))
    assert path.name == GAME_PLAN_NAME
    assert json.loads(path.read_text(encoding="utf-8"))["groups"]
    assert not list(path.parent.glob("*.tmp"))


def _fake_save(tmp_path, name="career.fm", age=60.0):
    import os
    import time

    path = tmp_path / "saves" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"fm")
    then = time.time() - age
    os.utime(path, (then, then))
    return path


def test_latest_save_skips_backups_and_looks_one_folder_down(tmp_path):
    old = _fake_save(tmp_path, "old.fm", age=500)
    new = _fake_save(tmp_path, "sub/new.fm", age=100)
    _fake_save(tmp_path, "career backup.fm", age=10)
    assert latest_save([tmp_path / "saves", tmp_path / "missing"]) == new
    assert latest_save([tmp_path / "missing"]) is None
    assert old.exists()


def test_wait_until_written_waits_for_fm_to_finish(tmp_path):
    save = _fake_save(tmp_path, age=0)
    now = [save.stat().st_mtime + 1]
    naps = []

    def sleep(s):
        naps.append(s)
        now[0] += s

    wait_until_written(save, stable=4, clock=lambda: now[0], sleep=sleep)
    assert sum(naps) >= 3

    now[0] = save.stat().st_mtime  # FM keeps writing: never stable within the timeout
    with pytest.raises(RuntimeError, match="still writing"):
        wait_until_written(save, stable=1000, timeout=2, clock=lambda: now[0], sleep=sleep)


def test_game_plan_command_prints_one_json_line(tmp_path, monkeypatch, capsys):
    import fm_mentor_opt.game_plan as gp

    save = _fake_save(tmp_path)
    monkeypatch.setattr(gp, "load_save", lambda path, club_uid=None: load_json(FIXTURE))
    assert main(["game-plan", "--save", str(save), "--out", str(tmp_path / "out")]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["ok"] and result["save"] == "career.fm" and result["groups"] > 0
    written = json.loads((tmp_path / "out" / GAME_PLAN_NAME).read_text(encoding="utf-8"))
    assert written["saved_at"] and written["groups"]


def test_game_plan_command_reports_errors_as_json(tmp_path, capsys):
    missing = tmp_path / "nope.fm"
    assert main(["game-plan", "--save", str(missing), "--out", str(tmp_path)]) == 1
    result = json.loads(capsys.readouterr().out)
    assert result["ok"] is False and result["error"]
