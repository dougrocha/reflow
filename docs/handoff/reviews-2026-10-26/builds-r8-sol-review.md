# Independent review: builds UI r8

Reviewed `feat/builds-ui` at **`5a5d9d72ea6575e86b106ae1ec1bd407dbc513c6`**, against main
**`8b3bf70`**. Read the repository instructions, `docs/builds.md`, the r5 UI and r7 safety
reviews, the r8 implementation/evidence, and main's October 26 checkpoint. No branch edits,
commits, merges, pushes, or nested agents. Product experiments ran in scratch exports.

**UI and cache: request changes.** The stamped reads fix the original new-generation/old-content
pairing, and the static-page and live-region changes work. A different cache race still leaves a
page behind after a completed build (F1). The proposed merge recipe does not build at this head
(F2). Add the inexpensive production-profile unit guard (F3).

**Backend storage/process safety: approve the delta from `5c2505b`.** The `record.ts`/`store.ts`
extraction preserves the old read and write semantics. No new process-safety or persistent
lost-update bug was found. This is a domain approval, not approval of all server-side behavior:
the server's cache-coordination race in `system.ts` is F1 and blocks the UI/cache scope.

Evidence and runnable new probes are in [builds-r8-sol-evidence](builds-r8-sol-evidence/README.md).

## Findings, by severity

### F1 — P2, blocking: a render that finishes after a later mark can make old content a fresh cache HIT

**Location:** `web/src/lib/builds/system.ts:63–70` (remember each generation after asking for its
mark), with `readDocument` and Next's full-route cache. `docs/builds.md:274–310` overstates the
resulting convergence guarantee.

A page can carry the correct **old** stamp and nevertheless fail to heal. A render starts reading
publication A. Publication B finishes and its poll marks the tag stale. The render of A then
finishes and Next stores that full-route result *after* B's mark. Next considers this route entry
fresh. The coordinator has remembered B and never marks it again; retries keep receiving the A
page as a `HIT`. The stamp detects the problem but does not repair the server cache.

**Evidence:** [crossing-mark.txt](builds-r8-sol-evidence/logs/crossing-mark.txt),
[crossing-server.txt](builds-r8-sol-evidence/logs/crossing-server.txt), and
[crossing-cache-trace.json](builds-r8-sol-evidence/logs/crossing-cache-trace.json).

- First build: generation **154**, content **10 review items / audit 51**.
- Hold one `readDocument` manifest read after capturing its old bytes. Its generation was already
  read; the companion review/audit reads also returned the first build's files.
- Second build completes: generation **157**, files **11 items / audit 52**. The poll reports 157.
- The final mark is applied at epoch ms **1793069023573–3574**. Release the earlier read. Next saves
  its full-route entry at **1793069023722**, after the mark.
- Eight subsequent HTML loads, each preceded by a poll, all return generation **154**, content
  **10 / 51**. A new browser tab still shows **10 / 51** after **18 seconds and 12 refreshes**;
  every refresh is **200 / HIT / generation 154**, every poll reports **157**, and the latest job is
  `done`. There is no reload. This is not the usual two stale responses followed by convergence.

The cached readers and cache decisions were unmodified. A reviewer-only Node preload delayed
one filesystem read in the scratch server; the real build script, publication bookkeeping,
route handler, Next cache, and browser ran normally. The fixture converter changed observable
review/audit content. This widens a normal render/publication overlap rather than inventing a
new publication order.

