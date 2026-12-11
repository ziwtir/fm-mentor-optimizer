"""The page as the app serves it: index.html and the scripts it loads, in order."""

import re
from importlib import resources
from pathlib import Path

STATIC = Path(str(resources.files("fm_mentor_opt").joinpath("static")))
PAGE = (STATIC / "index.html").read_text("utf-8")
SCRIPT_FILES = re.findall(r'<script src="js/([a-z]+)\.js" defer></script>', PAGE)
SCRIPT = "\n".join((STATIC / "js" / f"{name}.js").read_text("utf-8") for name in SCRIPT_FILES)
