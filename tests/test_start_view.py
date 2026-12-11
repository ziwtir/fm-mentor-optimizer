"""The start screen's save rows (IdeaStart board)."""

import json

from page_node import needs_node, run_page

pytestmark = needs_node


def test_last_line_wording():
    out = run_page(
        """
        return [
          lastLine(null),
          lastLine({ groups: 5, done: 5 }),
          lastLine({ groups: 5, done: 3 }),
          lastLine({ groups: 1, done: 1 }),
          lastLine({ groups: 0, done: 0 }),
        ];
        """
    )
    assert out == [
        {"text": "Not opened here yet", "done": False},
        {"text": "Last time: 5 groups, all set up in FM", "done": True},
        {"text": "Last time: 5 groups, 3 set up in FM", "done": False},
        {"text": "Last time: 1 group, set up in FM", "done": True},
        {"text": "Last time: no groups to set up", "done": False},
    ]


def test_save_rows():
    saves = [
        {"name": "MK Dons rebuild", "path": "a.fm", "game": "FM27", "size_mb": 338.2,
         "modified": "2026-12-11T18:45", "is_backup": False,
         "last": {"club": "Milton Keynes Dons", "game_date": "2033-02-17", "groups": 5, "done": 5}},
        {"name": "Online save", "path": "b.fm", "game": "FM27", "size_mb": 402,
         "modified": "2026-12-10T17:55", "is_backup": False, "last": None},
    ]  # fmt: skip
    html = run_page(
        f"renderSaves({{ saves: {json.dumps(saves)}, folders: [], version: 'x' }});"
        " return $('saves').innerHTML;"
    )
    assert html.count('class="btn go"') == 1 and html.index('class="btn go"') < html.index("Online")
    assert 'aria-label="Analyse MK Dons rebuild"' in html
    # the date is in the user's own format ("17 Feb 2033" or "Feb 17, 2033")
    assert "Milton Keynes Dons, " in html and "2033</span>" in html
    assert "Last time: 5 groups, all set up in FM" in html and "Not opened here yet" in html
    assert "FM27, 338 MB" in html
