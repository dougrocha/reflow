# Checkpoint, 2026-10-22 (paused)

Main is at b04d74d, pushed. Full `-m pages` on it: 637 passed, 43 xfailed, 0 failed (8:34).
Fast suite: 1378 passed.

## Done today

- **#72 U42 docs** merged (1405d31). SPEC §3, README, HANDOFF and `docs/corpus-scorecard.md`
  match main. U42 is ticked on #72, so only U11 (#47) remains there.
- **#76** merged (b04d74d):
  - W-4 worksheet captions (`forms.py` `_left`, `_entry`). Rules only: 13/45 to 31/45 right.
  - Two real Census scans, hand-labelled.
  - `docs/assist.md` recommends `--scan-fields` alone. The issue comment lists the four
    detection gaps still open:
    - join dashed rules;
    - faint dotted lines;
    - checkbox text on the left past a leader;
    - circles.
- **Two help texts corrected:** the `--assist-structure` help and the `doctor` chromium line no
  longer say "remote model" or "PDF/UA export".
- **Ask-this-document design** committed (6008635): `docs/handoff/design/ask/README.md`. Read
  the README first. It names the base design, the grafts and the build order.

## Resumed 2026-10-23

### #47 extract speed: merged (c26a01c)

- Branch `perf/issue-47-extract` is merged. Its write-up is the "Round 2" section of
  `docs/perf/issue-47/README.md`.
- Final runs, 5 to 7 per side, against b3bd327:
  - extract at -j 1: 19.59 s to 14.95 s. That meets the 15 s target, narrowly.
  - -j 8: 16.74 s to 13.90 s.
  - Speed-up: 3.91x to 4.37x against the 4.8x target, so not met. It was 4.58x on an idle
    machine.
- Checks:
  - `diff -rq` on the 12 documents: all identical.
  - verify-parallel and its selftest: pass.
  - fast suite and `--quick`: pass.
- #47 stays open. The owner decides whether the scaling target becomes an absolute -j 8 wall time.
  The other way to reach 4.8x is to cut 0.5 s of the parent's serial work at -j 8.

## Still open

### Ask this document: merged (7d5989d)

- `feat/ask` is merged. That covers the scaffold, S1 to S6, `docs/ask.md`, and the run outputs in
  `docs/ask-runs/`.
- **E2e:** all 10 browser scenarios pass, plus a table passage. axe finds 0 violations.
  `/view/resnet` first load is +6.1 KB, which puts it 1.0 KB over the 200 KB soft target.
- **Retrieval:** BM25 b is now 0.3 (69b6ff9). Recall over 107 golden questions, in tune, hold, new
  and confirm sets: @1 61 to 68 and @8 94 to 102. `gemma4:e4b` right answers rose from 88 to 93,
  and mis-cited fell from 11 to 6.
- **Model gate:** `gemma4:e4b` validates 38/40, with 32 right and 6 mis-cited, and it refuses all
  5 unanswerable questions, at 0.8 s per question. It stays the default. `gemma4:12b` is 38/40
  with 34 right, at 1.5 s.
- **maricopa-directory:** 61,626 passages; the index builds in 0.3 s and a question takes 1 ms.
- **Open:**
  - 5 questions miss the top 8 because the question and the document use different words. That
    needs the embedding seam in `Corpus.retrieve`.
  - Real Windows High Contrast is unchecked.
  - The Anthropic provider has no eval run.
- **Lesson:** Agent-tool workers die with the Claude session. Run long work as a T3
  `delegate_task`, and have workers commit and save results to files as they go.

### Dependencies: updated (399c855)

- **Web:** Next 16.4.3, React 19.3.1, `@types/node` 24 and `cn` 0.5, plus minor updates.
- **Python:** docling 2.142, pikepdf 10.17, pillow 13 and transformers 5.20.
- **Held back:**
  - TypeScript 7, which breaks ESLint: eslint-config-next needs the TS JS API;
  - ESLint 10: the jsx-a11y, react and import plugins declare only up to ESLint 9.
- The page-check cache key now includes the conversion's package versions.

## Gotchas

- `web/.reflow` is absent in the main checkout. Sidecar features return 404 until
  `bun run docs:build <slugs>` is run.
- Never port 3000.
- Start your own `ollama serve` on a free port and stop only its PID. Don't touch the systemd
  service.
- The scorecard file's speed columns were recorded under load and are left stale on purpose.
