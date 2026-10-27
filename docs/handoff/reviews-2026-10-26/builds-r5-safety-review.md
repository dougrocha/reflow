# Builds UI, round 5: independent backend safety review

Review of `feat/builds-ui` at `2ccbda17fb9760500ff548c638407e52d7082116`, in the worktree
`/home/doug/.t3/worktrees/reflow/t3-274a9db0`, against main `2bdf7ddf33257284b15ab3bd20a87996003b4b51`.

**Domain:** the backend only. That covers processes, the queue, locking, recovery, and how atomic
the publication record is. The UI, the cache behaviour in the browser and the Next production
build belong to the other reviewer.

**Verdict for this domain: request changes.** I found one new P2, a regression in restart
recovery, and one P3. Everything else I attacked held up: exclusion, the global slot, claim
ownership, PID identity, the publication record, the stop helper and lock release. That includes
an OS-level chaos run, a kernel pid-namespace probe and real-process probes of the publication
window. Once finding 1 is fixed with a test, I would approve this domain. Finding 2 is small and
should go in the same patch.

I edited no code and made no commit, merge, push or issue edit. I ran no nested agents. I did not
switch branches, and I ran no Next build or typegen in the worktree. I used no ports and touched
no process I had not started. The only files I added are this report and
`builds-r5-safety-evidence/`, both uncommitted.

## Findings

### 1. P2: a newly started server never settles a dead job whose claim has gone

**What happens.** `BuildStore.needsTransaction()` returns early at `web/src/lib/builds/store.ts:98`:

```ts
if (claims.length === 0 && publishing.length === 0) return false;
```

Every runner pass goes through this hint (`runner.ts:84`), and so does the start pass
(`Runner.start()` calls `pump()`, `runner.ts:49`). The early return relies on the invariant in the
comment at `store.ts:91`: "Every queued or running job holds its slug's claim". That invariant is
false after a takeover:

- `enqueue()` replaces the claim of a holder that no longer holds (`store.ts:139-146`). It does
  not settle the old job.
- When the new job finishes, `change()` removes the claim (`store.ts:162`).
- The old record is still `queued` or `running`. It has no claim and nothing is publishing, so no
  pass ever takes the lock again, and `settle()` never ends it.

The previous commit `53766b6` ran `recover()` on every pump. This regression came in with the hint.

**Repro A** (`builds-r5-safety-evidence/probes/a-stale-hidden.ts`, log
`logs/a-stale-hidden.json`). The probe uses the real exported `build-docs.ts` with a fixture
converter, the real `BuildStore`, `Runner`, `/proc` checks and `statusView`.

1. Start CLI build A of fw9. Its converter hangs.
2. SIGKILL A's whole process group, as a tool timeout would.
3. While no server runs, CLI build B of fw9 succeeds with exit 0, and the claims folder is empty.
4. Start a server runner (`start()`, 200 ms timer, five pumps).

The runner took **0 transactions** in 3 s and `needsTransaction` stayed `false`. A is still
`running`, with stage "Starting" and dead PIDs, and `statusView(fw9)` says "Building: Starting".
The control is `store.recover()`, which the old runner ran on every pump: it ends A as `interrupted` at once.

**Repro A2, the natural path, with no SIGKILL** (`probes/a2-ctrlc-then-rerun.ts`,
`logs/a2-ctrlc-then-rerun.json`):

1. Ctrl-C (SIGINT to the group) while `build-docs.ts` is still starting up. Because of finding 2,
   the script exits 1 and leaves its job `queued` with its claim.
2. Rerun the same command. It exits 0.
3. Start a server.

The server took 0 transactions in 3 s, and the first job stays `fw9 queued` forever.

