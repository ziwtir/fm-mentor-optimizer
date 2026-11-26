"""The windowless engine bundled with the in-game mod.

The mod runs it when you click "Work out groups" in FM: it reads your most recent save,
works out the groups and prints one line of JSON saying where the plan is.
"""

import sys

from fm_mentor_opt.cli import main

if __name__ == "__main__":
    raise SystemExit(main(["game-plan", *sys.argv[1:]]))
