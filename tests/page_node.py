"""Run the page's own scripts in Node, with a stand-in for the browser, and call their functions.

The page has no build step, so its display logic (filters, sorting, plan order, tick keys) is
plain top-level functions. These tests load every script in the order index.html lists them,
then run a snippet and read back what it returns as JSON. Elements are permissive stand-ins:
any property can be set and read back, any method can be called, and `$(id)` returns the same
element every time, so a test can render and then read `$("squad").innerHTML`.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import pytest
from page_files import SCRIPT

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="Node isn't installed")

PRELUDE = r"""
const __stub = () => {
  const store = {};
  const fn = function () { return __stub(); };
  return new Proxy(fn, {
    get(t, k) {
      if (k === Symbol.iterator) return function* () {};
      if (k === Symbol.toPrimitive) return () => "";
      if (k === "then") return undefined;
      if (k === "length") return 0;
      if (k in store) return store[k];
      return (store[k] = __stub());
    },
    set(t, k, v) { store[k] = v; return true; },
    has() { return true; },
    apply() { return __stub(); },
    construct() { return __stub(); },
  });
};
const __elements = new Map();
globalThis.window = globalThis;
globalThis.document = new Proxy({}, {
  get(t, k) {
    if (k === "getElementById") {
      return (id) => {
        if (!__elements.has(id)) {
          const el = __stub();
          el.id = id;
          el.hidden = false;
          el.innerHTML = "";
          el.textContent = "";
          el.value = "";
          __elements.set(id, el);
        }
        return __elements.get(id);
      };
    }
    if (k in t) return t[k];
    return (t[k] = __stub());
  },
  set(t, k, v) { t[k] = v; return true; },
});
globalThis.navigator = __stub();
globalThis.localStorage = __stub();
globalThis.addEventListener = () => {};
globalThis.removeEventListener = () => {};
globalThis.scrollTo = () => {};
globalThis.matchMedia = () => ({ matches: false, addEventListener() {} });
globalThis.requestAnimationFrame = (f) => setTimeout(f, 0);
globalThis.setInterval = () => 0;
globalThis.fetch = () => new Promise(() => {});
"""


def run_page(js: str, timeout: float = 20) -> Any:
    """Load the page's scripts, run `js` as the body of an async function, return its result."""
    program = (
        PRELUDE
        + "\n"
        + SCRIPT
        + "\n;(async () => {\n"
        + js
        + "\n})().then((v) => { console.log(JSON.stringify(v === undefined ? null : v)); "
        + "process.exit(0); }, (e) => { console.error(e && e.stack || e); process.exit(1); });\n"
    )
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "page.js"
        path.write_text(program, encoding="utf-8")
        # Node prints UTF-8; without saying so, Windows reads it as cp1252 ("whoâ€™s").
        result = subprocess.run(
            ["node", str(path)], capture_output=True, encoding="utf-8", timeout=timeout
        )
    assert result.returncode == 0, result.stderr[-3000:]
    lines = [line for line in result.stdout.splitlines() if line.strip()]
    return json.loads(lines[-1])