There was also a natural instance before this delayed probe: in my
[expire-control.txt](builds-r8-sol-evidence/logs/expire-control.txt), the `"max"` run's `refresh
first` poll reports generation 2, but all the following RSC answers become `HIT gen=1`. The next
publication, generation 3, makes it converge. The author's corresponding run happened to finish
its first regeneration before that overlap.

**Why:** installed Next 16.4.3's
`next/dist/server/lib/incremental-cache/file-system-cache.js:398` stamps a saved full-route entry
with `Date.now()`. `incremental-cache/index.js:440–464` compares tag marks with that entry's
`lastModified`, not the publication generation of its content. The generation-154 read began
before the final mark, but the enclosing route was stored afterwards. `asked` then suppresses
further marks for 157. Ordinary polling and `router.refresh()` do not bypass that fresh route
entry. Another mark/restart or ordinary cache aging can release it; reading the files again is
not sufficient on its own.

**Repro:** the complete commands are in the evidence README. In a clean scratch fixture export,
start port 3461 with `NODE_OPTIONS=--require=<evidence>/probes/trace.cjs`, then run
`web/r8/crossing-mark.ts`. It performs both builds, gates the read, observes `done` and the final
publication, releases the read, and records loads plus the open tab. Stop the recorded server
group afterwards. Fresh runs use different generation numbers.

**Required:** make cache invalidation survive a publication overtaking an in-flight render, and
add this overlap to the production-server regression checks. A generation-aware cache strategy or
an explicit retry of invalidation when a rendered generation remains behind are possible directions;
merely increasing the number of client refreshes is insufficient. Keep the old/new stamp coupling.
Correct the unconditional healing/short-window language after the chosen behavior is verified.

### F2 — P2, blocking: the proposed merge resolution misses a real conflict at the reviewed head

**Location:** `builds-r8-evidence/merge-resolution.md:3–6`, and its `harness/setup.sh:45–75`.

`git merge-tree --write-tree 8b3bf70 5a5d9d7` produces tree
`8a39afdce779f51c20656f137e47ce2421b6ac8f` with **two** conflicts:

- add/add in `web/src/instrumentation.ts`;
- content in `web/scripts/ask-e2e.ts`, scenario **1**.

The r8 label edit `1f213d0` overlaps main's new Ask section assertions. The author's resolver
handles instrumentation and scenario 22, then only checks that `statusRegions` exists. It leaves
scenario 1's conflict markers in place.

**Evidence/repro:** [merge-tree.txt](builds-r8-sol-evidence/logs/merge-tree.txt), and the first fresh
build's [setup-builds.txt](builds-r8-sol-evidence/logs/setup-builds.txt). Export that tree, apply
exactly the proposed resolver, and run the production build with the required Node heap setting.
TypeScript fails with **TS1185** at `scripts/ask-e2e.ts:305,309,312,315`.

**Required resolution:** keep main's `askHeader(page)` presence/collapsed assertions and the
branch's scoped status-check label:

```ts
check((await page.locator(STATUS).count()) === 1,
  "the viewer has exactly one polite status region of its own");
check((await askHeader(page).count()) === 1,
  "the Ask section's header is present (askReady)");