**Impact.** The document shows "Queued" or "Building…". Its Rebuild button is `aria-disabled`
(`rebuild-button.tsx:20-23`), and `/builds` lists a phantom active job. This contradicts
`docs/builds.md:117` ("a running job whose script and recorded worker are gone becomes
`interrupted`"). It clears when someone presses Cancel on that row, or when any claim or
publication exists while a server runs: the next pass then checks every active job. There is no
effect on exclusion or on which processes get signalled.

**Root cause, confirmed.** In a disposable copy I removed only line 98
(`mutants/variant-no-early-return.diff`). A2 then settles the job in **1 transaction**
(`logs/a2-on-variant-without-early-return.json`). All 120 committed builds tests still pass
(`logs/bun-test-builds-on-variant.txt`), including the idle tests that check no lock is taken. So
the suite does not cover this case, and the fix costs only file reads (`listJobs`), with no helper
process.

**Fix:** drop the early return. Or, at minimum, keep it only when the jobs folder holds no active
record. Then add a test: a dead CLI job, a takeover by another job that finishes, then
`runner.start()` ends the first job as interrupted.

**Related nit, older than this change.** When a stale job is settled, `finishedAt` is the settle
time, which is later than B's `built` time. So `statusView` shows "Build interrupted" even though a
later build succeeded (see the control in `logs/a-stale-hidden.json`). Consider this when fixing
the hint.

### 2. P3: a stop during startup crashes the script instead of finalizing

**What happens.** `build-docs.ts:234-235` says "once stopping only the handler exits the process"
and every record ends exactly once through `finalize()`, and the r4 report claims the same. The
startup awaits have no guard:

- `publicNames()` (`:273`) runs a worker. Once `stopping` is set, `worker()` throws "The build is
  stopping." (`:214`), or the killed worker exits non-zero and `:84` throws.
- `await worker(args, …)` for the converter (`:288`) also throws once `stopping` is set.

Either rejection reaches the top level, and Bun exits 1 at once. The handler is abandoned in the
middle of its run.

**Repro B** (`probes/b-stop-before-converter.ts`, `logs/b-stop-before-converter.json`). The probe
runs the real script on fw9 and resnet, with a fixture venv `python` that sleeps 3 s, and stops it
while PUBLIC_NAMES runs.

| stop | exit | time to exit | what the script left behind |
| --- | --- | --- | --- |
| SIGTERM to the script | 1 | 61 ms | stack trace "could not read PUBLIC_NAMES"; both records still `queued`, both claims held |
| SIGINT to the group (Ctrl-C) | 1 | 7 ms | the same |
| page Cancel (`store.cancel`) | 1 | 107 ms | both `cancelled`, claims free (`cancel()` runs recovery) |

Once a later pass settles the CLI cases, the records read "The build process ended before it
finished (the server restarted…)", not "Stopped by SIGTERM."

**Impact.** A CLI Ctrl-C early in a build reports a crash and leaves active records and claims
until a settle runs. Combined with finding 1, a rerun leaves them stuck (A2). Nothing leaks:
no converter has started yet, the stop helper runs in its own session and finishes, and
exclusion is kept.

**Fix:** while stopping, make any main-flow rejection wait for the handler. For example, wrap the
main flow and on rejection do `if (stopping) await forever()`. Then test a stop during
PUBLIC_NAMES: the exit should be 143 or 130, the records should read "Stopped by …", and the
claims folder should be empty.

## What held: the attacks and their results

### OS-level chaos: many writers, kills, cancels, orphans and a lock-free reader

Probe C: `probes/c-chaos.ts` with the helpers `chaos-server.ts`, `chaos-build-docs.ts` and
`chaos-reader.ts`. Logs: `logs/c-chaos-60s-c1.json`, `logs/c-chaos-40s-c2.json`, and the 15 s trial
`logs/c-chaos-trial.json`.

**Setup.**

- **Servers.** Two separate Bun "servers" run the branch's `Runner` with the real `nodeSpawnBuild`
  (`nice -n 19 bun scripts/build-docs.ts <slug>`) and a 100 ms timer, plus random pumps.
- **Build stand-in.** The script they spawn is a stand-in named `build-docs.ts`, so `holds()`
  recognises it by its argv and `REFLOW_BUILD_JOB`. It follows the real protocol: adopt the job;
  start its worker through the real `build-process.py worker` wrapper; save the worker's identity
  before the go byte; write progress; publish through `BuildStore.publish` with a write of
  0–60 ms; clear `childPid`; finish.
- **Workers.** 30% of workers ignore TERM, and every worker on the second server does.
- **Command-line writers.** Two loopers run the same stand-in in `cli` mode.
- **The probe itself.** It makes page enqueues and page cancels through the real stop helper. It
  also sends random SIGKILLs to servers, page scripts and workers, and random SIGKILL/SIGTERM to
  the CLI loopers.
- **Reader.** A lock-free reader loops over `publications.json`, every claim, and
  `needsTransaction`.
- **How exclusion is checked.** The processes doing the work check it, not the record. Every
  holder (script and worker) adds `markers/<slug>/<job>.<pid>-<start>` and reports any live marker
  of another job. Page jobs and their workers do the same in `markers/uislot`, with the
  concurrency as the limit. Before each signal, the probe checks the target carries its owner tag.

**Volume.** 60 s at concurrency 1 and 40 s at concurrency 2: 50 server kills, 42 page-script
kills, 40 worker kills (orphans and dead workers), 9 CLI kills or TERMs, 42 cancels and 115 page
jobs created.

**Results, both runs:**

- **0 violations**: per-document exclusion (including orphan workers after their script was
  killed) and the global page slot.
- **Lock-free reads:** 1,481,865, with no torn `publications.json` or claim, and no generation
  ever going down.
- **No lost publication updates.** The generations each publish returned were unique. Every final
  generation lies between the number of publishes that returned and the number called, for
  example fw9 10/8/9 and p17 9/6/9. The gaps are publishers killed mid-write, which recovery
  recorded.
- **After drain:** `publishing` is null everywhere, there are 0 active jobs and 0 claims, and a
  transaction took 63 ms and 56 ms.
- **Processes:** none was ever sampled stopped (`T`), and no owned process was left over.
- **History** stayed bounded: 52 job files, that is 50 kept plus 2 that were active at the last
  enqueue. There is one `publications.json` entry per document.

**Limits of this run.**

- It uses the stand-in, not the real script. The real script's stop paths are covered by the
  committed integration tests and probes B and E.
- Workers sleep at most 0.8 s, so TERM resistance mostly delays them rather than forcing the 5 s
  KILL. The committed test "real CLI cancellation retains all claims until the TERM-resistant
  converter exits" covers that.
- Marker checks run when a holder starts, not continuously, and "stopped" was sampled every
  80–300 ms.

### The publication window: cancel or death between the mark and the bump

Probe E (`probes/e-publish-window.ts`, `logs/e-publish-window.json`) uses real processes, the real
stop helper and real recovery. The publisher's write waits on a barrier. While it writes, the
record reads `{generation: 0, publishing: <job>}`.

| case | outcome |
| --- | --- |
| page Cancel, and the publisher dies at TERM | `cancelled`, generation 1 (from recovery), `publishing` null, claim free, next enqueue created |
| page Cancel, and the publisher lets the write finish 300 ms into the stop, like `build-docs.ts` | `cancelled`, generation **1**, not 2 (no double count), write completed, claim free |
| SIGKILL mid-write | before settle: `needsTransaction` true, job `running`; after one pass: `interrupted`, generation 1, `publishing` null |
| SIGKILL after the bump, before the finish | generation stays 1 (no extra bump); `interrupted` |

The committed integration tests also passed: "a build cancelled after it published still has that
output expired", "SIGTERM during an audit after another document failed keeps that failure and
records the publication" (fw9 `failed` with "fixture failure for fw9", resnet "Stopped by SIGTERM.",
generation 2 with `publishing` null, no claims), and "a stop during an audit keeps the document's
claim until the audit's whole tree has exited".

