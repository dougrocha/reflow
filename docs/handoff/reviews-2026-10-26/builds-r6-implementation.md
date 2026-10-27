# Builds UI, round 6: the two backend findings of the r5 safety review

Branch `feat/builds-ui`, worktree `/home/doug/.t3/worktrees/reflow/t3-274a9db0`, on top of
`9628190` (the r5 review commit). The UI, the cache behaviour and the publication protocol are
unchanged. I ran no Next build or typegen, started no server on a port, ran no nested agents, and
made no merge, push or issue edit. All r5 review and evidence files are kept as they were.

## Finding 1 (P2): a dead job whose claim a finished takeover removed was never settled

**Cause.** `BuildStore.needsTransaction()` returned `false` early when no claim file and no
publication in progress existed. That relied on "every queued or running job holds its slug's
claim", which is false after a takeover: `enqueue()` replaces a dead holder's claim without
settling the old record, and the new job's end removes that claim. The old record stayed `queued` /
`running` with nothing pointing at it, and no pass took the lock again.

**Fix** (`web/src/lib/builds/store.ts`). I removed the early return and corrected the comment. The
job records are always listed. This costs only lock-free file reads, no helper process. An idle
server and a server whose slots are all held by live builds still take 0 transactions (the two
existing tests for that pass unchanged). With no job, claim or publication every loop is empty, so
the answer is still `false`.

I did not touch the r5 nit (a settled old job's `finishedAt` is later than a newer build's success,
so `statusView` can read "interrupted"). It is older than this change and does not block.

**Tests.**

- `races.test.ts`: "a dead job whose claim a finished takeover removed is still settled when a
  server starts". The setup is a dead CLI job, a takeover that finishes, an empty claims folder, and
  `runner.start()`. `needsTransaction` is `true`; the start pass takes 1 transaction and the old job
  becomes `interrupted`; afterwards the server is idle again (still 1 transaction after 200 ms,
  `needsTransaction` false).
- `process.integration.test.ts`: "a server that starts after a dead command-line build and a later
  successful one settles the dead one", with real processes. A real script's whole process group is
  SIGKILLed, a second real script run succeeds (exit 0, claims folder empty), the dead job is still
  listed as active, and `runner.start()` settles it in 1 transaction.

## Finding 2 (P3): a stop during startup crashed the script

**Cause.** Once `stopping` is set, `worker()` throws "The build is stopping.", and a worker the
stop killed makes `publicNames()` throw. Those rejections reached the top level, so Bun exited 1
with a stack trace and abandoned the signal handler in the middle of its run. The records stayed
`queued` with their claims.

**Fix** (`web/scripts/build-docs.ts`).

- The body of `if (jobs.length) { … }` became `async function convert()` (same indentation, so
  the diff is small), called as `try { if (jobs.length) await convert(); } catch (error) { if
  (stopping) await forever(); throw error; }`. While stopping, any rejection of a startup
  await waits for the handler, which finishes every record once through `finalize()` and exits 130
  or 143. When not stopping the error is rethrown exactly as before (exit 1).
- I inspected the other awaits in the flow:
  - `copyFile`: fs errors only, not caused by a stop.
  - `publicNames()` and the converter's `worker(...)`: now covered.
  - The audit-removal `published(...)` call: it was not in `publishing`, so the handler's
    `Promise.all(publishing)` did not wait for it. It is now added there like the audits are
    (`.catch(() => {})` copy, with the original awaited), and the loop refuses to start one once
    `stopping` is set, so no publication can begin after the handler counted them.
  - The reader loop, `proc.exited` and the audit loop already handled a stop.
  - `finalize()` at the end is shared with the handler, and a failure there is the handler's
    existing `exit(1)` path.
- `pdfsRoot` stayed a `let` that TypeScript no longer narrows inside the function, so the
  resolved path is now a `const pdfsDir`. No behaviour change.
- Not changed: awaits before the signal handlers are installed (the `mkdir`s and `enqueue`) keep
  the default signal behaviour. The handlers are installed in the same synchronous run as the
  last of them, so nothing between a record's creation and the handler can await.

**Tests** (`process.integration.test.ts`, the fixture venv python now supports `FIXTURE_PY_SLEEP`
and `FIXTURE_PY_PIDS`): "SIGINT / SIGTERM while PUBLIC_NAMES is read ends the records as stopped,
exits 130 / 143 and leaves nothing behind". A real script on fw9 and resnet in a session of its
own is stopped while the slow python runs (SIGINT to the whole group, like Ctrl-C; SIGTERM to the
script). Checked: the exit code; no "PUBLIC_NAMES" or "is stopping" on stderr; both records
`interrupted` with "Stopped by <signal>." and a null `childPid`; no active jobs; an empty claims
folder; the converter never started; the python and its `sleep` child are gone (no leak). The test
then runs the same command again (exit 0) and starts a runner: 0 transactions and nothing active.
That is the natural Ctrl-C-then-rerun path of probe A2, which with finding 1 left a job stuck.

## Old code fails, new code passes

With only `store.ts` and `build-docs.ts` reverted (tests kept): the 4 new tests failed and the
other 29 in `races.test.ts` and `process.integration.test.ts` passed. With the fixes, all pass.
The old repro scripts and their logs in `builds-r5-safety-evidence/` are the committed backend
evidence and were not changed.

## Checks run

| command (in `web/`) | result |
| --- | --- |
| `bun test src/lib/builds` | 124 pass, 0 fail (was 120) |
| `bun test src` | 383 pass, 0 fail |
| `bunx tsc --noEmit` | clean (existing `.next/types`; no `next typegen` run) |
| `bun run lint` | clean |

No Python was changed, so the Python suites and the page suite were not run (and no full pages
run on a branch). After the run no test process remained (`pgrep` for `sleep 29.x` and
`build-docs` found only the shell itself).

`docs/builds.md` now describes the always-read job records and the stop-during-startup
behaviour, and the guard-sensitivity table has two new rows (18 of 18).

## For the parent

- Review the two fixes independently as asked. The UI reviewer's approval is still needed before
  merge, and the instrumentation.ts add/add conflict on merge from r5 is unchanged.
