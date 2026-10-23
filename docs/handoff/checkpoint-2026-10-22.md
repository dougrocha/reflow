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

## Paused mid-flight

### #47 extract speed

- Branch `perf/issue-47-extract` in worktree `.claude/worktrees/agent-a67104dc67640de71` (locked).
  It is not merged.
- Its own resume note is `docs/perf/issue-47/RESUME.md` on that branch: kept levers, numbers,
  what is verified, and next steps.
- Paused at 49eea0a, with a clean tree. One quiet comparison of main and 6d1bf93 on p17, 5
  alternating runs:
  - extract at -j 1: 18.52 s to 14.15 s, meeting the 15 s target at load about 1. It was 21.6 s
    at load 4 to 6.
  - -j 8: 15.48 s to 12.65 s.
  - Speed-up ratio: 4.02x to 4.58x, against the 4.8x target.
- Not run on the final tree yet:
  - `diff -rq` on the 12 documents;
  - the fast suite and `--quick`;
  - the final timings;
  - the README rewrite.
- verify-parallel passed on 6d1bf93.
- Use the `interim-*` files as the baseline; `baseline-*` was taken under heavy load.
- To resume:
  1. Read RESUME.md.
  2. Finish the measurement:
     - 5 alternating runs with `scripts/bench_conversion.py` and `scripts/bench_extract.py`;
     - record the load average.
  3. Check that the output is unchanged:
     - `diff -rq -x working.pdf` on the documents in `docs/perf/issue-47/README.md` "Output";
     - `mise run verify-parallel` and `mise run verify-parallel selftest`.
  4. Update README.md.
  5. Merge to main, run the full `-m pages`, push, and comment on #47.
- Open owner call (Fable's recommendation): restate the scaling target as an absolute -j 8 wall
  time, since cutting serial extract lowers the -j1/-j8 ratio. The issue's targets are unchanged
  for now.

### Ask this document (viewer question box)

- No code yet. The owner asked for `/pstack:swarm` to implement it after the current fixes.
- The build order is in the design README:
  1. A scaffold commit on a branch.
  2. Slices S1 to S5b in parallel, with disjoint files.
  3. S6 after they merge: fake Ollama, a browser end-to-end check, `ask-eval.ts`, and
     `docs/ask.md`.
- Owner decisions:
  - One server route.
  - The provider is server configuration only: Ollama by default, or an Anthropic key in the
    server environment.
  - Users never bring their own AI.
  - Never `claude -p`.
- Gates before shipping:
  - `ask-eval.ts --model` on `gemma4:e4b`, and switch the default if it does poorly;
  - measure the corpus on maricopa-directory.

## Gotchas

- `web/.reflow` is absent in the main checkout. Sidecar features return 404 until
  `bun run docs:build <slugs>` is run.
- Never port 3000.
- Start your own `ollama serve` on a free port and stop only its PID. Don't touch the systemd
  service.
- The scorecard file's speed columns were recorded under load and are left stale on purpose.
