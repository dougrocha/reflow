# Builds UI, round 9: the three findings of the r8 review

Branch `feat/builds-ui`, worktree `/home/doug/.t3/worktrees/reflow/t3-274a9db0`. This answers
`builds-r8-sol-review.md` (on main) at `5a5d9d7`: F1 (a publication can overtake a render), F2 (the merge
resolution missed a conflict), F3 (no unit guard on the revalidation profile). The storage and process
delta since `5c2505b` was approved there and is unchanged here. **Nothing below has an independent
review yet.** I did not push, and did not touch main (the branch now contains it).

## Commits (after `5a5d9d7`)

| commit | what |
| --- | --- |
| `c98a302` | `chore: merge main into feat/builds-ui` (F2): two conflicts resolved |
| `a54a2d0` | `fix(builds)`: a page that stays behind reports it, and the document is marked again (F1) |
| `00092c8` | `test(builds)`: the production callback's profile guard (F3) |
| `3bbda37` | `test(builds)`: pin the number of poll answers before a page reports |
| `3ca28d7` | `fix(builds)`: poll quickly as soon as a page turns out to be behind (found while measuring F1) |
| docs, evidence, this report | `docs(builds)` / `test(builds)` commits after them |

## F1: a publication that overtakes a render

**Reproduced first**, with the review's mechanism on the unfixed merged branch (`c98a302`, a production
build of the fixture export): `harness/crossing-trace.cjs` holds one read of fw9's manifest after its
bytes were read, `harness/crossing-mark.ts` does what the review's script does (a build publishes A and
a poll marks it; a load starts the regeneration, which is held; a second build publishes B and a poll
marks it; the read is released). Result, `logs/crossing-mark-before.txt` (and an earlier identical run):
published 12, the page at 9, plain loads `9:4/3` four times, and a new tab after 30 s: still `4/3`,
27 refreshes, all `HIT` (14 at generation 9, 13 whose stamp the probe could not read), no reload.

**Cause**, as the review found: Next compares a mark with the time an entry was *saved*. The render
that read A saves after B's mark; the entry is fresh; the server has remembered B and marks nothing
more.

**Design**: the page says so, and the server marks again.

- A page that has been behind for three poll answers in a row (`STUCK_POLLS`, `Freshness.report()`)
  adds what it rendered to its next poll: `GET /api/builds?behind=fw9:3`.
- The server parses that as untrusted input (known slugs, whole numbers, at most 100 pairs, the lowest
  per slug) and marks a document again when a page reports a generation below the published one, no
  sooner than 3 s (`RENEW_AFTER_MS`) after this server last marked it, and not in the pass that marks it
  for a new publication. The mark is made after the save, so the stuck entry is stale: the next refresh
  is answered stale and starts the read, the one after is current. Reports of polls that share a pass
  are merged; a pass that fails marks nothing and remembers nothing, and the page reports again.
- The usual catch-up (the server's stale answer, then the browser's cached one, then the new data) is
  over before a third answer, so it never reports: every scenario of `browser-checks.ts` now asserts
  that no poll carried a report (52 of 52).

**Why not the alternatives**

- *Check the generation after the read, before it is cached* (the review's first suggestion): it
  closes the overlap inside `readDocument` only. The route is saved after the read returns (React
  render, serialization, HTML), and a publication and its mark can land in that interval too; nothing
  in user code runs after Next saves the route.
- *Tag by generation*: a mark on `doc:fw9:g` is still compared with the save time of the route.
- *`{ expire: 0 }` or a short `cacheLife`*: the first reloads the page (below); the second makes every
  page regenerate every few seconds on traffic with builds off too.
- *A second, timed mark per publication*: bounded by a guess of how long a render takes. The report is
  bounded only by renders finishing, and costs nothing when no page is behind.
- *More client refreshes*: the review's point, and the repro: 27 refreshes got 27 `HIT`s.

**Proof**

- Production, after (`logs/crossing-mark.txt`, `logs/crossing-mark-repeat.txt`): the same script, six
  runs on the fixed build: the tab shows the second build by itself in 6.5, 6.1, 6.4, 6.4, 5.2 and
  5.1 s: four or five refreshes answered `HIT` at the old generation, one `STALE` after the report's mark, one current;
  0 full page loads, every refresh 200, then no more refreshes; a plain load afterwards carries the
  second generation. 7 of 7 checks in each.
- Regression test (`api.test.ts`): a model of Next's rule (entries saved when a render ends, a mark makes
  stale every entry saved before it was applied, stale-while-revalidate, marks applied after the
  request) with the three-publication sequence of the repro. It shows the stuck state (five plain polls
  mark nothing and every load is the old page, fresh), the tab reporting `{ fw9: 2 }` after three
  answers, and the page current at generation 3 after the report. Five more tests cover the renewal
  rules (too soon, not behind, junk, shared pass, failed pass) and four in `view.test.ts` the report
  and its wire format.
