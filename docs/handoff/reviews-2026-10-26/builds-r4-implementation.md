# Builds UI, round 4: implementation report

Branch `feat/builds-ui`, worktree `/home/doug/.t3/worktrees/reflow/t3-274a9db0`, from `53766b6`
(the commit that fixed the original ten safety findings). This round finishes the partial work
preserved in `docs/handoff/recovery-2026-10-26/` (on main) and answers the round-3 review's P2 and
P3 findings. Nothing was merged or pushed, no issue was edited, ports 3000 and 11434 were not
touched, and the product calls no Claude model. **A fresh independent review is needed before merge.**

The partial work was inspected first and kept: the staged deletion of `builds-gate.tsx`, the
untracked `builds-switch.tsx`, and every tracked change (publications, `publish`/`settle`, the
stop helper's signal handling, the non-blocking start, the `build-docs.ts` stop guards). The
`(site)` and `(workspace)` layouts were changed back to main's versions, because the gate moved to
the root layout.

## Findings and what answers them

| finding | fix | proof |
| --- | --- | --- |
| P2: the client refreshed on a manifest mtime, before the server expired the cache on `done`, so the refresh rendered old content (and the audit window was missed) | Publications. `build-docs.ts` runs each write a page shows (the swap, the audit, the old audit's removal) through `BuildStore.publish`, which bumps the document's generation in `publications.json`. A poll expires every changed document (`revalidateTag(tag, {expire: 0})`), and only then records the generation as acknowledged and returns it as `published`. The client refreshes only when `published` changes. Its starting point is set by `proxy.ts` when the request arrives (header `x-reflow-builds-baseline`, which a request cannot supply itself). | `api.test.ts` "a poll never reports a generation before this server has expired it…"; mutation M7; browser: 3 refreshes, each after a poll with a higher `published` (old audit removed, swap during the audit, audit) |
| P2: a publication followed by a cancel or interrupt was never expired | `publish` bumps the generation whatever the job becomes, and even when the write throws. If the publisher dies mid-write, recovery (`settle`) records the publication. | `api.test.ts` "a publication that fails halfway still counts", "a publisher that died mid-write is recorded by recovery, then expired"; M14, M16; browser: a cancel after publishing kept the new 10 items, and the server render agrees |
| P2: unbounded done-pending records; one flock helper per job, even for duplicate slugs | One record per slug (`generation`, `publishedAt`, `publishing`), so it is bounded by the number of documents. Each slug is expired once however many builds published. The poll reads the file without the lock. One expiry pass runs at a time, and concurrent polls share the pass that is waiting. | `api.test.ts` "concurrent polls share one expiry"; churn measurements below |
| P2: the whole-page `BuildsGate` (children plus fallback) duplicated the HTML when off and made static routes expensive | One content tree. The root layout wraps `{children}` in a client `BuildsProvider` that stays inert until a small `BuildsSwitch` island (`connection()` inside `Suspense`) renders `EnableBuilds` with builds on. With builds off, the island is empty. | `bun run build`: every page `◐`. Raw HTML off vs on: one `<main>` each; on adds 84 bytes (the island's `EnableBuilds` reference and `published` map); off has no builds content |
| P2: the idle one-second timer spawned two Python helpers per tick | `BuildStore.needsTransaction(concurrency)` is a lock-free read that applies the same conditions as `settle` and `dispatch`. The runner takes the lock only when it is true. Pumps that arrive while one waits share it. | `races.test.ts` (busy slots: no lock; each kind of work is found; a dead job whose claim was taken over); M6, M12; runtime: **0** server helper starts over 12 s idle with two polling pages, and **0** over 5 s with one hanging build and one queued (concurrency 1) |
| P3: an interrupted stop helper left the tree SIGSTOPped (and the lock frozen) | The helper runs in its own session, ignores INT/TERM/HUP once started, and its `finally` sends CONT to every handle it froze. If SIGKILL ends it, `proc.ts` runs it once more, and that run resumes and stops the tree. Only a SIGKILL of both runs leaves the tree stopped (documented). | `test_an_interrupted_stop_never_leaves_the_tree_frozen`; `process.integration.test.ts` "a stop helper killed while it has the tree frozen is run again…"; M8, M11 |
| P3: SIGTERM during the audit after an earlier failure: `process.exit(1)` raced the stop handler and lost the failure | Every record ends exactly once through a memoized `finalize()`. Once stopping, only the signal handler exits (the main flow waits forever), and `fail`/`endRecord` ignore the outcomes of workers the stop killed. A document keeps the ending it reached. The audit's publication is in `publishing`, so the stop waits until it is recorded. | `process.integration.test.ts` "a stop during an audit keeps the document's claim until the audit's whole tree has exited"; M15 |
| P3: the initial poll refreshed and stole focus on every mount | The baseline is what this server had expired before the page's content was read. A page that is already current does not refresh. A refresh keeps focus unless the focused element was removed. | Browser: 0 refreshes in 7 s after mount; focus still on the same "Read transcript" element; a reload makes 0 refreshes |
| P3: the helper path worked only with CWD = `web/` | `lock.ts` finds `build-process.py` from its own file; `build-docs.ts` finds the web folder and the DATA_ROOT the same way | `process.integration.test.ts` "the command line works by absolute path from any folder…"; M9 |
| P3: the docs said a restart clears the cache | Corrected: Next keeps cache entries on disk, and only the tag state is in memory. A restarted server has acknowledged nothing, so its first poll expires every published document. | Runtime: after a command-line build made while the server was down, the restarted server rendered the old 10 items; the page's first poll expired them and it showed 9 about 0.3 s later |
| P3: mutations removing the dispatch claim check, the adoption PID/start checks or the go-byte guard all passed | New tests for each | M1–M5 fail tests (table below) |
| P3: awaiting the runner lock at startup could block Next (and Ollama) | `instrumentation.ts` starts the runner without awaiting it | `process.integration.test.ts` "starting the server does not wait for the build lock…" |
| P3: no retry timer after an initial failure | `Runner.start()` installs the timer before the first pass. A lasting failure is logged once, not every tick. | `races.test.ts` runner tests |

Client cache: `router.refresh()` clears the client cache only for the current route
(`node_modules/next/dist/docs/01-app/03-api-reference/04-functions/use-router.md`). The provider
records which publications each path was last shown at. When a navigation lands on a path last shown
at older publications, it refreshes once. In the browser, Back to a document page left during a build
showed 9 items from the client cache, then 8.

## The original safety guarantees

These are unchanged: the global flock, the claim before dispatch, pidfd identity, the worker
go-byte handshake, recovery, and stopping the whole tree. The suite's tests of them pass.

The previous reviewer's chaos and pid-namespace probes ran outside the suite, and their evidence was
lost in the move, so they were not repeated as such. A new pid-namespace probe
(`harness/pidns-reuse-probe.py`, run under `unshare --user --map-root-user --pid --fork
--mount-proc`) forces a dead process's PID onto a new process through `ns_last_pid`. The stop
helper, given the dead identity, left the new process running (state `S`, not stopped). Given the
real identity, it stopped it. A tree stop left no children (`logs/pidns-reuse-probe.txt`). The
recovery and exclusion run above is the nearest to chaos testing done in this round. The independent
review should repeat its own chaos probes.

The 16 guard mutations (`builds-r4-evidence/harness/mutate.py`, each in a disposable copy) all
fail at least one test:

| | broken guard | failing test |
| --- | --- | --- |
| M1 | dispatch checks the claim holder | dispatch never starts a queued job whose claim another job holds |
| M2, M3 | adoption checks the PID, the start time | adoption needs exactly the PID and the start time the dispatcher recorded |
| M4 | the go byte follows the save | a worker runs only after its identity is in the record |
| M5 | the wrapper waits for the go byte | `test_worker_runs_its_command_only_after_the_go_byte` |
| M6 | the lock-free check counts free slots | three races/api tests |
| M7 | expire before acknowledging | a poll never reports a generation before this server has expired it |
| M8 | rerun a stop helper killed by a signal | a stop helper killed while it has the tree frozen is run again |
| M9 | find the helper from the script's own file | the command line works by absolute path from any folder |
| M10 | generation 0 is not acknowledged | a publisher that died mid-write is recorded by recovery, then expired |
| M11 | the stop helper ignores INT/TERM/HUP | `test_an_interrupted_stop_never_leaves_the_tree_frozen` |
| M12 | the lock-free check sees a dead job | the lock-free check sees a dead job whose claim a live build has already taken over |
| M13 | the proxy overwrites a baseline the request brought | on: every page is told what this server had expired when the request arrived |
| M14 | a publication that throws still counts | a publication that fails halfway still counts |
| M15 | a stopping script never finalizes | a stop during an audit keeps the document's claim until the audit's whole tree has exited |
| M16 | recovery counts a dead publisher's write | a publisher that died mid-write is recorded by recovery, then expired |

M12 and M15 survived the first run. The two tests named for them were added, and the rerun caught
both (`logs/mutate.log`, `logs/mutate-rerun.log`).

## Checks

- `cd web && bun test src`: 379 pass, 0 fail. `bun run typecheck`, `bun run lint`: clean.
  `bun run build`: every page `◐`, API routes `ƒ`, proxy `ƒ`.
- Python, main venv (`/home/doug/dev/reflow/.venv/bin/python`) with `PYTHONPATH=src` resolving
  `reflow` to this worktree's `src/reflow/__init__.py`: fast suite 1421 passed, 1 skipped;
  `tests/test_build_process.py` 8 passed; `-m pages --quick` 631 passed, 6 skipped, 43 xfailed.
  No Python under `src/` changed in this round. The full page suite was not run (branch rule).
- Runtime: a production copy (`next build`) with two `next start` servers on one data root, builds
  on (:3497) and off (:3498), and headless Chromium making real clicks. The converter and audit were a
  fixture (`harness/fixture-reflow.py`) that copies a prepared output, one review item fewer each
  time, and sleeps or hangs as told. `python3` was a shim that logs each helper start with its parent
  PID. Results are in `docs/builds.md`, "Verification of the October 26 fixes". Logs, harness and
  screenshots are in `builds-r4-evidence/`. Also exercised: exclusion (`docs:build fw9` during a page
  build: skipped), and recovery (the server SIGKILLed, not its build, then restarted: the build was
  still running and held its claim; Cancel from the new server stopped its whole tree and released
  the claim).

One observation, not a defect found in this code: on the first load after a restart, Chromium kept
two of the prefetches that followed the first refresh open, so `networkidle` never came (the
harness waits for `load`). Replayed, they answer in milliseconds. Identical prefetches raced against
the first poll from outside a browser all answered (`logs/prefetch-after-restart.txt`). The page
showed the new content.

## Environment

- `web/node_modules` in this worktree is a gitignored symlink. It pointed at the deleted old
  checkout and now points at `/home/doug/dev/reflow/web/node_modules`. No other repair was needed.
- `rsync` is not installed (`paru -S rsync`). It was only wanted for copying the production export;
  `tar` did the job.
- Every process I started (the two servers, their builds, the browsers, the test runs) has been
  stopped by PID or by its own process group. Nothing else was signalled.

## Limits (also in docs/builds.md)

- SIGKILL of both stop-helper runs leaves the tree stopped until something sends it CONT.
- The baseline needs the proxy to run in the process that renders the page (`next start` does; the
  docs say a proxy "can run outside of your application's main runtime"). Elsewhere, the header
  carries `{}` and a page refreshes once on its first poll: a safe failure.
- A page from the client cache shows its cached content until the navigation refresh arrives.
- With builds off, nothing expires the cache (default cache life, 15 minutes); a second server on
  the same data root with builds on expires only its own cache.

## Merge notes

- Main has moved past this branch's base (`e4418de`), including the Ollama watchdog (`26ca83b`).
  `git merge-tree --write-tree main feat/builds-ui` reports one conflict, add/add in
  `web/src/instrumentation.ts`; `src/reflow/cli.py` and `web/next.config.ts` merge cleanly. The
  resolution is one `register()` that starts Ollama first and independently of `buildsEnabled()`,
  then the runner (`startBuildsRunner` checks the gate itself), neither awaited:

  ```ts
  if (process.env.NEXT_RUNTIME === "nodejs") {
    const { startAskOllama } = await import("@/lib/ask");
    startAskOllama();
    const { startBuildsRunner } = await import("@/lib/builds/system");
    startBuildsRunner();
  }
  ```

  The test "starting the server does not wait for the build lock" imports `register` from
  `instrumentation.ts`, so rerun it after the merge, where `register()` also calls `startAskOllama()`.
- `web/src/proxy.ts` now does three things: it gates `/builds`, returns a 404 for unknown documents,
  and sets the baseline header. Its matcher lists `/`, `/about`, `/review`, `/builds`,
  `/builds/:path*`, `/docs/:slug`, `/view/:slug` and `/inspect/:slug`. A page added later outside
  the matcher gets the island's fallback (what has been expired by now), which is safe for pages
  that show no document.
- After merging, run the full page suite once on main (`-m pages`).

## For the independent review

Worth attacking: the ordering of the proxy-header baseline against content reads (a request that
arrives during an expiry pass); `needsTransaction` against concurrent writers (a stale read is meant
to be caught by the next pump); `publish` when the job is cancelled between the mark and the bump;
the navigation rule with intercepted routes (the `/view` dialog); and `finalize()` with a signal
during the main flow's own finalize.
