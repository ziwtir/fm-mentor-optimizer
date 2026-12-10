# fmsave 0.18.1, patched for FM27 27.2

This folder is a copy of [fmsave](https://github.com/rhiever/fmsave) 0.18.1 by Randal S. Olson,
MIT licensed (see `LICENSE`), with one small patch. The app uses it instead of the PyPI release
until fmsave supports FM27 27.2 itself. When it does, delete this folder, remove the
`[tool.uv.sources]` entry for fmsave in the app's `pyproject.toml`, and depend on that release.

## What the patch changes

FM27 27.2.0+2531741 changed the save's training section, so fmsave 0.18.1 couldn't read a
27.2 save's mentoring groups (`mentoring()` and `training()` raised `ReaderCheckError`: "a
weekly record starts with 0x0c rather than 0x0b"). Comparing one career saved just before the
update (27.1.1, 17 Feb) and after it (27.2.0, 19 Feb and later) showed exactly two changes:

- each weekly training record leads with 0x0c instead of 0x0b and has one more byte after its
  schedule name (81 fixed bytes rather than 80);
- each team block's tail is 33 bytes rather than 32 (its first byte 0x0a rather than 0x09).

Mentoring groups after that read byte for byte as before: the 19 Feb save holds the same five
groups with the same members as the 17 Feb one.

The patch (`PATCH.diff`) adds `src/fmsave/_layouts/fm27_27_2_0.py` with a training layout for
build 27.2.0+2531741, registers it, and lets any other 27.2 build try that layout rather than
the 27.0.0 one. Nothing else changes: 27.2 isn't marked as a known build, so the rest of a 27.2
save is read exactly as fmsave 0.18.1 reads it, and the reader's own checks still stop a save
whose calendar moves again. With the patch, fmsave's test suite gives the same result as without it plus 11 new tests that
pass: 4,101 passed on a checkout of 0.18.1 (the 8 test files needing hypothesis or the full zstd
package, and the 4 tests needing polars, couldn't run where this was checked). `PATCH.diff`
also holds those 11 tests (`tests/test_fm27_2_training.py`); they need fmsave's test fixtures,
so they run in a checkout of fmsave rather than in this app.
