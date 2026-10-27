Review of `feat/builds-ui` at `e3db6156bdaf582ec04d9d93ee636ab3eddebff0`, against main `0b7d1faa2fc9b92e3dfa65ef0edb845be1eb1136`.

I found five P1 issues, four P2 issues including the known production-file gap, and one P3 issue. The process and queue guarantees need changes before merge.

The author continued committing during this review. I froze the requested commit with `git archive` into `/tmp/sol-review-builds-ui/head` and checked that snapshot. Later commits, including the public-file serving and proxy fixes, are outside this review. I did not edit or commit anything in either checkout. Reproduction scripts and logs are retained in `/tmp/sol-review-builds-ui/`.

1. **P1: Two server processes can start the same queued job.**

   Evidence: `web/src/lib/builds/runner.ts:54` reads a snapshot, counts running jobs, then spawns at line 74 before writing `running` at line 86. `pumping` and `children` are local to one Runner. The `globalThis` singleton covers module reloads within one process, but cannot coordinate dev plus start or two production servers. The slug claim belongs to the job, so both runners regard that same job as eligible. The child adopts it without acquiring another execution lock.

   Repro: `bun /tmp/sol-review-builds-ui/repro.ts`, first case. Two independent stores/runners share one real jobs directory. A barrier lets both finish their queued snapshot before either dispatches. Both spawn the identical job, with PIDs 1000 and 1001 in the fake process adapter. Both use concurrency 1. This is a controlled scheduling interleaving, not a filesystem mock.

   Impact: overlapping conversions and publication for one slug, overwritten PID ownership, and cancellation that can find only one build. Acquire an atomic execution claim before spawn, and coordinate the global concurrency decision across server processes.

2. **P1: A runner can execute a UI job that lost its slug claim to a live CLI build.**

   Evidence: `web/src/lib/builds/store.ts:137` publishes a queued job before `claim()` succeeds. The runner consumes every queued UI record and never checks that it owns `claims/<slug>.json`. The losing enqueue subsequently deletes its record at line 140. `web/scripts/build-docs.ts:129` accepts an adopted job without checking claim ownership.

   Repro: `bun /tmp/sol-review-builds-ui/unclaimed-real-repro.ts`. This runs the unchanged build script in a temporary fixture with a harmless stub converter. Start a CLI build of fw9. Pause a UI enqueue after it finds that CLI holder. Pump the runner and wait for its child to adopt the temporary UI record and start its converter. Resume enqueue. The result is `created:false`, both converter PIDs are alive, and the UI job record is now missing. The script cleans up its own processes. The third case in `repro.ts` demonstrates the same interleaving with fake processes.

   Impact: the API says no second build was created while an untracked build is actually running alongside the CLI build. Queued records must become runnable only after claim acquisition, and dispatch/adoption must verify ownership.

3. **P1: Recovery can delete a newly acquired live claim.**

   Evidence: `web/src/lib/builds/store.ts:220` reads a claim and awaits its holder check, then unconditionally removes the pathname at line 223. Another process can replace the stale claim during those awaits. `release()` at line 124 has the same read-then-remove structure. The stale-takeover code also temporarily removes a pathname with `rename`, including when it later discovers that it moved another claimant's live claim.

   Repro: second case in `bun /tmp/sol-review-builds-ui/repro.ts`. Leave a claim pointing at a finished job. Pause recovery after its stale-holder decision. A second store takes over and queues a new live job. Resume recovery. Its removal deletes that new claim. A third enqueue succeeds, leaving two active fw9 jobs. Output includes `claimSurvived:false` and `thirdCreated:true`.

   Impact: even a single runner plus a CLI claimant can lose per-slug exclusion. Serialize claim replacement and cleanup using shared per-slug coordination. A separate read followed by unlink is insufficient. The existing hard-link creation operation itself is atomic; deletion and replacement are the problem.

