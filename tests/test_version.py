"""One version number everywhere: the package, pyproject, uv.lock and the exe's file details."""

import re
import tomllib
from pathlib import Path

from fm_mentor_opt import __version__

ROOT = Path(__file__).resolve().parent.parent


def test_the_version_is_the_same_everywhere():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["project"]["version"]
    lock = tomllib.loads((ROOT / "uv.lock").read_text("utf-8"))
    locked = next(p["version"] for p in lock["package"] if p["name"] == "fm-mentor-opt")
    info = (ROOT / "scripts" / "version_info.txt").read_text("utf-8")
    numbers = tuple(int(n) for n in __version__.split("."))
    assert project == __version__ == locked
    for key in ("filevers", "prodvers"):
        found = re.search(rf"{key}=\((\d+), (\d+), (\d+), (\d+)\)", info).groups()
        assert tuple(int(n) for n in found) == (*numbers, 0), key
    for key in ("FileVersion", "ProductVersion"):
        assert re.search(rf"StringStruct\('{key}', '([^']+)'\)", info).group(1) == __version__, key
