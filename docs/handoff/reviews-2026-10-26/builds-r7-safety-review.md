# Builds UI, round 7: independent backend review of the r6 fixes

Review of the exact diff `9628190..5c2505b` on `feat/builds-ui`, in the worktree
`/home/doug/.t3/worktrees/reflow/t3-274a9db0`. While I worked, HEAD moved to `a3c43de`, which only
adds `builds-r5-ui-review.md`. The code there is identical to `5c2505b`.

**Not covered.** Near the end of this review, another agent left uncommitted edits in the worktree,
timestamped 17:44:

- `web/src/lib/builds/record.ts`, which adds `readPublications`;
- `web/src/lib/builds/store.ts`, where `publications()` now calls it;
- `web/src/lib/docs-data.ts`.

I did not review or touch them. Every result here comes from exports of the committed `5c2505b`.
From a read, the `store.ts` change looks behaviour-preserving: the same file, the same parse and
the same `{}` fallback. Even so, any committed change to `store.ts`, `record.ts`, `lock.ts` or
`build-docs.ts` after `5c2505b` needs its own backend check.

**Domain:** the backend only. This round covers the two r5 findings and the code the fix touched:
`BuildStore.needsTransaction`, the main flow of `build-docs.ts` around startup, the audit-removal
publication, and the signal handler's single finalize. I did not repeat the whole-branch review r5
approved (exclusion, pidfds, flock, the go byte, the publication record). The UI belongs to the
other reviewer.

**Verdict for this domain: approve `5c2505b`.** Both r5 findings are fixed. The new tests fail on
the old code and pass on the new. I attacked the new catch, the audit-removal tracking and the
single finalize with real processes, mutation controls and a stop-time fuzz of the whole run. None
of them showed a regression.

I found one new P3, below. It is **older than this round**: it reproduces on the old code at the
same rate, and it does not block. A Ctrl-C to the terminal's process group can kill a
coordination-lock helper while its Python is still starting. The transaction that helper served
then fails. Exclusion holds, and the next server pass corrects the record. A one-line candidate fix
removed every case in my runs.

I edited no code and made no commit, merge, push or issue edit. I ran no nested agents. I did not
switch branches, and I ran no Next build, server or browser. I used no ports and touched no process
I had not started. One disclosure: `bun run typecheck` runs `next typegen` first, and it did so
inside my `/tmp` export only. The worktree and the other reviewer's export were not touched. The
only files I added are this report and `builds-r7-safety-evidence/`, both uncommitted.

## r5 finding 1 (P2): fixed

**The change** (`web/src/lib/builds/store.ts:96-111`). The early return when no claim and no
publication exist is gone, so the job records are always listed. The rest is unchanged:

- An active job that does not `holds()` makes the answer true.
- So does a claim or a publication whose holder does not hold.
- So does a queued page job while a page slot is free.

`holds()` is the predicate `settle()` uses, so a `true` is always something one transaction fixes,
and no condition can keep the runner taking the lock every tick. `listJobs` skips a file that does
not parse (`record.ts:116-128`), so reading the records on an idle server cannot wedge the runner
on a bad file. The cost is reading about 50 small files per tick and per poll, with no helper
process.

**Checks.**

- **Committed tests.** These two fail on the old code and on a copy with only the early return
  restored (`mutants/m-early-return.diff`). They pass on head:
  - `races.test.ts`, "a dead job whose claim a finished takeover removed is still settled when a
    server starts".
  - The real-process integration test "a server that starts after a dead command-line build and a
    later successful one…".
- **"CLI killed, successful rebuild releases the claim, runner start settles the stale job in one
  transaction".** The integration test above does exactly this. I also reran r5's probe A on head:

  | | head | old |
  | --- | --- | --- |
  | B, the rebuild | exit 0, claims folder empty | the same |
  | server transactions | **1** | 0 |
  | job A afterwards | `interrupted` | still `running`, stage "Starting" |
  | `statusView(fw9)` | "Built just now" | "Building: Starting" |
  | active jobs | none | one phantom |

