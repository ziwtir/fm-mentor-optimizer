import json
import threading
import urllib.error
import urllib.request
from datetime import date

import pytest
from conftest import make_player

from fm_mentor_opt import web
from fm_mentor_opt.adapter import estimate_game_date
from fm_mentor_opt.history import History, earlier_than
from fm_mentor_opt.models import MentoringGroup, Squad
from fm_mentor_opt.progress import compare, verdict


def squad(on: date, kid_traits: int, other_kid: int, groups=True) -> Squad:
    players = [
        make_player(1, 30, 17, squad_status="key_player", reputation=9000),
        make_player(2, 17, kid_traits),  # mentored
        make_player(3, 18, other_kid),  # not mentored
    ]
    mg = [MentoringGroup(label="Group 1", member_uids=[1, 2])] if groups else []
    return Squad(club_name="Test FC", players=players, mentoring_groups=mg, game_date=on)


def test_compare_separates_mentored_from_the_rest():
    result = compare(squad(date(2027, 8, 1), 9, 10), squad(date(2028, 1, 1), 12, 10))
    assert result["days"] == 153
    assert result["mentored"]["count"] == 1 and result["mentored"]["average"] > 2
    assert result["others"]["count"] == 1 and result["others"]["average"] == 0
    assert "working" in result["verdict"]
    group = result["groups"][0]
    assert [s["uid"] for s in group["seniors"]] == [1]
    traits = {
        c["trait"]: (c["before"], c["after"], c["better"])
        for c in group["youngsters"][0]["changes"]
    }
    assert traits["Determination"] == (9, 12, True)


def test_lower_controversy_counts_as_better():
    before = squad(date(2027, 8, 1), 10, 10)
    after = squad(date(2028, 1, 1), 10, 10)
    kid = after.players[1]
    after.players[1] = kid.model_copy(
        update={"personality": kid.personality.model_copy(update={"controversy": 2})}
    )
    change = compare(before, after)["groups"][0]["youngsters"][0]["changes"]
    assert change == [{"trait": "Controversy", "before": 5, "after": 2, "better": True}]


def test_new_signings_are_counted_not_compared():
    after = squad(date(2028, 1, 1), 10, 10)
    after.players.append(make_player(9, 19, 12))
    assert compare(squad(date(2027, 8, 1), 10, 10), after)["new_players"] == 1


def test_verdicts():
    assert "only been 20 days" in verdict(2.0, 0.0, 20)
    assert "worse than the rest" in verdict(-1.0, 0.5, 150)
    assert "No clear difference" in verdict(0.3, 0.1, 150)
    assert "nothing to compare" in verdict(None, 0.2, 150)


def test_history_records_and_replaces_the_same_day(tmp_path):
    history = History(tmp_path)
    history.record(squad(date(2027, 8, 1), 9, 10), "a.fm")
    history.record(squad(date(2028, 1, 1), 12, 10), "a.fm")
    again = history.record(squad(date(2028, 1, 1), 13, 10), "a.fm")  # same in-game day
    checks = history.all("Test FC")
    assert [c.id for c in checks] == ["2027-08-01", "2028-01-01"]
    assert checks[-1].squad.players[1].determination == 13
    assert [c.id for c in earlier_than(checks, again)] == ["2027-08-01"]


def test_history_skips_damaged_files(tmp_path):
    history = History(tmp_path)
    history.record(squad(date(2027, 8, 1), 9, 10), "a.fm")
    (tmp_path / "test-fc" / "broken.json").write_text("{not json")
    assert len(history.all("Test FC")) == 1


def test_game_date_is_pinned_down_by_the_whole_squad():
    # Ages say the date is after 10 Mar 2028 (first player) and before 20 Mar 2028 (second).
    rows = [(date(2010, 3, 10), 18), (date(2001, 3, 20), 26), (date(1995, 1, 1), 33)]
    est = estimate_game_date(rows)
    assert date(2028, 3, 10) <= est < date(2028, 3, 20)