### PID identity: pidfds never retarget a replacement, mid-scan included

Probe D (`probes/d-pidns-midscan.py`, `logs/d-pidns-midscan.json`) runs under `unshare --user
--map-root-user --pid --fork --mount-proc`. It calls the branch's own `stop_tree()` in PID 1 of a
new pid namespace and uses `ns_last_pid` to put an unrelated process on a chosen PID at a chosen
point inside the stop. The replacement processes log every catchable signal they receive.

- **Case 1: the root is replaced during the table read.** The root and its child die, and an
  unrelated process takes the root's PID while its own child takes the child's PID. The table
  therefore holds the old root entry plus a child whose ppid is the root's PID. The replacements
  stayed in state `S` and received **no signals**.
- **Case 2: a recorded child is replaced between scan and `pin()`.** The child dies after the scan,
  and an unrelated child of PID 1 takes its PID before `pin()`. It stayed `S` with no signals,
  and the real tree was stopped.
  The root here ignores SIGCHLD. With an ordinary parent, a frozen root keeps a dead child as an
  unreaped zombie, so the PID cannot be reused while the stop runs.
- **Case 3, the control.** The same tree with nothing replaced was stopped whole.

**Is the probe sensitive?** I ran it against mutated copies of the helper (`mutants/*.diff`,
`logs/d-pidns-mutants.txt`):

