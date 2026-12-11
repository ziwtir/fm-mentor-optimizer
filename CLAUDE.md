# FM Mentoring Optimizer

A Windows desktop app that reads a Football Manager save and plans mentoring groups. Python 3.13 with uv; the window is pywebview on a local server; the release exe is built by PyInstaller in GitHub Actions when a `v*` tag is pushed.

## Rules for this repo

- Never commit `.fm` save files or `debug.txt`. Tests use the sample squad or synthetic data, never a real save.
- The app only reads copies of saves. Never write to a save.
- Before committing: `uv sync`, `uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest`.

## UI/UX skills

Taste, a11y, bans, voice, and icon library for this project live in `.ux-profile.md`.
Run `setup-ui-ux-skills` again only to change those defaults.
Before UI or microcopy work, read `.ux-profile.md`, then the matching domain skill (page-patterns, viewports, forms, surfaces, loaders, empty-states, copy, motion).
Before creating a new page, read `page-patterns` and name the pattern. Do not write page markup until the pattern is named.
Layouts must pass `viewports` at 375px and 1280px.
Before finishing UI, run `ux-audit`.