- **Probe A2, the natural path.** On head, Ctrl-C during PUBLIC_NAMES exits **130**, and the record
  is `interrupted` at once. The rerun exits 0. A server then takes 0 transactions and nothing is
  active. On the old code the Ctrl-C exits 1 and the job stays `queued` forever.
- **Idle.** The existing idle and busy-slot tests still pass. In the new unit test, the server goes
  back to 0 transactions after it settles.

**The r5 `finishedAt` nit is still there.** It is older than this round and does not block. In probe
A on head, `statusView` reads "Built just now" only because the start pass settled A within about
0.1 s of B. The old-code control, which settles about 3 s later, reads "Build interrupted" after a
later successful build. A server that starts long after B will show that.

## r5 finding 2 (P3): fixed

**The change** (`web/scripts/build-docs.ts:271-288` and `383-388`). The body moved into
`async function convert()`, and the main flow now runs:

```ts
try { if (jobs.length) await convert(); } catch (error) { if (stopping) await forever(); throw error; }
```

The audit removal now goes into `publishing`, and the loop refuses to start one once `stopping` is
set.

**Why the catch cannot deadlock.** `stopping` is set only by the signal handler (`:253-268`). Every
path out of the handler ends in `process.exit(130 | 143)`, or in `process.exit(1)` from its catch.
`forever()` is reached only while `stopping` is true, so the handler is running and holds pending
I/O. Two things back this up:

- **Bun's behaviour.** With nothing pending, a top-level await on a promise that never settles
  spins at about 100% CPU. A pending timer or child keeps it at 0%.
- **The control.** A copy whose catch always waits (`mutants/m-catch-always-waits.diff`) shows
  what a wrong guard would do: on a startup failure with no stop, it hangs at 99 CPU ticks/s
  (CLK_TCK 100), with both records `queued` and both claims held. Head exits 1.

**Why it hides no failure that is not a stop.** When `stopping` is false, the catch rethrows
exactly as before. Probe H ran three startup failures with no signal:

| case (no stop) | head | old | catch-always-waits mutant |
| --- | --- | --- | --- |
| H1: the PUBLIC_NAMES python exits 3 | exit 1 in 132 ms, "could not read PUBLIC_NAMES" | exit 1 | hangs at 100% CPU |
| H2: a sample PDF is missing (`copyFile`) | exit 1, ENOENT | exit 1 | hangs |
| H3: the audit-removal publication fails (`publications.json` is a directory) | exit 1, EISDIR, not swallowed by the `.catch(() => {})` copy | exit 1 | hangs |

In every head case, a server pass afterwards settles both records in 1 transaction.

**SIGINT to the group and SIGTERM during PUBLIC_NAMES.** On head, both give 130 or 143. Both
records end `interrupted` with "Stopped by …" and a null `childPid`. The claims are released, the
converter never starts, and nothing leaks. Four sources agree:

- **The committed tests** pass on head and fail on the old code and on a copy without the catch
  (`mutants/m-no-catch.diff`). They check the exit code, the stderr, the records, the claims, that
  the converter never started, that the python and its `sleep` are gone, and a clean rerun.
- **r5's probe B, rerun:**

  | stop | head | old |
  | --- | --- | --- |
  | SIGTERM to the script | exit **143** in 158 ms; both `interrupted: Stopped by SIGTERM.`; claims `[]`; no stderr | exit 1, stack trace; both `queued`; both claims held |
  | SIGINT to the group (Ctrl-C) | exit **130** in 151 ms; both `Stopped by SIGINT.`; claims `[]` | exit 1; both `queued`; claims held |
  | page Cancel (`store.cancel`) | exit 143; both `cancelled`; claims `[]` | exit 1; `cancelled` only through `cancel()`'s recovery |

