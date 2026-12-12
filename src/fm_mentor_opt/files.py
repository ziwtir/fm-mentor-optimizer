"""Putting a finished file in place, also on Windows."""

from __future__ import annotations

import os
import time

# On Windows, replacing a file fails with "Access is denied" while anything else has it open for
# a moment: another of the app's threads reading it, a virus scanner, a backup or sync tool.
# Many short tries beat a few long ones: each lands at a different moment of the other handle.
REPLACE_TRIES = 100
REPLACE_PAUSE = 0.01  # seconds between tries: about a second in all


def replace_file(src: str | os.PathLike[str], dst: str | os.PathLike[str]) -> None:
    """os.replace, tried again for a moment if Windows says the file is in use."""
    for attempt in range(REPLACE_TRIES):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == REPLACE_TRIES - 1:
                raise
            time.sleep(REPLACE_PAUSE)
