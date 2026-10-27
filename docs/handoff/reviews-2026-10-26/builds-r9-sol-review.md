# Independent re-review: builds UI r9

Reviewed `feat/builds-ui` at **`6fbaebeb785a35f656f5c4d4436896082e3085d0`**, against main
**`8b3bf70e953568beee0bfd1dbcc5b87028b902e2`**, in the specified worktree. Read the r8 review,
the r9 implementation response, `git log 5a5d9d7..6fbaebe`, the complete builds-library delta,
the client changes, merge resolutions, and installed Next 16.4.3 cache documentation/source.

- **UI and cache: approve, with the documented open-page recovery contract.** F1 is resolved for
  this opt-in local operator UI. The race still exists; it no longer leaves an otherwise functioning
  open page permanently stuck after publications settle.
- **Merge: approve.** F2 is resolved in the actual branch. Main is an ancestor, both resolutions
  are present, the merged tree builds, and Ask passes with builds enabled.
- **Backend storage/process safety: approve the delta since `5a5d9d7`.** There are no changes to
  the previously approved storage, locking, runner, process identity, cancellation, or publication
  writers. The server changes are cache coordination and report parsing, assessed below.

**No new blocking findings.** F3 is also resolved: the new test exercises the production callback,
and an independent one-line profile mutation makes it fail.

Evidence, full check logs, and runnable probes are in
[builds-r9-sol-evidence](builds-r9-sol-evidence/README.md). All builds and experiments used scratch
exports under `/tmp/reflow-r9-sol`; the branch was not edited.

## F1: recovery is demonstrated; the publication/render race is not eliminated

The old sequence remains possible: a render reads A, B publishes and is marked, then A's route
entry is saved after B's mark. Next compares marks to save times, so A is a fresh `HIT`. A plain
poll still remembers B and does nothing further. The fix adds a feedback path: after three poll
answers finding it behind, a page sends its rendered generation with its next poll. The server
renews the document's stale mark when the reported generation is below the publication and its
renewal interval permits it. The page continues to retry at poll boundaries.

This is materially different from adding refresh attempts. The report causes a new **server-side
tag invalidation**, which releases the fresh-but-old route entry. A later in-flight render can
overtake that mark as well; continued reports allow another mark. After publications settle and
the outstanding older renders finish, a later report can invalidate their saved entries. This
establishes eventual recovery under the stated operating conditions, without guessing a maximum
render duration. It does **not** establish immediate consistency or a fixed maximum healing time.
Successful polling, an enabled/visible page, working refreshes, and eventually completing renders
are part of that contract. Ten quick polls are followed by five-second polling, so 6.5 seconds is
a fixture measurement, not an upper bound for a large document or a failing server.

I reran the original r8 reviewer probe, remapped only to this scratch root, plus three runs of the
author's assertion-bearing crossing probe. These use real production Next, the real build script
and publication records, and a fixture converter that changes observable review/audit content.
A preload holds one manifest read after capturing its bytes; it does not alter the bytes or Next's
cache decisions.

- **Original reviewer probe:** publication 12 completed while the held render had read 9. Eight
  plain polls/loads after release all served stamp 9 and content `4 / audit 3`, while polls reported
  12. An actual new tab then converged to content `5 / audit 4`, stamp 12, with all refreshes 200
  and no full reload. The final job was `done`.
- **Three timed runs:** all **7 assertions passed in each run**. The pages healed in **5184,
  6330, and 6449 ms**. Each first received four or five old `HIT`s, then a `STALE` following its
  report, then the final generation. Every refresh was 200, there was no full reload, no further
  refresh during the six-second quiet check, and a subsequent plain HTML load carried the final
  stamp and content. The final generations were 6, 18, and 24 respectively.
- The model test in `api.test.ts` now includes the save-after-mark sequence. It demonstrates the
  fresh old entry surviving plain polls and then being replaced following the page's report.
  The full unit suite passes with that test. This model is useful, but the production runs are
  what validate the installed framework's behavior.

**The unwatched-document limit is real and acceptable here.** Polls from another page do not
automatically repair a stuck document they do not report. A program fetching HTML without this
feedback path can continue receiving the old page; ordinary cache aging, another publication/mark,
or a reporting page may eventually replace it. Opening the document in the product initiates
recovery, as the probes demonstrate. There is no guarantee that a completed build makes every
cached route current before its first subsequent response.