@pytest.fixture
def server(tmp_path, monkeypatch):
    saves = iter([squad(date(2027, 8, 1), 9, 10), squad(date(2028, 1, 1), 12, 10)])
    monkeypatch.setattr(web, "start_copy_load", lambda path, club_uid=None, stage=None: next(saves))
    srv, _ = web.create_server(0, history_dir=tmp_path / "history")
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}", tmp_path
    srv.shutdown()
    srv.server_close()


def open_save(url, path):
    req = urllib.request.Request(
        url + "/api/open",
        data=json.dumps({"path": str(path)}).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req) as res:
        return json.loads(res.read())


def test_opening_a_save_twice_shows_progress(server):
    url, tmp = server
    save = tmp / "career.fm"
    save.write_bytes(b"fake")
    first = open_save(url, save)
    assert first["progress"]["result"] is None  # first check-in
    second = open_save(url, save)
    result = second["progress"]["result"]
    assert result["from"] == "2027-08-01" and result["to"] == "2028-01-01"
    assert result["mentored"]["average"] > 0


def test_sample_squad_comes_with_a_progress_story(tmp_path):
    srv, _ = web.create_server(0, history_dir=tmp_path / "h")
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        req = urllib.request.Request(
            f"http://127.0.0.1:{srv.server_address[1]}/api/demo", data=b"{}", method="POST"
        )
        with urllib.request.urlopen(req) as res:
            report = json.loads(res.read())
        result = report["progress"]["result"]
        assert result["days"] > 100
        assert result["mentored"]["average"] < result["others"]["average"]
        assert not (tmp_path / "h").exists()  # the sample never writes check-ins
    finally:
        srv.shutdown()
        srv.server_close()


def get(url):
    with urllib.request.urlopen(url) as res:
        return json.loads(res.read())


