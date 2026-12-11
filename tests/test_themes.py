"""Every theme's colours are readable, and its font ships with the app and its licence.

The values live in static/css/tokens.css; these checks hold every theme to WCAG 2.1 AA:
4.5:1 for text, 3:1 for graphics such as dots, bars and input borders.
"""

import re
from importlib.resources import files

import pytest

THEMES = ("graphite", "kit", "pitch")
CSS = files("fm_mentor_opt").joinpath("static/css/tokens.css").read_text("utf-8")
TEXT_PAIRS = [
    ("rail-button-ink", "rail-button"),
    ("rail-button-ink", "rail-button-hover"),
    ("text", "bg"),
    ("text", "panel"),
    ("text", "raised"),
    ("soft", "panel"),
    ("muted", "panel"),
    ("muted", "bg"),
    ("muted", "raised"),
    ("accent-text", "panel"),
    ("accent-text", "bg"),
    ("accent-ink", "accent"),
    ("accent-ink", "accent-hover"),
    ("warn", "panel"),
    ("bad", "panel"),
    ("bad", "raised"),
    ("hi-fg", "hi-bg"),
    ("mid-fg", "mid-bg"),
    ("lo-fg", "lo-bg"),
    ("bad-fg", "bad-bg"),
    ("warn-fg", "warn-bg"),
    ("rail-text", "rail"),
    ("rail-muted", "rail"),
    ("rail-accent-ink", "rail-accent"),
    ("rail-text", "rail-line"),
    ("rail-muted", "rail-line"),
    ("warn", "warn-bg"),
    # a barely-playing row the user highlighted
    ("text", "warn-bg"),
    ("muted", "warn-bg"),
    ("accent-text", "warn-bg"),
]
GRAPHIC_PAIRS = [
    ("accent", "panel"),
    ("boost", "panel"),
    ("bad", "panel"),
    ("other-dot", "panel"),
    ("control-border", "panel"),
    ("control-border", "bg"),
    ("accent-text", "bg"),  # focus rings on the page
    ("accent-text", "panel"),
    ("rail-accent", "rail"),  # focus rings on the rail
]


def tokens(theme: str) -> dict[str, str]:
    """The variables a theme's own block sets."""
    block = re.search(r'\[data-theme="' + theme + r'"\][^{]*\{([^}]*)\}', CSS)
    assert block, f"no block for {theme}"
    return {k: v.strip() for k, v in re.findall(r"--([a-z0-9-]+)\s*:\s*([^;]+);", block.group(1))}


def luminance(hex_colour: str) -> float:
    h = hex_colour.lstrip("#")
    c = [int(h[i : i + 2], 16) / 255 for i in (0, 2, 4)]
    c = [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def contrast(a: str, b: str) -> float:
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


@pytest.mark.parametrize("theme", THEMES)
def test_text_is_readable_in_every_theme(theme):
    t = tokens(theme)
    for a, b in TEXT_PAIRS:
        assert contrast(t[a], t[b]) >= 4.5, (theme, a, b)
    assert contrast("#FFFFFF", t["bad-fill"]) >= 4.5


@pytest.mark.parametrize("theme", THEMES)
def test_graphics_stand_out_in_every_theme(theme):
    t = tokens(theme)
    for a, b in GRAPHIC_PAIRS:
        assert contrast(t[a], t[b]) >= 3, (theme, a, b)


def test_every_theme_defines_the_same_tokens():
    assert tokens("graphite").keys() == tokens("kit").keys() == tokens("pitch").keys()


def test_graphite_is_the_default():
    assert re.search(r':root,\s*\[data-theme="graphite"\]', CSS)


def test_fonts_ship_with_their_licence_and_fall_back_to_system_fonts():
    urls = re.findall(r'url\("\.\./fonts/([^"]+)"\)', CSS)
    assert len(urls) == 3
    static = files("fm_mentor_opt").joinpath("static/fonts")
    for url in urls:
        assert static.joinpath(*url.split("/")).is_file(), url
        assert static.joinpath(url.split("/")[0], "OFL.txt").is_file(), url
    for theme in THEMES:
        assert tokens(theme)["body"].endswith('"Segoe UI", sans-serif'), theme
        assert tokens(theme)["display"].endswith('"Segoe UI", sans-serif'), theme


def test_the_light_theme_has_the_gold_header_button():
    # .ux-profile.md: Pitch by day's header is green with white text and a gold button.
    t = tokens("pitch")
    assert (t["rail"], t["rail-text"], t.get("rail-button")) == ("#14432B", "#FFFFFF", "#F2D04B")