4. **P1: Cancellation can release a slug while the old build is still executing.**

   Evidence: `web/src/lib/builds/store.ts:181` snapshots the job. If that snapshot was queued with no PID, lines 185–186 finish it without stopping any process, even when the runner has since started it. The cancel marker is checked before spawn, but there is no marker check after the PID handoff and no regular marker check in the script. Separately, the signal handler at `web/scripts/build-docs.ts:202` sends TERM to the converter, finishes the records and releases their claims, then exits without awaiting the converter or its descendants.

   Repro A: `bun /tmp/sol-review-builds-ui/cancel-handoff-repro.ts`. Pause cancel after its initial queued read, pump the runner, then resume cancel. Result: `record:"cancelled"`, `childStillAlive:true`, `killCalls:[]`, `retryCreated:true`.

   Repro B: `bun /tmp/sol-review-builds-ui/cancel-repro.ts` runs the real script with a stub converter that ignores TERM. While `store.cancel()` is still terminating the tree, fw9 is already cancelled, resnet from the same CLI invocation is interrupted, both claims have been released, and a fw9 retry is accepted while the old converter is alive. The old converter is eventually killed by the server's escalation. The fixture must use fresh data/PID paths if rerun because the first run intentionally leaves a newly queued retry.

   Impact: retry can overlap an allegedly cancelled conversion. Cancelling one job in a multi-document CLI invocation also stops the other jobs, without a UI warning. Preserve exclusion until the owned processes have stopped, and make cancellation work across the queued-to-running handoff.

5. **P1: PID reuse during the process-table scan can signal an unrelated process tree.**

   Evidence: `web/src/lib/builds/proc.ts:112` checks the root's start time once. It then awaits the entire `/proc` table and sends TERM to every collected PID at line 114 without another identity check. `descendants()` does not check that the root entry in that table still has the requested start time. If the root dies and its PID is reused during the scan, the traversal can collect the replacement process's children. The checks after TERM are too late; they can also accept those unrelated children because their start times came from the new table.

   Repro: `bun /tmp/sol-review-builds-ui/proc-race.ts`. It uses an exact copy of `proc.ts` with only the filesystem import replaced by a deterministic adapter, and intercepts `process.kill`, so no actual signals are sent. The initial root stat has start 100; the table has the same PID with start 200 and a new child. The code issues TERM to both replacement PIDs. The adapter and copied implementation are retained for inspection.

   Check that the scanned root still matches before traversing, and verify each identity immediately before signalling. For the stated absolute guarantee against PID reuse, use an OS identity handle such as a pidfd; a start-time read and a later `kill(pid)` retain a smaller race.

6. **P2: After restart, a surviving build can finish without advancing the queue.**

   Evidence: `web/src/lib/builds/runner.ts:32` recovers and pumps once at startup. Only children spawned by this Runner receive exit callbacks. A surviving pre-restart build occupies a slot but has no callback in the new server. There is no timer or watcher that pumps after it finishes. A later API poll rescues the queue, contradicting the design's guarantee that it advances without anyone opening a page.

   Repro: `bun /tmp/sol-review-builds-ui/restart-repro.ts`. Start a fresh runner with an externally owned live fw9 job and queued resnet. Finish fw9 and remove its process. Resnet remains queued with zero spawns. A manual pump immediately starts it.

   Monitor adopted jobs or run an unreferenced recovery/pump timer, so progress does not depend on an open browser.

7. **P2: Builds outside the newest 20 never have their cache tags invalidated.**

   Evidence: `web/src/lib/builds/api.ts:48` calls `snapshot()` with its default recent limit of 20, then uses that truncated display history as its invalidation work list. A CLI invocation can finish more than 20 documents while no browser is polling. Repeated GETs still see only the newest 20.

   Repro: `bun /tmp/sol-review-builds-ui/cache-repro.ts`. Create 21 completed jobs, call `listBuilds()` twice, and record invalidation calls. Only 20 slugs are invalidated; the oldest fw9 job still has `revalidatedAt:null`. The same omission eventually becomes permanent when history pruning deletes the record.

   Process every pending invalidation independently of the limited recent list returned to the UI.

