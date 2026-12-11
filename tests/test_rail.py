"""The rail's save switcher, and short tab labels for narrow mode (IdeaNarrow board)."""

import json
import re

from page_files import PAGE
from page_node import needs_node, run_page

RAIL = PAGE[PAGE.index('<nav class="rail"') : PAGE.index("</nav>")]


def test_switcher_replaces_change_save():
    assert 'id="change"' not in PAGE
    assert 'id="switcher"' in RAIL and 'aria-controls="switcher-pop"' in RAIL


def test_rail_has_the_new_screens():
    shorts = re.findall(r'<span class="short">([^<]+)</span>', RAIL)
    longs = re.findall(r'<span class="long">([^<]+)</span>', RAIL)
    assert shorts == ["Home", "Plan", "Map", "Progress", "Loans", "Promises", "Sign", "Squad"]
    assert longs == ["Home", "Mentoring plan", "Squad map", "Progress", "Loan watch", "Promises",
                     "Sign a mentor", "Whole squad"]  # fmt: skip
    for view in ("home", "loans", "promises"):
        assert f'id="{view}-view" role="tabpanel" aria-labelledby="tab-{view}"' in PAGE


def test_tab_bar_scrolls_inside_itself():
    # Eight screens don't fit side by side at 375px: the bar scrolls, never the page.
    from page_files import STATIC

    css = (STATIC / "css" / "base.css").read_text("utf-8")
    narrow = css[css.index("@media (max-width: 900px)", css.index(".app.with-rail")) :]
    rule = re.search(r"\n  \.tablist \{([^}]*)\}", narrow)
    assert rule and "overflow-x: auto" in rule.group(1)
    assert "flex-direction: row" in rule.group(1)  # the wide rail stacks its tabs; this bar doesn't


def test_opening_a_save_lands_on_home():
    from page_files import SCRIPT

    done = SCRIPT[
        SCRIPT.index("report = r;") : SCRIPT.index('show("results")', SCRIPT.index("report = r;"))
    ]
    assert 'setView("home")' in done and 'setView("plan")' not in done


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


@needs_node
def test_switcher_entries_keep_their_key_through_a_redraw():
    # The list redraws when the fresh save list arrives. Each entry needs a key that doesn't
    # change, so the focused entry can be focused again (otherwise focus drops to the page and
    # Escape stops closing the switcher).
    saves = [save(i) for i in range(3)]
    html = run_page(
        f"shownSaves = {json.dumps(saves)};"
        " report = { path: 'C:/saves/s0.fm', reloadable: true };"
        " renderSwitcher(); return $('switcher-list').innerHTML;"
    )
    keys = re.findall(r'data-key="([^"]+)"', html)
    assert keys == ["save:C:/saves/s1.fm", "save:C:/saves/s2.fm", "reload", "all"]


def test_the_progress_tabs_date_stays_on_one_line():
    # "since Aug 12" broke after "Aug" in the wider Home kit and Pitch by day fonts.
    from page_files import STATIC

    css = (STATIC / "css" / "base.css").read_text("utf-8")
    rule = re.search(r"\n\.tab small \{([^}]*)\}", css)
    assert rule and "white-space: nowrap" in rule.group(1)


@needs_node
def test_reloading_shows_on_the_switcher():
    # In narrow mode (beside FM) the rail's Reload button is hidden: the switcher says it.
    out = run_page(
        "report = { club: 'MK Dons', game_date: '2033-03-05', reloadable: true };"
        " api = () => new Promise(() => {}); reloadSave(false);"
        " return [$('sw-date').textContent, $('switcher').ariaBusy];"
    )
    assert out == ["Reading save…", "true"]


def test_popovers_close_when_focus_leaves():
    from page_files import SCRIPT

    helper = SCRIPT[SCRIPT.index("function popover(") : SCRIPT.index("return { open, close };")]
    assert '"focusout"' in helper and "relatedTarget" in helper