check(!(await expanded(askHeader(page))), "the Ask section starts collapsed");
```

The proposed **instrumentation resolution is correct**: exactly one `register()`, both imports
inside `NEXT_RUNTIME === "nodejs"`, unconditional `startAskOllama()` before the independently gated,
non-blocking `startBuildsRunner()`. Its SHA-256 matches the proposed
`e6711f400b3de3d3ad2974770a2c5925d0a7430907730cb4f72b316f678686ed`.
Ollama startup does not depend on `buildsEnabled()`.

The proposed **scenario-22 change is correct** too. It checks that the viewer has exactly one
unhidden own status region and that other regions are named. Apply it along with the additional
scenario-1 resolution. My scratch result builds and passes all **27 Ask scenarios with builds on
and all 27 with builds off**. The full patch against the merge artifact is preserved as
[resolved-ask-e2e.patch](builds-r8-sol-evidence/probes/resolved-ask-e2e.patch).

Update the merge recipe/evidence to describe the actual head and reject any remaining conflict
markers. The older successful combined build is not proof that the documented recipe builds this
commit.

### F3 — P2, required regression guard: the production revalidation profile is still untested by units

**Location:** `web/src/lib/builds/system.ts:42–44`, the API tests' injected `revalidate` callbacks,
and `docs/builds.md:271–272`.

The production choice of `"max"` protects against a measured loss of page state and focus. Existing
unit tests replace the callback before it reaches `revalidateTag`; they therefore do not protect
that choice. The documentation's “No unit test can see the profile” is false. A unit cannot prove
Next's HTTP behavior, but it can assert the argument passed to Next.

**Evidence/repro:** [profile-guard.test.ts](builds-r8-sol-evidence/probes/profile-guard.test.ts)
spies on `next/cache.revalidateTag`, seeds one publication, and calls the real
`getBuilds().invalidatePublished()` path. It asserts `[["doc:fw9", "max"]]`.
[Current source passes](builds-r8-sol-evidence/logs/profile-current.txt);
[changing only the production argument to `{ expire: 0 }` fails](builds-r8-sol-evidence/logs/profile-mutant.txt).
No Next server, cache implementation mock, or production build is needed for that assertion.
The existing three r8 unit files still pass **45/45** with that same one-line production mutation
([existing-tests-profile-mutant.txt](builds-r8-sol-evidence/logs/existing-tests-profile-mutant.txt)).

**Required:** add an isolated equivalent unit guard, keeping the production-server control for the
actual 404/reload behavior, and correct the documentation. Given that the previous revision
had this exact profile mistake and the guard is small, I would not waive it before merge.

## UI/cache checks and the three-refresh explanation

**The original stamp/content defect is fixed.** `readDocument` and `readPage` read the publication
stamp first, then uncached files, and cache the result as one entry. They do not stamp nested older
cache entries. Pages render those actual stamps, including generation 0 for the unconverted shell;
the inspector uses the lowest stamp of its document and page reads. The API no longer pretends
that asking Next to mark a tag stale proves that mark has already been applied.

Checks of that invariant passed:

- Deterministic held-handler window: **6/6**; the old content carries the old stamp, then converges.
- Natural timing: **320 loads**, **0** new-stamp/old-content pairs and **0** unexplained results.
  298 were old/old and 22 new/new; poll median 20 ms, max 30 ms.
- Five actual queued fixture builds: every `done` poll reports the final generation. Each has one
  subsequent old load, then the final generation after **32–34 ms**, without regression.
- Convergence after one build and after three unobserved builds, on `/`, `/review`, `/docs/fw9`,
  `/view/fw9`, `/inspect/fw9`: all pass. These tests let one revalidation finish before advancing;
  they do not cover F1's overlap.
- Browser recovery/window/Back/two-server checks: **44/44**. F4's build-time unconverted shell
  heals under ordinary timing. `/about` causes no publication-driven refresh. Current pages keep
  focus and do not refresh repeatedly. The old baseline header is gone, closing r5 F5.

**The control-run reasoning supports `"max"`, with a version-specific qualification.** Fresh builds
of the merged tree differing in that production argument reproduce **3/3 reloads** for
`{ expire: 0 }` (404/empty first RSC answer, lost page identity, focus on `BODY`) and **0/3** for
`"max"` (all refreshes 200, same page and focused PDF link). Next's installed documentation promises
a blocking miss for `{ expire: 0 }`; the 404 is this app/framework combination's observed behavior,
not the general API contract. Do not revert the profile as a shortcut around F1.

**Yes, the second ordinary refresh is stale, and the browser HTTP cache explains it.**
[http-cache-refresh.txt](builds-r8-sol-evidence/logs/http-cache-refresh.txt) compares two fresh
Chromium contexts on the same production build:

- Normal HTTP cache: `STALE/gen 1`, `STALE/gen 1`, `HIT/gen 2`. CDP explicitly reports the second
  stale response as **`fromDiskCache: true`**. Its background network refresh gets the newer server
  result. The next router refresh consumes that updated browser entry.
- CDP `Network.setCacheDisabled`: `STALE/gen 2`, then `HIT/gen 3`, **two refreshes**, neither from
  disk cache.

The RSC answer inherits `s-maxage=900, stale-while-revalidate=31535100`; Next's server SWR supplies
one old answer, and Chromium's HTTP SWR can supply another while rechecking the same RSC URL.
The second stale answer is not evidence that reading the fixture takes a second. This explains the
author's three-refresh observation; it does not explain away F1's repeated server `HIT`s.

**Short, self-healing staleness is acceptable for this opt-in local operator interface** when the
page retains its old stamp and subsequently converges without losing state. The normal window
and polling cadence are disclosed. F1 makes the current implementation fail that qualification:
staleness can persist beyond the completed read, so the docs' healing guarantee is not currently
honest. The ordinary timing measurements are otherwise accurately reported as fixture measurements.

**Builds off stays static/cacheable, matching main.** Independent exports of main and the merged
head show `/`, `/about`, `/review`, and the listed document pages as `○`; viewer/inspector remain
`◐`, as on main. The same branch build served on/off returns main's cache headers:
`/about` has `s-maxage=31536000`, list/review/doc pages have
`s-maxage=900, stale-while-revalidate=31535100`, and viewer/inspector have private/no-store headers.
The gate browser check passes **22/22**: off makes one enabled probe per load, no job polls,
controls, build link, named live region, or controls-code fetch. On probes then polls and renders
the expected controls. Gate-off pages/API routes return the documented 404s. The docs now
acknowledge the inert provider/stamp payload and client/probe cost.

**Live regions are properly scoped.** The enabled provider has its own named “Build status” region;
the viewer retains its own status region. With builds off the provider contributes none. The
scoped Ask assertions preserve viewer-specific checking and require names for the others; they do
not simply remove the assertion. Both resolved merged Ask runs pass 27/27, with no unexpected
console error and zero violations in their axe checks.

## Focused backend audit since `5c2505b`

Reviewed the complete requested `git diff 5c2505b..5a5d9d7 -- web/src/lib/builds`, plus changed
server readers, routes and their call sites.

- **`record.ts`:** adds `readPublications(dir)` only. Same path, `readFile(..., "utf8")`, JSON parse,
  `parsePublications`, and `{}` fallback as the old store method. It changes no parser, atomic
  writer, pruning rule, cancellation file, process identity, or state transition.
- **`store.ts`:** imports that helper and delegates `publications()` to it. `changePublication`
  still reads/modifies/writes under the existing transaction at every writer/recovery call site.
  Lock-free readers see a whole old or new file through rename; moving the read does not create an
  unprotected write or a second publication owner.
- **`system.ts`:** serialized passes, shared waiting pass, per-server `asked`, mark-all-before-
  remember, and restart/deletion handling reviewed. Exceptions retry rather than remembering a
  partial set. There is no persistent-record lost update here. Its assumption that one mark per
  generation suffices for the full-route cache is the UI/cache race in **F1**.
- **`api.ts` / new enabled route:** snapshot and built times move before invalidation, leaving no
  awaited fallible work after the marks in production. This improves deferred-mark error handling.
  `published` means publication state, not cache acknowledgement. The enabled probe reads the gate
  without constructing the store/runner. Enqueue/cancel/retry authorization and process behavior
  are unchanged.
- **Deleted `acknowledged.ts`, `proxy.ts`:** the page header and its trust problem disappear.
  The proxy now performs route/gate checks only; document static files do not match it.
- **`docs-data.ts`, `documents.ts`, source route, page callers:** all previous cached data accesses
  were followed to the two stamped readers. No new process or record mutation is introduced.
  The source route now takes the sidecar from `readPage`; it retains its request validation and
  unknown-document handling. The new FIFO unit checks validate stamp-before-file ordering.
- **Unchanged:** `build-docs.ts`, `build-process.py`, `lock.ts`, `proc.ts`, and `runner.ts` have no
  changes in this interval. The r7 approval and its pre-existing Ctrl-C/helper-startup caveat
  remain applicable; this review does not silently claim that older caveat was fixed.

### The `store.test.ts:155` flake

I found **no storage race explaining it**. That assertion follows serial, awaited enqueue/finish
transactions in a fresh test directory. The changed helper is not involved in that history test;
`prune`, `snapshot`, and the test are unchanged since the approved baseline.

The combined 456-test suite passed, with the history test taking 312 ms. **25** additional isolated
history runs passed. A controlled PATH wrapper delaying each Python helper start by **460 ms**
then made the unmodified test fail at Bun's default **5000 ms deadline**; Bun reported a dangling
process. Giving the exact same delayed test `--timeout 20000` passed in **5319 ms**, with the
expected `d4,d3` history. See [history-repeat.txt](builds-r8-sol-evidence/logs/history-repeat.txt),
[history-delayed-default.txt](builds-r8-sol-evidence/logs/history-delayed-default.txt), and
[history-delayed-budget.txt](builds-r8-sol-evidence/logs/history-delayed-budget.txt).

This establishes deadline sensitivity, not the cause of the author's unsaved “2 fails and 1
error.” Without its assertion values and timeout/error output, neither “real race” nor “harmless
flake” is proved. Retain full output on recurrence and give process-heavy unit scenarios a measured
budget if it was a timeout. I do not block the unchanged storage implementation on that missing
historical log.

## Validation and limits

- Fresh successful production builds: fixture merged export, real-document merged export,
  `{ expire: 0 }` control, and main baseline, all with the requested 4096 MiB Node heap setting.
  The initial failure of the uncorrected documented merge is retained as F2 evidence.
- Combined unit suite: **456 pass / 0 fail**, 1677 assertions, 29 files.
- Production-profile unit probe: current passes; one-line profile mutant fails.
- Web typecheck and lint: **both exit 0**, in the scratch merged export.
- Real Chromium: cache/window/Back/two-server 44/44, gate 22/22, Ask 27/27 on and 27/27 off;
  ordinary controls and new crossing-render/HTTP-cache probes described above.
- Bun tests used the required `ulimit`, timeout and nice wrapper. Heavy commands ran one at a time.
- No real PDF conversion, model call, Python suite, or page suite. The converter was a fixture;
  no full page suite was run on the branch. The final once-on-main combined verification remains
  required after an approved merge.
- The proposed Ollama startup resolution was checked against main and built; live Ollama startup
  was not repeated here. Servers disabled startup and pointed at a closed port; Ask used its own
  deterministic fake on 3475. Ports 3000 and 11434 were untouched.
- Branch HEAD and its original untracked r7 report/evidence were preserved. Only this report and
  its evidence were added to main. All servers were started in recorded process groups and are
  stopped before handoff; no broad process-pattern kill was used.

## Merge recommendation

**Do not merge `5a5d9d7` yet.** Fix and independently recheck the render/publication overlap (F1),
update and verify the actual merge resolution (F2), and add the production-profile unit guard with
honest documentation (F3). The storage/process delta is approved; UI/cache approval remains withheld.
