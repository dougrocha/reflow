# Evidence for builds-r7-safety-review.md

These probes ran against exports of `5c2505b` (head), and of disposable copies of it (the mutants).
To rerun them:

```sh
mkdir -p /tmp/r7-safety/head
git archive 5c2505b | tar -x -C /tmp/r7-safety/head
ln -s /home/doug/dev/reflow/web/node_modules /tmp/r7-safety/head/web/node_modules
mkdir -p /tmp/r7-safety/probes
cp ../builds-r5-safety-evidence/probes/* /tmp/r7-safety/probes/   # fixture.ts and the r5 probes A, A2, B
cp probes/* /tmp/r7-safety/probes/
cd /tmp/r7-safety/head/web
```

`R5_HEAD=<export>` points every probe at an export. A mutant is a copy of the head export
with one diff from `mutants/` applied. `old` is head with `web/src/lib/builds/store.ts` and
`web/scripts/build-docs.ts` taken from `9628190`, and the tests left at head.

| probe | what it checks | logs |
| --- | --- | --- |
| r5 `a-stale-hidden.ts`, `a2-ctrlc-then-rerun.ts` | r5 finding 1, rerun | `logs/probes/a-*.{head,old}.json` |
| r5 `b-stop-before-converter.ts` | r5 finding 2, rerun | `logs/probes/b-*.{head,old}.json` |
| `r7-preload.ts` | `bun --preload` instrumentation of the real script: every `finish()`, `process.exit()`, `Bun.spawn` and publication mark/bump, with an optional slow write. It adds no signal listener. | (used by G and H) |
| `g-stop-fuzz.ts <from> <to> <step> [term,int]` | a stop at every offset across a whole two-document run, with invariants per run | `logs/probes/g-stop-fuzz.*` |
| `h-failures-and-stops.ts` | H: startup failures with no stop must exit 1. I: a TERM-resistant PUBLIC_NAMES worker, and double signals | `logs/probes/h-*.json` |
| `j-lock-helper-window.ts`, `k-lock-after-locked.ts` | how long a SIGINT can still kill `build-process.py lock` after its spawn, and what the helper does then | `logs/probes/j-*.json`, `k-*.json` |

The test logs are `logs/*-races-integration.txt` (the two changed test files on old and on each
mutant), `logs/head-bun-test-*.txt`, `logs/head-typecheck.txt`, `logs/head-lint.txt` and
`logs/fix-lock-detached-bun-test-builds.txt`. The logs hold the temporary paths of the original runs.
Every probe process carries an `R5_OWNER` tag, and cleanup signals only tagged PIDs.
