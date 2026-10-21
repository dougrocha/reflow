# Checkpoint, 2026-10-19

Main (2225db6, pushed) passes the fast suite, `-m pages --quick`, and the full `-m pages`
run (584 passed, 47 xfailed, 0 failed). Every branch below is local only, in its own worktree
under `.claude/worktrees/`. A branch's last commit is `chore(wip): checkpoint …` when its
agent stopped mid-task: that work is unverified, so check it before merging.

Use quick mode while working (see AGENTS.md), and the full page checks run once on main after
merging.

## Ready to merge, after a check

- **#42 review queue** (`fix/issue-42-calibration`, already reviewed). It flags sentences cut
  off mid-block, and dropped `fi` ligatures measured from glyph widths. `checkpoint/main-with-42`
  is main with it merged; there the fast suite and quick page checks pass, but
  `test_calibration::test_xfail_pages_carry_review_items` fails at 77.3% (17 of 22 pages,
  floor 80%): #54 added new xfail pages.
  - Fix in progress on `fix/issue-42-new-pages` (WIP): one more detector. Candidates are a table
    header row that is all empty cells, literal `•` bullets that never became a list, and dot
    leaders inside a paragraph.
  - Don't lower `PAGE_FLOOR`. Merge both branches once calibration passes.
- **#74 first load** (`perf/issue-74-small-first-chunk`). Chunk 1 is small, `index.html` still
  inlines the first section, and the manifest has an `inlineChunks` field.
  - 17 of 19 documents are under 200 KB. maricopa-directory (203.7 KB) and budget-appendix
    (201.6 KB) are over because the manifest's per-page `text` size array is about 10 KB gzipped.
  - The WIP commit is the start of shrinking that array (quantize it, or move it to a lazily
    loaded sidecar). Measure with `bun run a11y -- --base http://localhost:3174`, never port 3000.
  - Needs a review before merging.
- **#23 NACA table** (`fix/issue-23-naca-table`, 27c2c9c). OCR lines now break where the text
  jumps back left or a run of underscores ends. The table is still not recovered; the xfail
  reason lists the four remaining blockers (table run boundaries, a split header, row skew, no
  vector rules).
  - Needs a review (it affects every OCR document) before merging.
  - Keep #23 open.

## In progress (WIP, unverified)

- **#43 structure evidence** (`feat/issue-43-structure-evidence`): `analyze/inline_links.py`,
  plus changes to `links.py`, `html.py` and `checks.py`.
- **#59 notes and links** (`feat/issue-59-notes-links`): `analyze/notes.py` (footnotes as NOTE
  and noteref), with inline link work in the same files.
- **Overlap:** #43 and #59 both started building inline link spans in the same files. Pick one
  owner for inline links (#59, unit U23) and drop the other's copy, before finishing either.
- **#58 reading order** (`feat/issue-58-reading-order`): no work saved yet. Restart it from the
  brief: compare the heuristic order with the tag-tree order per page, in a new module.
- **#75 rename to "page checks"** (`chore/issue-75-page-checks`): `scripts/rename-page checks-to-page-checks.sh`
  (dfd1669), with its result applied as WIP.
  - Rename: `tests/pages/` with specs in `tests/pages/specs/`, marker `-m pages`, env vars
    `REFLOW_PAGE_CHECKS_*` (the old names still work).
  - Don't merge this branch. Once the other branches have merged, run the script on main,
    verify it, and commit the result.

## Not started

- **#56** split `analyze/layout.py`: start once nothing else is editing layout.
- **#47** speed: re-measure on an idle machine (`read_tags(p17)` against 20 s, p17 extraction
  at `-j 1` against 15 s, the speed-up at `-j 8` against 4.8×).
- **#72** the tracking issue: its checklist was refreshed today.

## Decisions made today

- No GitHub CI: checks run locally.
- The frontend uses shadcn's `cn` package (`export { cn } from "cn"`); no tailwind-merge, no
  clsx and no hand-written merger.
- Page images are 800 and 1200 px, and documents over 300 pages get 800 px only.
- `--device auto` is the default, and an explicit `cuda` or `mps` that isn't available fails
  before any work.
- The first-load budget models gzip: it fails above 200 KB and warns above 180 KB.
- Model split: implementation on Claude Sonnet (Haiku for mechanical work), reviews on Codex
  Luna or Sol at low effort.
