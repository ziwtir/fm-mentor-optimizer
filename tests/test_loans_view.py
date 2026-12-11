"""Loan watch: who's out on loan and how much they play at their loan club (board `Loans`)."""

import json

from page_node import needs_node, run_page

pytestmark = needs_node


def loan(
    uid, name, minutes, club="Bristol City", age=18, starts=0, subs=0, rating=None, potential=None
):
    return {"uid": uid, "name": name, "age": age, "club": club, "start": "2032-09-01",
            "end": "2033-06-30", "starts": starts, "sub_apps": subs, "minutes": minutes,
            "rating": rating, "potential": potential}  # fmt: skip


def body(report):
    return run_page(
        f"report = {json.dumps(report)}; renderLoans(report); return $('loans-body').innerHTML;"
    )


def test_loan_buckets():
    loans = [loan(1, "A", 448), loan(2, "B", 450), loan(3, "C", 1500), loan(4, "D", 1501)]
    assert run_page(f"return loanBuckets({json.dumps(loans)});") == {
        "total": 4, "barely": 1, "some": 2, "regular": 1,
    }  # fmt: skip


def test_loans_least_minutes_first():
    loans = [
        loan(1, "Zed", 900),
        loan(2, "Gilfedder", 39),
        loan(3, "Adams", 900),
        loan(4, "Segovia", 120),
    ]
    assert [x["uid"] for x in run_page(f"return loanRows({json.dumps(loans)});")] == [2, 4, 3, 1]


def test_loan_table_reads_like_the_board():
    html = body(
        {
            "extras_pending": False,
            "loans": [loan(1, "Segovia", 120, starts=1, rating=6.4, potential=185)],
        }
    )
    for part in ("Segovia", "Bristol City", "1 (0)", "120", "6.40", "185", "barely"):
        assert part in html, part
    assert "Minutes are this season" in html


def test_loans_empty_state():
    assert "Nobody is out on loan." in body({"extras_pending": False, "loans": []})


def test_loans_wait_for_the_extras():
    assert "Reading who’s out on loan…" in body({"extras_pending": True, "loans": []})


def test_loan_names_are_escaped():
    html = body({"extras_pending": False, "loans": [loan(1, "<b>Bad</b>", 10, club="<i>X</i>")]})
    assert "<b>Bad</b>" not in html and "&lt;b&gt;Bad&lt;/b&gt;" in html and "&lt;i&gt;X" in html


def test_long_lists_show_twelve_then_more():
    html = body(
        {"extras_pending": False, "loans": [loan(i, f"P{i:02d}", i * 100) for i in range(15)]}
    )
    assert html.count('<tr class="lrow') == 12 and "Show 3 more" in html