def post(url, body):
    req = urllib.request.Request(
        url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(req) as res:
            return res.status, json.loads(res.read())
    except urllib.error.HTTPError as err:
        return err.code, json.loads(err.read())


def test_reload_reads_the_latest_save_and_fills_progress(server):
    import os
    import time

    url, tmp = server
    save = tmp / "career.fm"
    save.write_bytes(b"fake")
    os.utime(save, (time.time() - 60, time.time() - 60))  # saved a minute ago
    first = open_save(url, save)
    assert first["reloadable"] is True
    assert get(url + "/api/save-status") == {"reloadable": True, "changed": False}

    # FM saves the career again and finished writing 10 seconds ago
    os.utime(save, (time.time() - 10, time.time() - 10))
    assert get(url + "/api/save-status")["changed"] is True

    status, report = post(url + "/api/reload", {"max_mentee_age": 21})
    assert status == 200
    assert report["progress"]["result"]["from"] == "2027-08-01"
    assert get(url + "/api/save-status")["changed"] is False


def test_a_save_still_being_written_is_not_reloaded_yet(tmp_path):
    from fm_mentor_opt.web import AppState, save_status

    save = tmp_path / "career.fm"
    save.write_bytes(b"x")
    state = AppState(History(tmp_path / "h"))
    state.source_path, state.loaded_mtime = save, save.stat().st_mtime - 100
    mtime = save.stat().st_mtime
    assert save_status(state, now=mtime + 1)["changed"] is False  # FM may still be writing
    assert save_status(state, now=mtime + 10)["changed"] is True


def test_reload_needs_a_save_from_the_list(tmp_path):
    srv, _ = web.create_server(0, history_dir=tmp_path / "h")
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        status, body = post(base + "/api/reload", {})
        assert status == 400 and "list" in body["error"]
        _, demo = post(base + "/api/demo", {})
        assert demo["reloadable"] is False
    finally:
        srv.shutdown()
        srv.server_close()


def _at(on, groups, kid_det=10):
    players = [
        make_player(1, 30, 17, squad_status="key_player", reputation=9000),
        make_player(2, 31, 16, squad_status="key_player", reputation=8000),
        make_player(3, 17, kid_det),
        make_player(4, 18, 10),
    ]
    return Squad(
        club_name="Test FC",
        players=players,
        mentoring_groups=[
            MentoringGroup(label=f"Group {i + 1}", member_uids=g) for i, g in enumerate(groups)
        ],
        game_date=on,
    )


def test_youngster_moved_between_groups_is_credited_to_the_longest_mentor():
    # Aug: kid 3 with senior 1. Sep: moved to senior 2, and stays there until March.
    aug = _at(date(2032, 8, 15), [[1, 3, 4]])
    sep = _at(date(2032, 9, 15), [[2, 3, 4]])
    mar = _at(date(2033, 3, 26), [[2, 3, 4]], kid_det=13)
    result = compare(aug, mar, between=[sep])
    group = next(g for g in result["groups"] if any(y["uid"] == 3 for y in g["youngsters"]))
    assert [s["uid"] for s in group["seniors"]] == [2]
    kid = next(y for y in group["youngsters"] if y["uid"] == 3)
    assert kid["share"] > 0.9


def test_groups_set_up_after_the_first_check_in_count_for_the_whole_period():
    # The usual flow: open the app, set up the plan in FM, play on for months.
    aug = _at(date(2032, 8, 15), [])
    mar = _at(date(2033, 3, 26), [[1, 3, 4]], kid_det=13)
    result = compare(aug, mar)
    group = result["groups"][0]
    assert group["label"] == "Group 1" and group["current"] is True
    kid = next(y for y in group["youngsters"] if y["uid"] == 3)
    assert kid["share"] == 1.0 and "months" not in kid  # no "x of y months" note


def test_player_turning_22_keeps_one_role():
    # Player 4 is 21 at the start and 22 by the end: still a youngster, never a mentor.
    aug = _at(date(2032, 8, 15), [[1, 3, 4]])
    aug.players[3] = aug.players[3].model_copy(update={"age": 21})
    mar = _at(date(2033, 3, 26), [[1, 3, 4]])
    mar.players[3] = mar.players[3].model_copy(update={"age": 22})
    result = compare(aug, mar)
    group = result["groups"][0]
    assert [s["uid"] for s in group["seniors"]] == [1]
    assert {y["uid"] for y in group["youngsters"]} == {3, 4}


def test_earlier_groups_are_labelled_as_such_and_never_duplicate_names():
    aug = _at(date(2032, 8, 15), [[1, 3, 4]])
    sep = _at(date(2032, 9, 1), [[1, 3, 4]])
    mar = _at(date(2033, 3, 26), [[2, 3]])  # kid 4 now out of a group; kid 3 moved to senior 2
    result = compare(aug, mar, between=[sep])
    labels = [g["label"] for g in result["groups"]]
    assert len(labels) == len(set(labels) - {"Earlier group"}) + labels.count("Earlier group")
    assert result["groups"][0]["current"] is True


def test_out_of_a_group_most_of_the_time_counts_as_not_mentored():
    aug = _at(date(2032, 8, 15), [[1, 4]])
    jan = _at(date(2033, 1, 15), [[1, 4]])
    mar = _at(date(2033, 3, 26), [[1, 3, 4]])  # only joined a group for the last stretch
    result = compare(aug, mar, between=[jan])
    assert 3 in [r["uid"] for r in result["not_in_group"]]


def test_youngster_back_from_loan_is_never_listed_as_a_mentor():
    # Player 9 (19) was out on loan at the first check-in, then joined a group as a mentee.
    aug = _at(date(2032, 8, 15), [[1, 3, 4]])
    mar = _at(date(2033, 3, 26), [[1, 3, 9]])
    mar.players.append(make_player(9, 19, 11))
    result = compare(aug, mar)
    seniors = {s["uid"] for g in result["groups"] for s in g["seniors"]}
    assert 9 not in seniors
    assert result["new_players"] == 1
