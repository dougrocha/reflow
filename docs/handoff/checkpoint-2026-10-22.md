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

### Ask this document (viewer question box): in progress

- **Branch `feat/ask`**, in worktree `.claude/worktrees/agent-abc55c0bbdc531b6b`, at 12832fc.
  It has the scaffold (48858cc) and slices S1 to S5b merged.
- **Combined checks on `feat/ask`:**
  - `bun test src`: 204 tests pass.
  - typecheck passes, and lint is clean.
- **S6 is on `feat/ask-s6`**, in worktree `.claude/worktrees/agent-a15ffd584f4122483`. Five
  commits so far:
  - the prompt window now uses the corpus tokenizer;
  - `fake-ollama.ts` and `ask-e2e.ts` (the 10 browser scenarios);
  - a fix: the number guard allows numbers that appear in the question;
  - `ask-eval.ts`;
  - the README paragraph.
- **S6 still to do:**
  - `docs/ask.md`;
  - re-run the e2e check and the eval, and save their output in the repo;
  - the `gemma4:e4b` model gate;
  - the `loadCorpus` benchmark on maricopa-directory;
  - the final checks.
- **Then:**
  1. merge `feat/ask-s6` into `feat/ask`;
  2. merge `feat/ask` into `main`;
  3. run the full `-m pages`, then push.
- **Lesson:** the first S6 worker died when the Claude session ended, because Agent-tool workers
  run inside the session. Run long work as a T3 `delegate_task`, and have workers commit and save
  results to files as they go.
- **Notes from the slices:**
  - S4 sets `maxDuration` to 270 s and caps the queue wait at 130 s.
  - The Anthropic default is `claude-haiku-5-5`, over plain fetch.
  - maricopa-directory gives 61,626 passages, 10.9 MB.
  - A Next 16.4.0 security-upgrade notice appeared in the dev server's output. Not checked yet.

## Gotchas

- `web/.reflow` is absent in the main checkout. Sidecar features return 404 until
  `bun run docs:build <slugs>` is run.
- Never port 3000.
- Start your own `ollama serve` on a free port and stop only its PID. Don't touch the systemd
  service.
- The scorecard file's speed columns were recorded under load and are left stale on purpose.
