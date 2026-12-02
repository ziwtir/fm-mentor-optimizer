# Synthetic saves for the real-reader tests

`synthetic-*.fmtest` are tiny made-up career saves (fictional clubs and players), not
anyone's real game. They were written by the fixture builder in the
[fmsave](https://github.com/rhiever/fmsave) test suite (`tests/fixtures/career.py`,
`career_fragment()`), MIT licence, Copyright (c) 2026 Randal S. Olson.

- `synthetic-career.fmtest`: one human manager at Northbridge FC, with players, season
  statistics, finances and two mentoring groups (one with an unreadable member).
- `synthetic-between-jobs.fmtest`: the same career with the manager between jobs.

They use their own extension so that `.gitignore` can keep refusing every real `*.fm` save.
`tests/test_real_reader.py` copies them to a temporary `.fm` file and reads them with the
installed fmsave, so CI catches it when a save reader update changes something the app uses.
