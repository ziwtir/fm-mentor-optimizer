"""The app's single page: checks a browser would only show by breaking.

The page is hand-written HTML and JavaScript with no build step, so nothing else catches a
script looking up an element that was renamed, a tab pointing at a missing panel, or a typo
that stops the whole script.
"""

import re
import shutil
import subprocess
from pathlib import Path

import pytest
from page_files import PAGE, SCRIPT, STATIC

IDS = set(re.findall(r'\bid="([^"]+)"', PAGE + SCRIPT))


def test_every_element_the_script_looks_up_exists():
    looked_up = set(re.findall(r'\$\("([^"]+)"\)', SCRIPT))
    assert looked_up, "the $() lookups weren't found"
    assert looked_up - IDS == set()


def test_every_view_has_a_tab_and_a_panel():
    views = re.search(r"const VIEWS = \[([^\]]+)\]", SCRIPT).group(1)
    names = re.findall(r'"([a-z]+)"', views)
    assert names[0] == "plan" and len(names) == 5
    for name in names:
        assert f"tab-{name}" in IDS and f"{name}-view" in IDS


def test_aria_references_point_at_real_elements():
    for attr in ("aria-controls", "aria-labelledby", "aria-describedby", "for"):
        for target in re.findall(rf'\b{attr}="([^"$]+)"', PAGE):
            assert target in IDS, f'{attr}="{target}"'


def test_ids_are_unique():
    found = re.findall(r'\bid="([^"$]+)"', PAGE)
    assert len(found) == len(set(found))


def test_the_page_never_loads_anything_from_the_internet():
    # The app works offline and nothing leaves the computer: no fonts, scripts or images
    # from elsewhere. Plain links in text are fine; src/href/url() to the web are not.
    assert not re.search(r'(?:src|href)="https?://', PAGE)
    assert not re.search(r"url\(\s*['\"]?https?://", PAGE)
    assert "@import" not in PAGE


def test_only_the_apps_own_api_is_called():
    calls = set(re.findall(r'(?:api|fetch)\("(/[^"]*)"', SCRIPT))
    calls |= set(re.findall(r'sendBeacon\("(/[^"]*)"', SCRIPT))
    assert calls <= {
        "/api/saves", "/api/folders", "/api/folders/remove", "/api/open", "/api/forget-club",
        "/api/clubs", "/api/upload", "/api/demo", "/api/analyze", "/api/extras", "/api/market",
        "/api/ping", "/api/bye", "/api/reload", "/api/save-status", "/api/theme",
    }  # fmt: skip
    assert {"/api/extras", "/api/open", "/api/analyze", "/api/market"} <= calls


def test_server_answers_every_route_the_page_uses():
    from fm_mentor_opt import web

    source = Path(web.__file__).read_text("utf-8")
    for route in re.findall(r'(?:api|fetch|sendBeacon)\("(/api/[^"]*)"', SCRIPT):
        assert f'"{route}"' in source, route


@pytest.mark.skipif(shutil.which("node") is None, reason="Node isn't installed")
def test_the_script_parses(tmp_path):
    script = tmp_path / "page.js"
    script.write_text(SCRIPT, encoding="utf-8")
    result = subprocess.run(["node", "--check", str(script)], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_the_page_shows_trait_warnings():
    assert "trait_warnings" in SCRIPT


def test_the_summary_explains_youngsters_kept_out_by_the_rule():
    assert "held_out" in SCRIPT


COLOUR = re.compile(r"#[0-9a-fA-F]{3}\b|#[0-9a-fA-F]{6}\b|rgba?\(")


def test_only_the_theme_file_has_colours():
    names = ["index.html", "css/base.css", *[f"js/{p.name}" for p in (STATIC / "js").glob("*.js")]]
    for name in names:
        text = (STATIC / name).read_text("utf-8")
        assert not COLOUR.findall(text), name


def test_the_page_links_its_styles():
    assert '<link rel="stylesheet" href="css/tokens.css">' in PAGE
    assert '<link rel="stylesheet" href="css/base.css">' in PAGE
    assert "<style>" not in PAGE


def test_every_linked_file_exists():
    linked = re.findall(r'(?:href|src)="((?:css|js)/[^"]+)"', PAGE)
    assert linked
    for name in linked:
        assert (STATIC / name).is_file(), name


def test_the_script_is_split_into_ordered_files():
    srcs = re.findall(r'<script src="js/([a-z]+)\.js" defer></script>', PAGE)
    assert srcs == ["core", "start", "plan", "map", "squad", "panel", "market", "progress", "app"]
    assert "<script>" not in PAGE


def test_the_footer_has_a_labelled_theme_picker():
    assert "theme" in IDS
    assert '<label for="theme">Theme</label>' in PAGE
    picker = PAGE[
        PAGE.index('<select id="theme">') : PAGE.index(
            "</select>", PAGE.index('<select id="theme">')
        )
    ]
    assert re.findall(r'<option value="([a-z]+)">', picker) == ["graphite", "kit", "pitch"]