- With `pin()` no longer validating the start time, case 2's unrelated process got TERM and CONT
  and died.
- With both identity rechecks removed (the post-table root check and the per-parent check), case
  1's replacement child got TERM and CONT.
- Removing only one recheck is still safe: each is enough on its own.

The docs (`docs/builds.md`, Process termination) state the limit correctly. Saved identities have
the clock-tick resolution of `/proc` start times (CLK_TCK 100, so 10 ms; `pid_max` 4194304 here),
and the docs claim no absolute identity guarantee.

### The stop helper: Ctrl-C, INT/TERM/HUP, SIGKILL and its rerun

**Committed tests,** all passing:

- `test_an_interrupted_stop_never_leaves_the_tree_frozen`: INT, TERM and HUP, twice each, while
  the tree is frozen.
- "a second Ctrl-C while the stop has the converter frozen…": exit 130, nothing stopped, no claims.
- "a stop helper killed while it has the tree frozen is run again…".

**Probe F** (`probes/f-stop-helper-kills.ts`, `logs/f-stop-helper-kills.json`) adds two cases:

- **SIGKILL once during the grace period,** with the tree resumed and ignoring TERM: the rerun
  stopped the tree, and `killTree` resolved after about 2.4 s with a 2 s grace.
- **SIGKILL of both runs while the tree is frozen:** `killTree` throws "killed by SIGKILL, twice"
  and the root stays `T`. This is the documented limit. If the frozen script was inside a
  transaction, `coordination.lock` would stay held until something sends CONT. The probe freed
  its own tree.

In probe D case 2's first attempt, an assertion fired inside the stop. Its `finally` resumed every
pinned process (root and child back to `S`), which is a real-kernel check of the resume path.

### Lock, startup and command line

- **Lock.** "kernel coordination lock releases when the owning OS process is killed" and
  "starting the server does not wait for the build lock, and the runner retries until it gets it"
  pass. `Runner.start()` installs its timer before the first pass.
- **Command line.** "the command line works by absolute path from any folder…" passes, from the
  fixture root and from `tmpdir()`, with `REFLOW_DATA_ROOT`, `REFLOW_DOCS_OUT` and
  `REFLOW_PDFS_OUT` unset.