- **Probe I, stops that make the handler work longer:**
  - **I1: SIGTERM while a TERM- and INT-resistant PUBLIC_NAMES worker runs.** The stop escalates to
    KILL, and the script exits 143 after 5.19 s. Each record is finished once and `process.exit` is
    called once. Claims `[]`, nothing left over.
  - **I2: Ctrl-C, then SIGTERM 30 ms later.** Exit 130, "Stopped by SIGINT." once per record.
  - **I3: SIGTERM, then Ctrl-C 1 s into the grace period.** Exit 143, finalized once.
  - On the old code, I1–I3 all exit 1 with the records `queued`.
- **The fuzz, below:** 28 of 28 stops in the PUBLIC_NAMES phase were clean.

**Audit-removal tracking.** The committed suite does not cover it. These copies pass all 33 tests in
the two changed files:

- removal not added to `publishing` (`mutants/m-removal-untracked.diff`);
- no `stopping` guard before a removal (`mutants/m-removal-no-guard.diff`);
- the catch-always-waits mutant.

The fuzz catches the two removal mutants. Both old audits are present, every write is slowed by
150 ms, SIGTERM goes to the script, and the offsets run from 400 to 1000 ms in 20 ms steps:

| | runs | a publication left in progress at exit (generation behind its marks) |
| --- | --- | --- |
| head | 31 | **0** |
| removal not in `publishing` | 31 | 8 (of 23 stops in the removal phase) |
| no `stopping` guard | 31 | 14 |

There is no race on the push. The `stopping` check, `published()` up to its first await, and
`publishing.push` all run in one synchronous step. A signal handler cannot run between them. After
`stopping` is set, `handle()` ignores lines, the audit loop checks `!stopping`, and the removal loop
throws, so nothing new enters `publishing` after the handler has counted it.

**The handler finalizes exactly once.** The preload counts every `BuildStore.finish` and every
`process.exit`. In every fuzz run that the handler ended with 130 or 143, I saw exactly one `finish`
per record and one `process.exit`. That is every SIGTERM run after the handlers were installed and
every Ctrl-C run except the lock-helper cases below. The runs that exited normally finished each
record exactly once too. `finalize` is memoized, a second signal returns at `if (stopping)`, and the
main flow never calls `finalize` once `stopping` is set.

## The stop-time fuzz (probe G)

Probe G runs the real `build-docs.ts` with fixture converters on two documents, both with an old
`audit.json`. Each publication's write takes 150 ms more. A stop is sent at a given offset, either
SIGTERM to the script or SIGINT to its group. The run is about 1.9 s long:

- handlers installed at about 75 ms;
- PUBLIC_NAMES at 79–440 ms;
- the two audit removals at 440–945 ms;
- convert-many at 945 ms;
- the public swaps at 1010–1240 ms;
- the audits at 1240–1810 ms;
- finalize at 1840 ms.

For each run the probe checks:

- no hang, no exit 1 and no stack trace;
- the exit code matches the signal;
- exactly one `finish` per record and one `process.exit`;
- no active record and no claim;
- every marked publication was bumped, and `publishing` is null;
- no leftover tagged process;
- a server started afterwards leaves nothing active or publishing.

Head, offsets 0 to 2000 ms in 25 ms steps, both signals, 162 runs:

| phase at the signal | runs | exits | violations |
| --- | --- | --- | --- |
| before the handlers are installed | 8 | killed by the signal (baseline) | transient lock helpers only; 0 after a 2 s grace in a 16-run rerun; a server then settles anything left in 1 transaction |
| PUBLIC_NAMES | 28 | 14 × 143, 14 × 130 | 0 |
| audit removal | 38 | 19 × 143, 19 × 130 | 4, all Ctrl-C: the lock-helper finding |
| public swap | 38 | 18 × 143, 20 × 130 | 2, all Ctrl-C: the same |
| audit | 30 | 16 × 143, 12 × 130, 2 × 1 | 2, all Ctrl-C: the same |
| finalize | 4 | 2 × 143, 2 × 1 | 2, all Ctrl-C: the same |
| after exit | 16 | 0 | 0 |

**SIGTERM: 81 runs, 0 violations once the handlers are installed.** Every Ctrl-C violation traces
to the finding below. On the copy without the catch, the fuzz gives exit 1 in 32 of 32 runs at
75–450 ms.

