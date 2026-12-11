"""Loading in stages (IdeaLoading board): what each stage says, and Cancel."""

import json

from page_node import needs_node, run_page

pytestmark = needs_node


def view(p):
    return run_page(f"return loadingView({json.dumps(p)});")


def test_loading_view_steps():
    p = {"stage": "players", "size_mb": 338, "estimate": 30, "stage_elapsed": 10, "club": "MK"}
    out = view(p)
    assert [s["state"] for s in out["steps"]] == ["done", "done", "now", "todo"]
    assert out["steps"][0]["detail"] == "338 MB. Your save file is never changed."
    assert out["steps"][1]["detail"] == "MK"
    assert out["left"] == "About 20 seconds left"
    assert 30 <= out["fill"] <= 35
    late = view(p | {"stage_elapsed": 40})
    assert late["left"] == "Taking a little longer than usual" and late["fill"] == 95
    assert view(p | {"estimate": None})["left"] == ""
    assert view(p | {"stage_elapsed": 26})["left"] == "About 4 seconds left"


def test_waiting_for_the_last_save():
    out = view({"stage": "waiting", "size_mb": 10, "estimate": 5, "stage_elapsed": 1})
    assert out["steps"][0]["state"] == "now"
    assert "Waiting" in out["steps"][0]["title"]


def test_page_ignores_a_cancelled_load():
    out = run_page(
        """
        let release;
        const ok = (data) => ({ ok: true, json: async () => data });
        globalThis.fetch = (path) => path === "/api/open"
          ? new Promise((r) => { release = () => r(ok({ club: "A" })); })
          : Promise.resolve(ok({ saves: [], folders: [], version: "x" }));
        openSave({ name: "A", path: "a.fm" });
        await new Promise((r) => setTimeout(r, 5));
        cancelLoad();
        release();
        await new Promise((r) => setTimeout(r, 20));
        return { report, picker: $("picker").hidden, loading: $("loading").hidden };
        """
    )
    assert out == {"report": None, "picker": False, "loading": True}


def test_open_and_cancel_carry_the_same_load():
    out = run_page(
        """
        const sent = [];
        globalThis.fetch = (path, init) => {
          sent.push([path, init && init.body ? JSON.parse(init.body) : null]);
          return new Promise(() => {});
        };
        openSave({ name: "A", path: "a.fm" });
        await new Promise((r) => setTimeout(r, 5));
        cancelLoad();
        await new Promise((r) => setTimeout(r, 5));
        return sent.filter(([p]) => p === "/api/open" || p === "/api/cancel");
        """
    )
    (open_path, open_body), (cancel_path, cancel_body) = out
    assert open_path == "/api/open" and cancel_path == "/api/cancel"
    assert open_body["load"] and open_body["load"] == cancel_body["load"]