8. **P2: An open converted document does not refresh after a rebuild.**

   Evidence: the converted branch of `web/src/app/(site)/docs/[slug]/page.tsx:28` has no BuildsProvider. The provider exists in the unconverted notice, the documents table, and `/builds`. Converted viewer/inspector pages likewise have no build polling. In addition, `web/src/reflow/react/useReflowDocument.ts:66` fetches its manifest only when `base` changes, so merely adding a server refresh would not reset the existing viewer's manifest/chunk state.

   Repro: `/tmp/sol-review-builds-ui/converted-repro.ts`, run against the temporary production server described below. Open a converted fw9 with six pages. Publish a seven-page manifest and a done record, and call `/api/builds` separately to invalidate the server cache. The open document makes zero build polls and still says six pages after 5.5 seconds. Reloading shows seven pages. Output is retained in `converted-browser.log`.

   Add build completion observation where the design promises live updates, and reset the viewer by document version when its conversion changes.

9. **P2, known limitation: Production builds can report success while new document assets return 404.**

   Evidence: this commit still publishes into `public/`, whose production file index is captured at startup. I reproduced this on `next start` at port 3497: write a new `public/docs/fw9/manifest.json` after startup, invalidate the document cache, and the server-rendered summary reads the new page count while the manifest URL returns 404. See `converted-browser.log`, `added-file-http 404`.

   The documentation is candid, but it does not make a successful Build action produce a usable reader. I would accept this temporarily for a development-only rollout. Before supporting the documented `REFLOW_BUILDS=1` production workflow, serve newly published public outputs through a constrained runtime route or make the required restart explicit in the successful job's UI. The author added a serving fix after the reviewed SHA; this report does not assess that implementation.

10. **P3: A failed initial poll hides the error behind “Checking builds…”.**

    Evidence: `web/src/components/builds/builds-view.tsx:96` returns before rendering `error`. The provider records the failure, but `data` remains null until a successful response. The same situation affects initial document status cells.

    Repro: `browser.ts` intercepts `/api/builds` with 503 before opening `/builds`. The rendered page keeps saying “Checking builds…” and never displays “Could not reach the server to check the builds.” See `browser.log`. Render the error before the initial-loading return and expose a retry action or the ongoing retry status.

Other requested checks:

- The HTTP gate uses the same `buildsEnabled()` function in the API, page gate, and instrumentation. A production server without the flag returned empty 404s for GET/POST, cancel, and retry. The list rendered no build buttons or Builds link. Headerless GETs were accepted as documented; cross-site, same-site, and foreign-Origin GETs returned 403. Slugs supplied through the public enqueue/retry path are checked against SAMPLE_DOCS, IDs are validated, and spawn uses an argument array rather than a shell. I found no request-driven command injection or slug traversal.
- Missing Sec-Fetch-Site and Origin are deliberately allowed. This is not authentication, and production opt-in must remain restricted to trusted operators. Origin comparison checks the host rather than the entire origin, which agrees with the documented policy. The JSON/body-size check is only applied to enqueue; cancel/retry accept a bodyless POST and do not enforce the documentation's claim that every POST is JSON with a 1,000-byte cap. Their own UI relies on bodyless requests. I did not establish a browser CSRF exploit beyond the explicitly accepted headerless-client model.
- `.builds` is a trusted local directory, not a hardened boundary against local filesystem writers. `readJob` follows symlinks; log opens and cancel-marker writes do too. `security-boundary-repro.ts` places a cancel-marker symlink in a temporary jobs directory and demonstrates that Cancel truncates its target. No public route supplies a way to create that symlink. If group-writable or otherwise untrusted DATA_ROOTs are supported, reject symlinked directories/files, use no-follow/exclusive opens where appropriate, and check file identity. Hostile JSON slugs cannot inject shell syntax, but the runner also needs the ownership checks in findings 1 and 2.
- `/proc/<pid>/stat` parsing uses the final closing parenthesis and the correct start-time field. Zombies are excluded. On a non-Linux host the helpers return null/false and do not signal arbitrary PIDs, but functionality is broken: queued CLI jobs can be recovered as interrupted while alive, and running jobs with null pidStart cannot be cancelled. Document and enforce Linux-only support, or provide a supported identity/termination implementation. This review ran on Linux.
- Server death intentionally leaves a build running, and recovery preserves a live correctly identified CLI/UI process on Linux. The record stores only the script PID; killing that script alone outside the provided tree cancellation can leave converter descendants which recovery cannot identify. `ChildProcess` handles remain referenced because `unref()` is not called. The runner does not synchronously wait for a build before serving requests. The missed completion notification after restart is finding 6.
- Atomic rename protects readers from partial job JSON, and the real read/write test passes. Queue ties are deterministically broken by ID. A 100-iteration stress check of ten stale claimants did not reproduce a failure by chance; the controlled recovery interleaving in finding 3 did.
- Cancel and Retry focus moved to the affected LI in the browser. The observed live-region messages were one state announcement per action, not progress chatter. Progress uses a named native progress element. Polling clears its scheduled timer and visibility listener on unmount, and its stopped flag prevents rescheduling after an in-flight request. It does not abort that request or clear the separate 800 ms focus timeout, so a late response can still call router.refresh after navigation. I did not reproduce an ongoing polling leak or refresh loop.
- `/builds` with the gate off returned HTTP 200 with the not-found content, as documented; the API returned genuine 404s. This is a low-priority HTTP/UX discrepancy, not a bypass of the process-spawning gate. A request-time proxy check can supply the real 404. A proxy fix was added after this SHA.
- `git merge-tree` against `feat/ask-ollama-on-demand` at `03e39cc2c85d6bfeae1d325e7716d496937e9205` confirms an add/add conflict in `web/src/instrumentation.ts`. Retain one `register()`, put both imports/calls inside `if (process.env.NEXT_RUNTIME === "nodejs")`, invoke `startAskOllama()` independently, and condition only the build-runner start on `buildsEnabled()`. Do not carry the builds-off early return above Ollama startup; that would disable explicit production Ollama auto-start. Preserve Ollama's nonblocking startup and test both build flag values after resolving the conflict. Merge output is in `merge-tree.log`; no merge was performed.

