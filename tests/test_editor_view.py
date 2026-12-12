"""The plan editor's moves and its Move menu: the keyboard way to do every drag (`GroupEditor`)."""

import json

from page_node import needs_node, run_page

pytestmark = needs_node


def move(groups, uid, target):
    return run_page(f"return movePlayer({json.dumps(groups)}, {uid}, {json.dumps(target)});")


def test_move_player_between_groups():
    assert move([[1, 2, 3], [4, 5]], 2, 1) == [[1, 3], [4, 5, 2]]


def test_swap_keeps_groups_at_three():
    assert move([[1, 2, 3], [4, 5, 6]], 2, {"swap": 5}) == [[1, 5, 3], [4, 2, 6]]


def test_new_group_and_no_empty_groups():
    assert move([[1], [2, 3, 4]], 1, "new") == [[2, 3, 4], [1]]
    assert move([[1, 2, 3]], 9, 5) == [[1, 2, 3]]  # from the pool to a group that isn't there


def test_move_menu_lists_every_group():
    groups = [[1, 2, 3], [4, 5], [6, 7, 8]]
    menu = run_page(f"return moveMenu({json.dumps(groups)}, 2, (u) => 'P' + u);")
    labels = [m["label"] for m in menu]
    assert labels == [
        "Move to the group with P4",
        "Swap with P6",
        "Swap with P7",
        "Swap with P8",
        "Start a new group",
        "Take out of the groups",
    ]
    assert (
        menu[0]["target"] == 1 and menu[1]["target"] == {"swap": 6} and menu[-2]["target"] == "new"
    )


def test_groups_fm_wont_take_dont_count():
    ok = {"members": [{"uid": 1}, {"uid": 2}, {"uid": 3}], "already": False, "problems": []}
    bad = {
        "members": [{"uid": 4}, {"uid": 5}],
        "already": False,
        "problems": ["FM needs exactly 3 players in a group."],
    }
    r = {"groups": [ok, bad], "current_groups": [], "flagged": [], "ticked": ["g:4,5"]}
    out = run_page(
        f"const s = planSteps({json.dumps(r)});"
        " return [doneCount(s), s.groups.map((g) => g.locked)];"
    )
    assert out == [{"done": 0, "total": 1}, [False, True]]


def test_dragging_a_player_doesnt_show_the_save_drop_overlay():
    # The start screen's "Drop to read this save" overlay covered the page on any drag, so a
    # player dropped onto a group landed on the overlay. Only a drag carrying a file shows it.
    from page_files import SCRIPT

    start = SCRIPT.index("const carriesFile")
    handlers = SCRIPT[start : SCRIPT.index("if (f) openFile(f);", start)]
    assert '"Files"' in handlers
    assert handlers.count("carriesFile(e)") >= 4  # dragenter, dragleave, dragover and drop
