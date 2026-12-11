"""The rail's save switcher, and short tab labels for narrow mode (IdeaNarrow board)."""

import json
import re

from page_files import PAGE
from page_node import needs_node, run_page

RAIL = PAGE[PAGE.index('<nav class="rail"') : PAGE.index("</nav>")]


def test_switcher_replaces_change_save():
    assert 'id="change"' not in PAGE
    assert 'id="switcher"' in RAIL and 'aria-controls="switcher-pop"' in RAIL


def test_tabs_have_short_labels():
    shorts = re.findall(r'<span class="short">([^<]+)</span>', RAIL)
    longs = re.findall(r'<span class="long">([^<]+)</span>', RAIL)
    assert shorts == ["Plan", "Map", "Progress", "Sign", "Squad"]
    assert longs == ["Mentoring plan", "Squad map", "Progress", "Sign a mentor", "Whole squad"]


def save(i):
    return {"name": f"Save {i}", "path": f"C:/saves/s{i}.fm", "game": "FM27", "size_mb": 300,
            "modified": "2026-12-11T18:45", "is_backup": False, "last": None}  # fmt: skip


@needs_node
def test_switcher_lists_recent_saves():
    saves = [save(i) for i in range(8)]
    out = run_page(f"return switcherItems({json.dumps(saves)}, 'C:/saves/s3.fm', true);")
    kinds = [x["kind"] for x in out]
    assert kinds == ["save"] * 5 + ["reload", "all"]
    assert out[0]["path"] == "C:/saves/s3.fm" and out[0]["current"] is True
    assert [x["current"] for x in out[1:5]] == [False] * 4
    assert out[-1]["label"] == "See all saves" and out[-2]["label"] == "Reload this save"
    demo = run_page(f"return switcherItems({json.dumps(saves[:2])}, null, false);")
    assert [x["kind"] for x in demo] == ["save", "save", "all"]
    assert not any(x["current"] for x in demo)
