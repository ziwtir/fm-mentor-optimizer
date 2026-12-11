"""Sign a mentor (IdeaMarket board): sort the results, fee and wage against the budget."""

import json

from page_node import needs_node, run_page

pytestmark = needs_node


def s(name, gain, fee, wage, free=False, **kw):
    return {"name": name, "gain": gain, "fee": fee, "wage": wage, "free_agent": free, "age": 30,
            "unit": "MID", "club": "Elsewhere", "quality": 16.0, "mentees": [], "co_mentors": [],
            "squad_role": "regular", "best_value": False, "contract_end": None, **kw}  # fmt: skip


LIST = [
    s("Haan", 9.0, 9_500_000, 32_000),
    s("Colomer", 6.0, 1_200_000, 18_000),
    s("Linde", 5.0, 250_000, 7_000),
    s("Free", 2.0, 0, 9_000, free=True),
    s("Mensah", 1.0, 7_200_000, 28_000),
]


def order(how):
    js = f"sortSignings({json.dumps(LIST)}, {json.dumps(how)})"
    return run_page(f"return {js}.map((x) => x.name);")


def test_sorts():
    assert order("gain") == ["Haan", "Colomer", "Linde", "Free", "Mensah"]
    # most improvement per million of fee; a free agent costs nothing, so he leads
    assert order("value") == ["Free", "Linde", "Colomer", "Haan", "Mensah"]
    assert order("cheap") == ["Free", "Linde", "Colomer", "Mensah", "Haan"]


def test_no_bar_without_a_limit():
    out = run_page(
        "return [budgetShare(9_500_000, 12_000_000), budgetShare(5, null), budgetShare(null, 10),"
        " budgetShare(20, 10), budgetShare(0, 0), budgetShare(5, 0)];"
    )
    assert out[0] == 9_500_000 / 12_000_000
    assert out[1:] == [None, None, 1, 0, 1]


def test_mentoring_sentence():
    one = s("A", 1, 1, 1, mentees=[{"name": "Luca Penn", "lift": 6.2}], co_mentors=["Ivo Pelc"])
    kid = lambda name, lift: {"name": name, "lift": lift}  # noqa: E731
    two = s("B", 1, 1, 1, mentees=[kid("Noah Gray", 6), kid("Theo Marin", 5.5)])
    mixed = s("C", 1, 1, 1, mentees=[kid("Sami Toure", 4), kid("Jonas Feld", 2)])
    out = run_page(f"return {json.dumps([one, two, mixed])}.map(signingSentence);")
    assert out == [
        "Would mentor Luca Penn (big boost), alongside Ivo Pelc.",
        "Would mentor Noah Gray and Theo Marin, both a big boost.",
        "Would mentor Sami Toure (good boost) and Jonas Feld (small boost).",
    ]


def test_sort_buttons_are_toggle_buttons():
    m = {"signings": LIST, "base_score": 100, "searched": 9, "suitable": 5, "affordable": 5,
         "budget": {"transfer": 12_000_000, "wage": None}}  # fmt: skip
    out = run_page(
        f"marketSort = 'cheap'; renderMarket({json.dumps(m)});"
        "return { sort: $('mk-sort').innerHTML, list: $('signings').innerHTML };"
    )
    assert out["sort"].count('aria-pressed="true"') == 1
    assert 'data-sort="cheap" aria-pressed="true"' in out["sort"]
    assert out["list"].index("Free") < out["list"].index("Haan")
    assert "9.5m</b> of 12m" in out["list"]
    assert out["list"].count('class="bud-bar"') == 4  # fees only: there's no wage limit
    assert "+9%" in out["list"]