I do not require a background server repair mechanism for this explicitly opt-in, local operator
tool. The prior review explicitly allowed retrying invalidation when the rendered generation stays
behind, and accepted short, stamped staleness when an open page converges without losing state.
This implementation meets that qualification. `docs/builds.md` now discloses both the race and the
absence of active repair for unwatched documents. If the product later promises current HTML to
non-polling clients, or freshness before the first visit, this design will need a stronger server
cache strategy. This approval does not make either promise.

## Untrusted reports, amplification, and the three-second interval

Reviewed `view.ts:49–57`, `api.ts:53–70`, and `system.ts:78–125`. An independent route probe passed
**23 assertions**, including a burst of 40 report requests.

- Slugs must be in the server's document list. Unknown slugs, paths, `__proto__`, and `constructor`
  are dropped. Generations must be digit-only, nonnegative safe integers; signs, fractions,
  exponents, empty values, and overflow are rejected. Only the first 100 pairs are considered;
  duplicate slugs collapse to their minimum generation. This is a pair-processing cap, not a
  separate URL-byte limit.
- The reported generation is compared with the publication read from disk. An equal or forged
  future generation does nothing. Crucially, reports never become `asked` generations and never
  write publication records. My probe sent the maximum safe integer and then advanced the real
  publication: the new publication was still marked. Reports cannot forge a publication or
  suppress that later mark.
- A forged **lower** generation is effective: any allowed client can report `fw9:0` even if its
  page is current. After the interval, that can make the document stale again. A request can report
  many known published documents. This is intentional trust in a local operator, not proof that
  the client actually rendered those generations.
- Serialization, coalescing, and `markedAt` suppress repeated renewals for the same document in
  one process. In the independent probe, a 40-request burst renewed once; a request at 2999 ms
  did not renew, and one at 3000 ms did. New publications still mark immediately, as required.
  Arbitrary query variations create no persistent per-query state or new cache keys in the
  coordinator; responses remain `no-store`. A renewal triggers regeneration on subsequent page
  traffic, rather than launching conversions or rewriting build records.
- The existing request gate still runs before report handling: cross-site fetches receive 403,
  and builds-off requests receive 404. Requests without browser provenance headers remain allowed,
  as documented; these checks are not authentication. A permitted client can already enqueue real
  conversions, which are substantially more expensive than this cache invalidation path.

**The three-second limit is NOT enforced across processes.** `markedAt` is a closure-local Map,
not a shared record or lock. Two separate Bun processes in my probe, reading the same publication
file, each performed their initial mark and their own renewal. With N processes there can be N
renewals per document in a three-second interval, and restarting a process resets its memory.
The timestamps track mark requests in successful passes, not an externally verified minimum gap
between Next applying marks. This is a per-process renewal coalescer, not a global request or
resource rate limit.

That matches the architecture and the documentation's wording, **“this server last marked it”**:
each server has its own in-memory tag state and must invalidate its own cache. A shared limiter
alone could prevent one server from repairing its cache after another server had renewed. A global
abuse budget would need to preserve those independent invalidations. I do not make it a merge
requirement for the current local-only scope. Neither the code nor this review supports describing
the limit as one mark per document across all servers or treating it as public-server hardening.

## F2: the merge and startup isolation

`c98a302` has parents `5a5d9d7` and `8b3bf70`. The actual reviewed branch contains main; there is
no hypothetical resolver left to approve. A conflict-marker search of tracked `web/src` and
`web/scripts` returned no matches. The new product-source diff also passes `git diff --check`.

`instrumentation.ts` contains exactly one Node-runtime `register()`, with both dynamic imports
inside `NEXT_RUNTIME === "nodejs"`. It invokes `startAskOllama()` before importing/starting the
build runner, without awaiting either service's startup. Its SHA-256 is
`e6711f400b3de3d3ad2974770a2c5925d0a7430907730cb4f72b316f678686ed`, identical to the previously
approved resolution. Ollama's start is independent of `buildsEnabled()`.

The expected operational failures are isolated: the supervisor converts its asynchronous startup
failures to a result and logs them; the build runner installs its retry timer first and its initial
promise rejection is caught by `startBuildsRunner`. A build startup failure occurs after the
Ollama start has already been initiated. An Ollama startup failure does not reject the register
flow or gate the build runner.

