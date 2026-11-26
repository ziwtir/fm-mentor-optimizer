"""Entry point for the packaged Windows app.

Double-clicking the .exe opens the app in its own window. The .exe has no console, so if
something goes wrong we show a message box and write the details to a log file.
"""

import os
import sys
import traceback
from pathlib import Path


def _report_crash() -> None:
    folder = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "FM-Mentor-Optimizer"
    folder.mkdir(parents=True, exist_ok=True)
    log = folder / "error.log"
    log.write_text(traceback.format_exc(), encoding="utf-8")
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.user32.MessageBoxW(
            None,
            f"FM Mentoring Optimizer couldn't start.\n\nDetails were saved to:\n{log}",
            "FM Mentoring Optimizer",
            0x10,
        )


if __name__ == "__main__":
    try:
        from fm_mentor_opt.cli import main

        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception:
        _report_crash()
        raise SystemExit(1) from None