## New finding (P3, pre-existing, not blocking): Ctrl-C can kill a lock helper while it starts

**What happens.** `transaction()` spawns `python3 build-process.py lock` in the caller's process
group (`web/src/lib/builds/lock.ts:39`, without `detached`). The helper ignores INT and TERM only
once `main()` runs (`build-process.py:123-125`), after Python's own startup. A terminal Ctrl-C
reaches the whole group. A helper still starting up dies, so the transaction rejects with "Build
lock helper exited null/130." No work runs without the lock.

The stop helper does not have this problem. It is spawned `detached: true` (`proc.ts:97`) for
exactly this reason. The r5 note said the lock helper ignores INT and TERM, which is true, but it
did not consider this startup window.

**How wide the window is** (probe J, `j-lock-helper-window.json`, 20 trials per delay):

| SIGINT sent this long after the spawn | result |
| --- | --- |
| 0, 5, 10 or 20 ms | 20 of 20 died before locking |
| 15 ms | 19 of 20 |
| 30 ms or later | 0 of 20; all locked |

Probe K (`k-lock-after-locked*.json`) made 1,230 trials between 12 and 26 ms.

- **Exclusion held in every trial.** The helper never released the lock while work was running.
- **Some failures came after the work.** In 9 trials at 18 ms, CPython swallowed the
  KeyboardInterrupt ("Failed checking if argv[0] is an import path entry"). It went on to lock,
  held the lock until its stdin closed, and then re-raised SIGINT at exit. `transaction()` therefore
  rejected **after** the work had committed.

**What build-docs.ts does with it** (fuzz, Ctrl-C only; the preload logs the reasons):

- **A publication's bump fails.** This happened in the audit removal and the public swap. The script
  still exits 130 with "Stopped by SIGINT.", but `publications.json` keeps `publishing: <job>`, one
  generation behind. That breaks r4's "a stop waits for its publication to be recorded" until a
  pass runs.
- **A finalize transaction fails.** This happened when the main flow's own `finalize()` had started.
  The handler's catch exits **1** with a stack trace, and a record is left `queued`. A later settle
  ends it with the generic "process ended" error instead of "Stopped by SIGINT."
- **What fixes it.** In every case the next pass of any server takes 1 transaction. It finishes the
  record, frees the claim and bumps the publication. Claims and exclusion are never at risk.

**It is older than this round.** The old code, with only the r6 script and store changes reverted,
shows the same violations:

| | Ctrl-C runs | violating |
| --- | --- | --- |
| old, offsets 1000–1900 ms | 37 | 9 (swap, audit and finalize phases) |
| head, offsets 600–1900 ms | 53 | 10 |

5c2505b only makes the removal case better: on the old code the same lost bump in the removal
crashed the script with exit 1.

**Candidate fix, checked in a disposable copy** (`mutants/fix-lock-detached.diff`). Add
`detached: true` to the lock helper's spawn, as the stop helper already has. The helper still exits
when its parent's pipe closes, and the tree stop still finds it by its parent PID.

- Ctrl-C fuzz at 600–1900 ms: **0 of 53** violations.
- `bun test src/lib/builds`: 124 of 124 pass.

A test could send SIGINT to the group while a publication's bump transaction starts, then expect
exit 130 and `publishing` null.

## Other notes (not findings)

- **A failure during a stop is not shown.** When a real failure that is not a stop coincides with a
  stop, the catch waits for the handler. The run then reads "Stopped by …" and exits 130 or 143,
  without the original error. I think that is acceptable, because the user asked to stop.
- **Test gaps worth closing.** The suite does not cover the audit-removal tracking or its guard, nor
  that a startup failure with no stop still exits 1 (the catch-always-waits copy passes everything).
  Probe H1 and a removal-window stop like probe G would cover both.
- **A docs wording tweak.** `docs/builds.md` says the handler ends every record as "Stopped by
  <signal>". A page Cancel ends them `cancelled` (probe B), which the code gets right.