I additionally exercised the real `register()` with controlled dependencies: **3 tests / 9
assertions passed** for Ollama startup failure with builds on, build-runner initial rejection with
Ollama already starting, and builds off with Ollama still starting. The tests replace supervisor
I/O and the runner object, so no network connection or Ollama spawn occurs. This verifies normal
startup error paths; the function does not separately catch an arbitrary module-import failure or
a newly introduced synchronous programming error in a start wrapper.

I reconstructed the prior merge-tree artifact, applied the preserved r8 reviewer patch, and compared
its Ask script byte for byte with the branch: **identical**. Scenario 1 retains main's
`askHeader(page)` presence and initially collapsed assertions. The scoped viewer status checks and
named additional regions remain in place. A fresh production build of the unmodified combined
export succeeded; **all 27 Ask e2e scenarios passed with builds on**, including its console and axe
checks. No unexpected console errors were reported.

## F3 and backend delta

`system.test.ts` calls `getBuilds().invalidatePublished()` using a temporary publication record.
The seam replaces only the function obtained by the production `revalidateDoc` callback, and asserts
`[["doc:fw9", "max"]]`. I reran it independently: **pass**. In the scratch export, replacing only
the production argument with `{ expire: 0 }` made that test fail with the expected argument diff;
restoring the file made it pass again. This closes F3. The documentation now accurately distinguishes
the argument guard from the production evidence about page state and focus.

The complete requested `git diff 5a5d9d7..6fbaebe -- web/src/lib/builds` changes only:

- `api.ts` and `view.ts`: parse and transmit reports, and decide when a page reports.
- `system.ts`: renew marks, merge reports across serialized passes, and expose the profile-test seam.
- `api.test.ts`, `view.test.ts`, and new `system.test.ts`: tests of those changes.

`record.ts`, `store.ts`, `lock.ts`, `proc.ts`, `runner.ts`, `build-docs.ts`, and `build-process.py`
have **no diff in this interval**. No backend change outside UI/cache coordination reopens the
previous storage/process approval. Existing earlier operational caveats retain their scope; this
round does not claim to fix them.

## Checks and limits

- Required `(ulimit -v 6000000; timeout 300 nice -n 19 bun test src)`:
  **470 pass, 0 fail**, 1751 assertions, 30 files, 53.13 seconds. No history-test recurrence.
- `bun run typecheck` and `bun run lint`: **exit 0 each** on the clean committed export.
  Their first scratch runs also scanned `web/r8`, which setup had populated with review harness
  copies after the production build. Those copies caused a harness-only `audit_s` typing error
  and CommonJS-preload lint errors. Moving that added directory out and rerunning both checks
  produced the clean results above; no product source or configuration was changed to get them.
- Fresh production builds of the real-document combined export and crossing fixture export:
  **exit 0 each**, with `NODE_OPTIONS=--max-old-space-size=4096` and `next build --webpack`.
  The combined export builds before harness copies are added and is the clean branch build.
- Original crossing repro recovered; three further timed runs passed 7/7 checks each.
- Ask e2e with builds enabled: **27/27**. This round did not repeat Ask with builds off or the full
  older browser matrix; the builds-off startup test above is not an Ask browser run.
- Extra independent input test: 1 pass / 23 assertions; startup-isolation tests: 3 pass / 9 assertions;
  two-process renewal probe; profile current/mutant/current checks as described above.
- Real PDF conversion, real model inference, Python tests, and page suites were not run. No Python
  implementation changed in this review delta. The crossing converter is a fixture, and its timings
  cannot establish a bound for real documents. A Next upgrade should rerun the production overlap.
- Servers used ports **3461 and 3467**, with the Ask harness's fake Ollama on **3475**. Ports 3000
  and 11434 were untouched. Servers ran in recorded process groups and were stopped by those IDs;
  no broad process-pattern kill was used. No listener remained on 3461–3475 at handoff.
- The reviewed branch remains clean at `6fbaebe`, main remains at `8b3bf70`, and existing r8 review
  files were preserved. Only this report and its evidence were added to main's working tree.

## Merge recommendation

**Merge `6fbaebe`.** F1 meets the documented local UI recovery contract, F2 is resolved and verified
in the actual combined tree, F3 is protected by a mutation-checked production-callback test, and
the backend storage/process delta remains approved. Preserve the per-process and open-page
qualifications. Run the repository's required final checks, including the once-on-main full page
suite, after merging; no full page suite was run on the branch.