Verification and test quality:

- Clean requested snapshot: production build, typecheck, and lint passed. Bun: 323 passed, 950 assertions. Python fast suite: 1,413 passed, one skipped. Quick page suite: 631 passed, six skipped, 43 xfailed. The full page suite was not run. A first fast-suite attempt in the exported snapshot could not discover the main git directory; rerunning with GIT_DIR and GIT_WORK_TREE set supplied the existing corpus/cache location and passed.
- The Python CLI tests include a real two-page conversion with and without `--progress-json`. The option adds JSON while preserving tab-separated start/ok output, and final rendering progress reaches its total. No conversion-contract or page-check regression was found. These tests do not exhaustively verify throttling across a long or concurrent conversion.
- Mutation tests ran only in a disposable copy, with the specified memory limit, 300-second timeout, and nice priority. Baseline store/API subset: 45 passed. Replacing exclusive claim creation with unconditional atomic replacement caused four store tests to fail. Forcing the gate on caused two API tests to fail. These checks demonstrate that the basic lock and gate assertions are real.
- Replacing `if (movedId === holderId)` with `if (true)` left all 30 store tests passing. The tests therefore do not exercise the stale-takeover safeguard they appear to cover. Add controlled interleaving cases for dispatch, enqueue publication, cleanup, cancellation handoff, and restart completion. Existing fake-process unit tests are useful, but the real script tests end before conversion and do not cover those boundaries.
- Production browser checks used ports 3497 and 3498, an exported source tree, temporary DATA_ROOTs, and harmless worker/converter fixtures. The shared preview snapshot timed out twice, so I used the repo's Playwright with `/usr/bin/chromium`. All temporary server and fixture processes were stopped by their owned PIDs. Ports 3000 and 11435 and PID 221965 were not used or signalled.

Merge recommendation: request changes. Fix findings 1–5 before merging because they break exclusion, cancellation, or process identity safety. Also fix restart-driven queue advancement and complete cache invalidation before relying on unattended builds. Resolve the instrumentation conflict without coupling the two feature gates, and verify the later production-serving changes separately. Passing suites do not cover the failing interleavings above.