- **Before the handlers are installed** (the `mkdir`s and one `enqueue` transaction per document),
  a signal still kills the script by its default action. This is baseline, as r6 says, and a server
  settles what is left in 1 transaction. The window grows with the number of documents: about 75 ms
  for two documents here.

## Tests I ran

**Where they ran.** Exports: `git archive 5c2505b` to `/tmp/r7-safety/head`, `9628190` to
`/tmp/r7-safety/base`, with `web/node_modules` symlinked to the main checkout's. Mutants are copies
of the head export. Bun 1.4.3, Python 3.14.8, Linux 7.2.11.

| command or probe | result |
| --- | --- |
| head: `bun test src/lib/builds` | 124 pass, 0 fail (50.2 s) |
| head: `bun test src` | 383 pass, 0 fail, 1401 expect() calls |
| head: `bun run typecheck` (typegen in the export), `bun run lint` | clean |
| `races.test.ts` + `process.integration.test.ts` on `old` | 29 pass, **4 fail** (exactly the 4 new tests) |
| the same on `m-early-return` / `m-no-catch` | 31 pass, 2 fail each (their own tests) |
| the same on the removal mutants and `m-catch-always-waits` | 33 pass (not covered; caught by probes G and H) |
| r5 probes A, A2, B on head and old | the tables above |
| probe G: head 162 + 16 + 31 runs; old 37; mutants 31 + 31 + 32; candidate fix 53 | the tables above |
| probes H and I on head, old and `m-catch-always-waits` | the tables above |
| probes J and K | the windows above |
| candidate fix: `bun test src/lib/builds` | 124 pass |

**Not run:**

- Python tests, because no Python changed in this diff.
- The page suite, quick or full (the branch rule for the full one).
- No Next build, server, browser or port.
- No `claude -p` or any model.

## Limits

- **The fixtures.** Probes use fixture converters and a fixture venv python, as r5 did and as the
  integration tests do. The publication writes are slowed by 150 ms through the preload to widen the
  mark-to-bump window. The real script, `BuildStore`, lock, stop helper and `/proc` checks run
  unmodified.
- **Phase labels are approximate.** They come from the last event logged before the signal. The
  invariants do not depend on them.
- **Timing and load.** Each offset was run once per signal, and other agents were testing on this
  machine at the time. The counts are rates, not proofs, and timing-dependent runs vary by a few
  runs.
- **The Ctrl-C window.** It was measured with this machine's Python start time (about 20–30 ms).
  A slower start widens it.

**Cleanup.**

- Every probe process carried an `R5_OWNER` tag, and only tagged PIDs were signalled.
- One stray process of mine was stopped by its PID: my own `bun` test of the never-settling await.
- A final scan found no tagged process, no fixture `sleep` and no probe runner still alive.
- Nothing in the main checkout or its caches was touched. My only changes to the worktree are
  these two untracked additions. The modified `record.ts`, `store.ts` and `docs-data.ts` are
  another agent's, and I did not touch them.

## Decision for the backend domain

**Approve `5c2505b` (code identical at `a3c43de`).** This does not cover the uncommitted
`record.ts`, `store.ts` and `docs-data.ts` edits that appeared in the worktree during the review.

- **r5 finding 1** is fixed: a dead job left without a claim is settled by the first server pass,
  in 1 transaction.
- **r5 finding 2** is fixed: a stop during startup finalizes through the handler with 130 or 143.
  A failure that is not a stop still exits 1, and nothing hangs.
- **The audit-removal publication** is now awaited by a stop and refused once stopping.
- **No regression** came out of the mutation controls or the fuzz.

The new lock-helper P3 is older than this round, recovered by the next pass, and safe for
exclusion. I recommend the one-line `detached: true` follow-up with a test, but it does not block
the merge.

The UI reviewer's approval is still needed before merge. The merge notes from r5 still apply: the
`instrumentation.ts` add/add conflict, rerunning "starting the server does not wait for the build
lock" after the merge, and then the full page suite once on main.
