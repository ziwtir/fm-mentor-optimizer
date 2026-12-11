"""One type scale (IdeaType board), three weights, and one icon set drawn from icons.js."""

import re

from page_files import PAGE, STATIC
from page_node import needs_node, run_page

CSS = (STATIC / "css" / "base.css").read_text("utf-8")
TOKENS = (STATIC / "css" / "tokens.css").read_text("utf-8")
JS = {p.name: p.read_text("utf-8") for p in (STATIC / "js").glob("*.js")}
SCALE = {
    "--fs-title": "2.875rem",  # 46px: page title
    "--fs-big": "2rem",  # 32px: big numbers
    "--fs-section": "1.375rem",  # 22px: section titles
    "--fs-card": "1.125rem",  # 18px: card titles
    "--fs-body": "0.9375rem",  # 15px: body and tables
    "--fs-note": "0.8125rem",  # 13px: labels and notes
}
ICON_NAMES = [
    "plan", "map", "progress", "sign", "squad", "close", "check", "chevron-left",
    "chevron-right", "chevron-down", "sliders", "copy", "search", "refresh", "lock", "alert",
    "logo",
]  # fmt: skip


def test_the_scale_matches_the_board():
    root = re.search(r":root\s*\{([^}]*)\}", TOKENS).group(1)
    found = dict(re.findall(r"(--fs-[a-z]+)\s*:\s*([^;]+);", root))
    assert found == SCALE
    assert not re.search(r"--s-?\d", TOKENS + CSS), "the old --s scale is gone"


def test_every_font_size_uses_the_scale():
    sizes = re.findall(r"font-size\s*:\s*([^;}]+)", CSS)
    assert sizes
    for value in sizes:
        assert re.fullmatch(r"var\(--fs-[a-z]+\)|inherit", value.strip()), value
    for shorthand in re.findall(r"\bfont\s*:\s*([^;}]+)", CSS):
        assert shorthand.strip() == "inherit" or "var(--fs-" in shorthand, shorthand
    for name, text in [("index.html", PAGE), *JS.items()]:
        assert "font-size" not in text, name


def test_only_three_weights():
    texts = [CSS, PAGE, *JS.values()]
    weights = set()
    for text in texts:
        weights |= set(re.findall(r"font-weight\s*[:=]\s*\"?(\d+)", text))
        weights |= set(re.findall(r"\bfont\s*:\s*(\d{3})\b", text))
    assert weights and weights <= {"400", "600", "700"}, weights


def test_svg_only_in_icons_and_the_map():
    for name, text in [("index.html", PAGE), *JS.items()]:
        if name in ("icons.js", "map.js"):
            continue
        for tag in ("<path", "<circle", "<svg", "<rect", "<line"):
            assert tag not in text, (name, tag)


@needs_node
def test_icon_has_the_house_style():
    out = run_page(
        """
        return {
          plain: icon("plan"),
          labelled: icon("close", "Close"),
          names: Object.keys(ICONS),
        };
        """
    )
    plain, labelled = out["plain"], out["labelled"]
    for part in ('viewBox="0 0 18 18"', 'stroke-width="1.6"', 'stroke="currentColor"'):
        assert part in plain and part in labelled
    assert 'aria-hidden="true"' in plain and "role=" not in plain
    assert 'role="img"' in labelled and 'aria-label="Close"' in labelled
    assert "aria-hidden" not in labelled
    assert set(ICON_NAMES) <= set(out["names"])


@needs_node
def test_an_icon_label_is_escaped():
    out = run_page('return icon("close", `Theo "Big" O\'Neil <3`);')
    assert 'aria-label="Theo &quot;Big&quot; O&#39;Neil &lt;3"' in out


@needs_node
def test_an_unknown_icon_draws_nothing():
    assert run_page('return icon("nope");') == ""


def test_personality_numbers_have_no_badges():
    # IdeaType: one row, fewer colours. A personality score is a number and a bar, not a badge.
    for name, text in [("base.css", CSS), *JS.items()]:
        for gone in ("q-hi", "q-mid", "q-lo", "q-bad", "qClass"):
            assert gone not in text, (name, gone)
    assert not re.search(r"\n\.q \{", CSS)


def test_colour_only_where_there_is_something_to_do():
    # Amber for barely playing, green for the effect, red for keep out. Attribute values and
    # morale words are plain text.
    js = "\n".join(JS.values())
    assert "attrClass" not in js
    assert "cls" not in js[js.index("function morale(") : js.index("const PLAYING")]
    assert not re.search(r"morale\([^)]*\)\.cls", js)


def test_small_text_controls_are_44px_to_the_touch():
    # Player names, the squad table's column headers and a folder's "Remove" are text-sized.
    # Padding (with a matching negative margin where it would move things) makes each one 44px
    # tall to click or tap, while it looks the same (.ux-profile.md: 44px targets).
    for selector, text_height in (
        (".pl", 23),
        (".folders .linkbtn", 20),
        (".sheet thead th button", 20),
    ):
        rule = re.search(r"\n" + re.escape(selector) + r" \{([^}]*)\}", CSS)
        assert rule, selector
        pad = re.search(r"padding: ([\d.]+)px 0", rule.group(1))
        assert pad and text_height + 2 * float(pad.group(1)) > 44, selector
        # A <button> lays out as inline-block even when told to be inline, so its padding
        # would make the line taller: a matching negative margin keeps rows the same height.
        assert f"margin: -{pad.group(1)}px 0" in rule.group(1), selector
        assert "display: inline-block" in rule.group(1), selector