- Guard mutations (`harness/guard-mutations.sh`): 12 of 12 break a named test, among them "a report
  never marks again" (the pre-fix behaviour: four tests fail, including the crossing model) and "a report
  ignores `RENEW_AFTER_MS`".

**A side finding, fixed (`3ca28d7`).** The tab opened on a stuck page healed in about 10 s in most runs
and in 5 s in the others. The timeline showed why: the first poll is made at once, the document's
generations hydrate ~300 ms later, so the page chose the idle pace (5 s) before it knew it was behind.
It now brings the next poll forward to the quick pace once it is behind. Heal times of the new tab on
a stuck page: 5.1 to 6.5 s. The new tab on a document first converted (r5 F4) went from 6.1 s to 2.1 s.

**What the docs now say** (`docs/builds.md`, "After a build"): the unconditional healing sentence is
gone. A page that is behind heals while it is open, as long as renders finish; a document no page has
open stays as it is until one does; a program that loads the HTML without polling with reports is not
repaired; the windows of old content are listed with their measurements.

## F2: the merge

I merged main into the branch in the worktree (`git merge main`, main `8b3bf70`, 78 commits) instead of
describing a resolver. Two conflicts, as the review said, both resolved in `c98a302`:

- `web/src/instrumentation.ts`: one Node-runtime `register()`; `startAskOllama()` (its own gate,
  independent of `buildsEnabled()`), then `startBuildsRunner()` (returns at once when builds are off);
  neither awaited, both imports inside the `NEXT_RUNTIME === "nodejs"` check. sha256 `e6711f40…`, the
  file approved in r5 and r8.
- `web/scripts/ask-e2e.ts`: scenario 1 keeps main's `askHeader(page)` presence and collapsed assertions
  with the branch's scoped status label; scenario 22 (main's, merged automatically) counts the
  viewer's own region and requires any other to be named. Byte-identical to the file made by applying
  the review's `resolved-ask-e2e.patch` to its merge-tree artifact.
- The two untracked copies of the r7 review and evidence in the worktree were identical to main's
  committed ones (`diff -r`); I set them aside in `/tmp/r8-backup-r7` and they returned as tracked files.

`harness/setup.sh` no longer resolves anything: it exports the branch commit and fails on a conflict
marker. `builds-r8-evidence/merge-resolution.md` is rewritten as the record of this merge.

**Checks on the merged branch** (all after the F1 and F3 changes; exports are of commits):

| check | result |
| --- | --- |
| `(ulimit -v 6000000; timeout 300 nice -n 19 bun test src)` | 470 pass, 0 fail, 30 files |
| `bun run typecheck`, `bun run lint` | exit 0, exit 0 |
| production builds, `NODE_OPTIONS=--max-old-space-size=4096` | `next build --webpack` of the fixture export (`builds`, built four times as the code changed), the branch export (`combined`) and the `{ expire: 0 }` control (`ctl0`): exit 0 each. Route table = main's plus the builds routes and the proxy. Not run in the worktree. |
| Ask e2e, builds off and on (scenario 1 and 22 as resolved) | 27 of 27 each |
| `browser-checks.ts` (pristine export) | 52 of 52 |
| `race-fifo.ts` / `race-natural.ts` | 6 of 6; 320 loads, 0 new generation with old content, 301 old/old, 19 new/new, poll median 21 ms, max 34 |
| `convergence.ts` | 70 of 70: second load, 110 to 170 ms, 0 regressions |
| `after-done.ts` | 15 of 15: the poll that said done said the final generation; the first load (32 to 33 ms) old, the rest final |
| `gate-browser.ts`, `hydration-check.ts` | 22 of 22; 40 loads on and off, 0 doubled toolbars, 0 console errors |
| `static-check.sh`, `js-bytes.sh` | `Cache-Control` equal to main's on every page, on and off; route classes as main; gzip HTML +0.7% to +1.8%; client JS +9.2 to +14.5 KB raw (+3.6 to +5.7 KB gzip); provider chunk 8.6 KB raw, 3.6 KB gzip |
| controls (`controls.sh`, rebuilt on the merged tree) | `{ expire: 0 }`: first refresh 404, page loaded again, focus on `BODY`, 3 of 3; `"max"`: 3 refreshes all 200, no reload, focus kept, 3 of 3 |