- **Resolution in the real worktree** (read-only check). `git rev-parse --git-common-dir` gives
  `/home/doug/dev/reflow/.git`, so `mainRepo` is the main checkout and its `.venv/bin/reflow` is
  used. With `PYTHONPATH=<worktree>/src`, the main venv imports
  `/home/doug/.t3/worktrees/reflow/t3-274a9db0/src/reflow/__init__.py`. The worktree has its own
  `samples/`, and the code falls back to the main checkout's `samples/` when one is absent.
- **The original five P1s stay fixed:** the global dispatch slot, claim-before-record, atomic
  adoption by PID and start time, the go byte, and pidfd tree stops. The committed race tests pass
  (`races.test.ts`, 15 cases, including the controlled interleavings the first review reproduced),
  and the chaos run above found no overlap.

## Tests I ran

All runs used an isolated export (`git archive 2ccbda1 | tar -x -C /tmp/r5-safety/head`), with
`web/node_modules` symlinked to `/home/doug/dev/reflow/web/node_modules`. Python ran in the main
venv with `PYTHONPATH=src` of the export, so `reflow` resolved to
`/tmp/r5-safety/head/src/reflow/__init__.py`.

| command (in the export) | result |
| --- | --- |
| `cd web && bun test src/lib/builds` | 120 pass, 0 fail (47.5 s) |
| `cd web && bun test src` | 379 pass, 0 fail, 1360 expect() calls |
| `python -m pytest -o pythonpath=src -q tests/test_build_process.py tests/test_cli.py` | 31 passed |
| `GIT_DIR=<main>/.git GIT_WORK_TREE=<export> python -m pytest -o pythonpath=src -q` | 1421 passed, 1 skipped |
| `… -m pages --quick` | 631 passed, 6 skipped, 43 xfailed (the shared quick cache in the main checkout) |
| probes A, A2, B, C (×3), D (+3 mutants), E, F | as above |

Bun 1.4.3, Python 3.14.8, Linux 7.2.11.

**Not run:**

- No Next build, typegen, server or browser (the other reviewer's domain), and no ports.
- No full page suite (branch rule).
- No `claude -p` or any model.

**Cleanup.** Every probe process carried an `R5_OWNER` tag, and only tagged PIDs were ever
signalled. A final scan of `/proc` found none still running. Nothing in the main checkout or its
caches was deleted.

## Notes, not findings

- **A narrow gap in what counts as a publication.** The converter swaps its own
  DATA_ROOT folder, and the inspector reads `layout/` and `trace/` from it under `doc:<slug>`.
  That swap is not a recorded publication. Normally the public swap's publication covers it
  moments later, on the `ok` line. But a stop that lands between the converter's swap and the
  script reading `ok` (once stopping, `handle()` drops lines) leaves those cached reads unexpired
  until the next publication of that document.
- **Generations restart if the record is deleted.** If someone deletes `publications.json` or
  `.builds/` while a server runs, generations restart at 1. A server that had acknowledged
  generation N would then skip the new generation N. The build folder is trusted local storage;
  consider documenting "do not delete `.builds` while a server runs" next to the existing
  `coordination.lock` warning.
- **The lock helper and its parent.** `transaction()` keeps running its work if its lock helper
  dies alone. The helper ignores INT and TERM. A terminal hangup kills the script along with it,
  and the stop helper KILLs both together. Only a signal aimed at the helper alone, outside the
  contract, reaches this.
- **Merge.** `git merge-tree --write-tree main HEAD` still reports exactly one conflict: add/add in
  `web/src/instrumentation.ts`. The resolution in the r4 report fits main's synchronous
  `startAskOllama(): void`. Rerun "starting the server does not wait for the build lock" after
  the merge, then run the full page suite once on main.

## Decision for the backend domain

**Request changes:** fix finding 1, the hint's early return, and add the test described there. I
recommend fixing finding 2, the unguarded startup awaits, in the same patch. With those changes I
approve the backend domain: process ownership, the queue, locking, recovery and the publication
record. The other reviewer's approval of their own domain is still needed before merge.
