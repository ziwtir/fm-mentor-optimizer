"""Things that only go wrong on Windows, checked on any OS.

Windows PCs read a program's output in their own code page (cp1252) unless told otherwise, and
refuse to replace a file ("Access is denied") while anything else has it open: another of the
app's threads reading it, a virus scanner, a backup tool. Both showed up on the user's PC.
"""

import importlib
import json
import locale
import os
import subprocess
from datetime import date, datetime

import pytest
from page_node import needs_node, run_page

from fm_mentor_opt.game_plan import write_game_plan
from fm_mentor_opt.plan_memory import PlanMemory, RememberedMember, RememberedPlan
from fm_mentor_opt.settings import Settings

# ---------------------------------------------------------------- reading the page's output


@needs_node
def test_page_output_is_read_as_utf8_whatever_the_pc_uses(monkeypatch):
    # subprocess decides here: the PC's code page, unless Python runs in UTF-8 mode
    monkeypatch.setattr(locale, "getencoding", lambda: "cp1252")
    monkeypatch.setattr(subprocess, "_text_encoding", lambda: "cp1252")
    text = "who’s out on loan… – Tomás “zzz”"
    assert run_page(f"return {json.dumps(text)};") == text


# ---------------------------------------------------------------- replacing a file


def files():
    return importlib.import_module("fm_mentor_opt.files")


@pytest.fixture
def locked_twice(monkeypatch):
    """os.replace fails twice with "Access is denied", then works, as a brief lock does."""
    real, calls = os.replace, []

    def flaky(src, dst):
        calls.append(dst)
        if len(calls) <= 2:
            raise PermissionError(13, "Access is denied", str(dst))
        return real(src, dst)

    monkeypatch.setattr(os, "replace", flaky)
    monkeypatch.setattr(files(), "REPLACE_PAUSE", 0)
    return calls


def plan():
    return RememberedPlan(
        source="Career.fm",
        game_date=date(2033, 3, 5),
        saved_at=datetime(2026, 12, 12, 13, 0),
        groups=[[RememberedMember(uid=1, name="P1", role="mentor")]],
        set_up=0,
        ticked=["g:1"],
    )


def test_settings_are_saved_through_a_brief_lock(tmp_path, locked_twice):
    path = tmp_path / "settings.json"
    Settings(path).set_theme("pitch")
    assert Settings(path).theme == "pitch" and len(locked_twice) == 3
    assert not list(tmp_path.glob(".settings-*"))  # no temp file left behind


def test_a_tick_is_saved_through_a_brief_lock(tmp_path, locked_twice):
    PlanMemory(tmp_path).save("X FC", plan())
    assert PlanMemory(tmp_path).load("X FC", "Career.fm").ticked == ["g:1"]


def test_the_mods_plan_is_written_through_a_brief_lock(tmp_path, locked_twice):
    path = write_game_plan(tmp_path, {"groups": []})
    assert json.loads(path.read_text(encoding="utf-8")) == {"groups": []}


def test_a_file_locked_for_good_still_fails(tmp_path, monkeypatch):
    def locked(src, dst):
        raise PermissionError(13, "Access is denied", str(dst))

    monkeypatch.setattr(os, "replace", locked)
    monkeypatch.setattr(files(), "REPLACE_PAUSE", 0)
    with pytest.raises(PermissionError):
        Settings(tmp_path / "settings.json").set_theme("kit")
    assert not list(tmp_path.glob(".settings-*"))


def test_other_errors_are_not_retried(tmp_path, monkeypatch):
    calls = []

    def gone(src, dst):
        calls.append(dst)
        raise FileNotFoundError(2, "No such file", str(src))

    monkeypatch.setattr(os, "replace", gone)
    with pytest.raises(FileNotFoundError):
        files().replace_file(tmp_path / "a", tmp_path / "b")
    assert len(calls) == 1
