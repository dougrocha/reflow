# Handoff: resume work

reflow converts PDFs into accessible HTML. The Python CLI is in `src/reflow`, and the Next.js
app that shows the converted documents is in `web/`. [SPEC.md](../../SPEC.md) is the product
spec, and its §3 describes the passes a conversion runs. [README.md](../../README.md) lists the
commands and options. This file is for the next person working on the code: where things
stand, how to run the checks, and where things live. The daily notes are in
`checkpoint-YYYY-MM-DD.md` beside this file.

## Current status

Start with [checkpoint-2026-10-26.md](checkpoint-2026-10-26.md). The checkout is now `/home/doug/dev/reflow`. Viewer, scan follow-ups, Ollama, and azblue are approved and merged locally. Builds backend recovery is approved at `5c2505b`; its later UI/cache fixes were interrupted by a Claude rate limit and include uncommitted changes. Resume from [the r8 interruption record](recovery-2026-10-26/builds-r8-interrupted.md). It is the only unmerged branch. Combined main checks and the final push are pending; the owner's dev server stays stopped.

Issues #79 and #72 remain open. #47 and #76 are closed. Older checkpoints describe their stated commits and paths. Temporary reports from before the move are gone; [the recovery record](recovery-2026-10-26/README.md) records what survived.

## Rules for working here

[AGENTS.md](../../AGENTS.md) is the full list. The ones that bite:

- Commit with conventional commit messages, with no co-author line.
- In a worktree, use the main checkout's venv: `/home/doug/dev/reflow/.venv/bin/python`.
- Several agents run tests on this machine at once. Stop only the PIDs you started, never a
  pattern (`pkill -f pytest`).
- Port 3000 is the owner's reflow dev server. It is currently stopped. Start it only when requested.
- The product never calls `claude -p` or Claude Code. The assist runs on Ollama, or on the
  Anthropic API with the user's own key.

## Run the checks

In a worktree, run these from the worktree with the main checkout's venv (`.venv/bin/python`
below means that path).

| Check | Command | Time |
| --- | --- | --- |
| Fast suite | `.venv/bin/python -m pytest -o pythonpath=src -q` | about 45 s |
| Page checks, quick | `.venv/bin/python -m pytest -o pythonpath=src -q -m pages --quick` (add `-k <doc>`) | about 40 s warm |
| Page checks, full | `.venv/bin/python -m pytest -o pythonpath=src -q -m pages` | about 10 min |
| Page-check table | `PYTHONPATH=src .venv/bin/python tests/pages/report.py [-v] [doc]` | seconds when cached |
| Scorecard | `PYTHONPATH=src .venv/bin/python tests/pages/report.py --write` | seconds when cached |
| Parallel output | `mise run verify-parallel` | about 30 s |
| Web | `cd web && bun run typecheck && bun run lint` | |
| Web a11y | `cd web && bun run a11y --base http://localhost:<port> resnet fw9` (the default base is port 3000) | |

Run the full page checks once on main after a merge, not on a branch, unless you are asked
to. Quick mode converts only the tested pages of a long document, so a whole-document
heuristic (running headers, the title, chunking) sees an excerpt. `tests/pages/README.md`
explains quick mode, the specs in `tests/pages/specs/`, the xfails, and how to add a page.

`mise run verify-parallel` runs `.claude/skills/verify-parallel-conversion/run.sh`: a TLA+
model of how `convert` orders the pool, the prefetch threads, and the staging folder, and
Hypothesis checks that `--jobs N` publishes what `--jobs 1` publishes. Run it before merging a
change to any file in the coverage list of that skill's `SKILL.md` (`convert.py`, `run.py`,
`output.py`, `analyze/engine.py`, `analyze/layout.py`, `analyze/pageplan.py`,
`analyze/prefetch.py`, `extract/parallel.py`, `extract/pagecontent.py`, `extract/tags.py`,
`extract/links.py`, `render/pages.py`). It needs mise for Java, and it downloads
`tla2tools.jar` to `~/.cache/reflow/tla/` the first time.

The `verify-reflow-web` skill in `.claude/skills/` drives the web app in headless Chromium for
screenshots and DOM proof of a viewer change.

## The caches

The page-check harness keeps three caches in the main checkout's `.pytest_cache/`, shared by
every worktree. Don't delete them.

- `reflow-page-checks/<doc>/<key>/`: whole conversions, keyed by a hash of `src/reflow`, the
  PDF, and OCR availability. Each keeps `page-checks-timing.json`, which the scorecard reads.
  The last 8 per document are kept, across branches.
- `reflow-page-checks-quick/`: the quick-mode conversions of excerpts.
- `reflow-page-checks-stages/`: the stage cache (`reflow.stagecache`). It holds ingest, OCR,
  extraction, and the pdfplumber page parses, each keyed by the PDF and a hash of only the
  modules that stage imports. Editing analysis or render code then reruns only analysis and
  render. Only the harness turns it on (`Options.stage_cache`). The CLI never does.

`REFLOW_PAGE_CHECKS_CACHE` moves all three. `--reconvert` on `report.py` converts the selected
documents again.

## Where things live

| Path | What it holds |
| --- | --- |
| `src/reflow/convert.py` | The order of the passes, `Summary`, and `convert_many` |
| `src/reflow/run.py` | `Options` (validated once), `Workers` (the pool and the pdfium lock), `Run` |
| `src/reflow/ingest/` | The source pass: original, working copy, page info, OCR |
| `src/reflow/extract/` | Text, drawings, tables, form fields, tags, links, the pool's page chunks |
| `src/reflow/analyze/` | The engines, the layout stages, evidence, structure, assist, figures, review |
| `src/reflow/output.py` | Output names, the staging folder, and `publish` |
| `src/reflow/render/` | HTML chunks, page images, language, sidecars |
| `src/reflow/checks/` | `reflow audit` (SRC-* checks) and `reflow doctor` |
| `tests/` | Unit tests. `tests/pages/` holds the page checks, `report.py`, and the specs |
| `web/` | The Next.js app. `web/scripts/` holds `build-docs.ts` and `a11y-check.ts` |
| `scripts/` | Benchmarks and evaluations: conversion speed, tag reads, the assist evaluations |
| `samples/` | The sample PDFs, described in `samples/README.md` |
| `docs/assist.md` | The opt-in AI assist and what it sends |
| `docs/perf/` | Performance measurements (#47) |
| `docs/handoff/design/` | The phase-next design (`next/design.md`) and plan (`next/units.md`) |
| `docs/handoff/tools/` | `conserve.py` (letters and digits per page, source against output) and `compare.py` (diff two outputs) |
| `.claude/skills/` | `verify-parallel-conversion` and `verify-reflow-web` |

`samples/docaccess` and `samples/azblue/site` are gitignored. A fresh worktree reads them,
and the conversion caches, from the main checkout, so there is nothing to copy.

To rebuild the documents the web app shows, run `cd web && bun run docs:build`. It converts
every sample with one `reflow convert-many` process into `web/.reflow/`, and copies the public
files to `web/public/docs/`. Never edit `web/public/docs` by hand.