## F3: the profile guard

`system.ts` reaches Next through a seam (`setRevalidateTagForTests`), so a test sees the arguments of the
real production callback. `system.test.ts` builds the server's own objects with `getBuilds()` from a
temporary data root, publishes one generation, calls `invalidatePublished()` and asserts the recorder
got `[["doc:fw9", "max"]]`. No Next server and no mock of `next/cache` (docs-data.test.ts already mocks that module with
`mock.module`; this test leaves the module alone). Mutation M11 (`"max"` to `{ expire: 0 }`) fails
it. The false sentence in `docs/builds.md` ("No unit test can see the profile") is replaced by what the
test and the production runs each show.

## Open items and what I did not do

- **No independent re-review.** The review asked to "independently recheck" F1.
- **Not pushed, not merged into main.** The merge of main into the branch is in the branch only.
  Final main checks and the once-on-main full page suite are for after an approved merge. No Python
  changed on this branch in r8 or r9 beyond what main brought; I ran no Python or page suite.
- **The fix relies on Next 16.4.3's rule** (a mark is compared with an entry's save time). A Next
  upgrade should rerun `harness/crossing-mark.ts`; `system.test.ts` and the model test cannot see the rule.
- **Thresholds are measured, not derived**: `STUCK_POLLS` = 3 (the usual path ends before it) and
  `RENEW_AFTER_MS` = 3 s (a render of the fixture takes ~0.1 s; a large document takes longer, and a
  render that still overtakes a report's mark is reported again 3 s later).
- **A report is trusted input within the builds gate**: any client of a server with builds on can make
  it mark a document stale at most every 3 s per document, as it can already queue builds. Not for a
  server the public can reach, as before.
- **Healing needs an open page**: nothing repairs a stuck entry while no page is open, and a program
  that loads the HTML without polling with reports is not repaired.
- **Still a fixture converter**: the review/audit content and the ~0.1 s render are not real documents'.
- **`store.test.ts:155`**: the review explains my unsaved first-run failure as deadline sensitivity
  (an artificial 0.46 s Python start delay fails it at Bun's 5 s budget; it passes with `--timeout
  20000`). I kept no output of that failure and did not change the test. This round's full runs were
  clean (470 pass); I saw no recurrence.
- **Ask e2e screenshots** (under `/tmp/r8-ui/ask-*`) are not committed.
- **Control and crossing runs use a scratch probe**: `crossing-trace.cjs` (one held read) and the
  stall in the builds export's `api.ts` are never in product code.

## Processes

Ports 3447 to 3453 (builds, control, static and Ask servers) and 3459 (the Ask harness's fake Ollama);
never 3000 or 11434. Every server was started in its own process group by `serve.sh` or `ask-e2e.sh`
with the group recorded and was stopped by that group (`serve.sh stop` refuses a group with a member
whose directory is outside `/tmp/r8-ui`). I used no `pkill`, `pgrep -f` or any other pattern to stop
anything. No server is running at the end.

## Rerunning

```
cd docs/handoff/reviews-2026-10-26/builds-r8-evidence/harness
git -C ../../../../.. status --short    # commit first: the exports are of BRANCH (default feat/builds-ui), not the working tree
NODE_OPTIONS=--max-old-space-size=4096 bash setup.sh main combined ctl0 builds   # exports under /tmp/r8-ui
# crossing: b1 = bash serve.sh start b1 /tmp/r8-ui/builds 3447 REFLOW_BUILDS=1 REFLOW_DATA_ROOT=/tmp/r8-ui/data \
#   R8_STALL_FIFO=/tmp/r8-ui/stall.fifo NODE_OPTIONS=--require=/tmp/r8-ui/builds/web/r8/crossing-trace.cjs
#   (cd /tmp/r8-ui/builds/web/r8 && bun crossing-mark.ts)
# the rest as in builds-r8-implementation.md (browser-checks first: F4 needs resnet unconverted)
bash guard-mutations.sh; bash controls.sh <log dir>; bash ask-e2e.sh off 3452 3459; bash ask-e2e.sh on 3453 3459
```
