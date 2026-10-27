# Builds r5: UI, cache publication, gating and integration review

Independent read-only review of `feat/builds-ui` at `2ccbda17fb9760500ff548c638407e52d7082116`,
merged with main at `2bdf7ddf33257284b15ab3bd20a87996003b4b51` (viewer, scan, Ollama and azblue
merged). Scope: the browser UI, cache publication and the client refresh, the builds gate, and
integration with main. Backend process chaos (locks, helpers, signals, recovery) belongs to the other
r5 reviewer (`builds-r5-safety-review.md`) and is not repeated here.

This report is uncommitted. The branch moved during the review, to
`5c2505ba8478bd79b7083fabc7304f1cb591cd4f` (`9628190` adds the safety review, and `5c2505b` changes
`build-docs.ts` startup stops, `BuildStore.needsTransaction`, two tests and `docs/builds.md`).
Neither commit touches a file this report's findings rest on (`proxy.ts`, `lib/builds/api.ts`,
`system.ts`, `acknowledged.ts`, `components/builds/*`, `app/layout.tsx`, `instrumentation.ts`).
Everything below was run against `2ccbda1`. The later commits were read, not run.

## Verdict for UI + integration: request changes

Must fix before merge:

1. **F1**: a page can be told it is current while it shows content from before the expiry, and then
   never refreshes. This is a narrower form of the stale-content symptom from the original review's
   cases 4 and 8. It repro'd deterministically, in a real browser, and with natural timing.
2. **F3**: with builds on (the dev default), every page has a second polite status region, and
   main's own Ask browser harness fails 2 of its 27 scenarios on the merged tree.
3. **F2, docs at least**: with builds off, every page is no longer static (`○` → `◐`, `Cache-Control:
   private, no-store`, the flight payload sent twice). The docs and code comments say the off pages
   are the static pages with nothing of the builds in them, which is false. Correct the claims at a
   minimum. Restoring static pages when builds are off is the owner's call, and I recommend it.

F4 (P3) shares a remedy with F1 and should be checked when F1 is fixed. F5 and F6 are small.

I approve the rest of my scope, with the evidence below:

- **Gate off:** real 404s, no widgets, no polling, and Ask is unaffected.
- **Startup:** with the build lock held, neither Ollama nor the server is blocked.
- **Merge resolution:** the merged `register()` given in this report.
- **Client refresh UX:** mount, focus, Back, initial poll errors, the delayed audit and cancel after
  publication.
- **Publication with an audit:** done as several writes, in order.
- **Per-process acknowledgement:** with two servers sharing one data root.
- **Generation 0:** a crash during the first publication.

## How it was checked

- The merged tree was built with `git merge-tree --write-tree 2bdf7dd 2ccbda1`, which gives tree
  `4e94df091d4b53bd4e5e1b7bed6ad6265b8a0514`. There was one add/add conflict, in
  `web/src/instrumentation.ts`. `src/reflow/cli.py` and `web/next.config.ts` merged automatically.
  The merged `src/` differs from main only in `cli.py` (`--progress-json`).
- The tree was exported to `/tmp/r5-ui-review/combined`, outside the worktree, with main's
  `node_modules` symlinked, and run there with `next build` / `next start`. I ran no Next build or
  typegen in the branch worktree, and changed nothing in main or the branch.
- **Main baseline:** an export of main built the same way.
- **On server:** port 3553, `REFLOW_BUILDS=1`.
- **Off server:** port 3554, `REFLOW_BUILDS=0`, a copy of the same build (same `BUILD_ID`
  `IP1KCSjQhMYr-5bZOv0B3`, same chunk names), so on and off differ only in the runtime flag.
- **Ollama:** every server ran with `OLLAMA_HOST=127.0.0.1:9 REFLOW_ASK_OLLAMA=off`, except the
  startup check. That check ran in a private network namespace with a fake `ollama`.
- **Converter:** the converter and audit were a fixture (Appendix C) on `.venv/bin/reflow` of the
  export. It takes a set time to convert and to audit, then exits, hangs or fails. Each conversion
  drops one more review item, and each audit writes "R5 fixture audit N". The page content
  therefore shows which publication a render came from.
- **Browser:** system Chromium driven by Playwright, headless. Every DOM claim below was read from the
  served page (`#issues` item count, `#audit` innerText, `document.activeElement`). I counted RSC
  requests to show that the page refreshed and that the refresh landed, not that
  `router.refresh` was called.

## Findings

### F1 (P2): the acknowledgement is recorded before Next applies the tag expiry

`GET /api/builds` → `listBuilds` (`web/src/lib/builds/api.ts:52`) awaits `b.invalidatePublished()`.
For each new generation, that function does `await opts.revalidate(slug)` and then
`acked.set(slug, generation)` (`web/src/lib/builds/system.ts:59-62`, "Expire first, then
acknowledge"). However, `revalidateDoc` is `revalidateTag(\`doc:${slug}\`, { expire: 0 })`
(`system.ts:38-39`), and in a route handler that call only pushes onto
`workStore.pendingRevalidatedTags`
(`next/dist/server/web/spec-extension/revalidate.js:166`). The expiry is applied after the handler
returns: `finalizeResponse` → `resolvePendingRevalidations` → `executeRevalidates`
(`next/dist/server/route-modules/app-route/module.js:225-233, 274`). The awaited promise resolves
at once, and the expiry has not happened.

The process-wide `acked` map therefore holds the new generation for as long as the rest of the
handler runs: `store.snapshot()` (which reads every job file) and `builtTimes()`. During that window,
any page request gets two things:

- the proxy's baseline header (`web/src/proxy.ts:45`), and with it the `BuildsSwitch` island's
  `published`, both naming the new generation;
- content from the cache entry that has not expired yet.

Its first poll then reports the same generation, so `published` never changes and the page never
refreshes. It shows outdated content with no indication, until another publication of that document
or a reload. The comment at `api.ts:49-51` ("all of it before this answer … the refresh always renders
after the expiry"), the "Expire first" comment, and `docs/builds.md:236` ("expired before the page's
content was looked up") describe the intended order, not the one that happens.

How to trigger it:

- a full page load (new tab, reload, or an outside link), or
- a refresh that another pass triggered,

landing while any poll on that server sits between `acked.set` and `finalizeResponse`. With several
tabs polling every 1 to 5 s, that window recurs whenever a publication is found.

Repros, all on the merged build, port 3553:

- **Deterministic (Appendix A, `race-fifo.sh`).** A CLI build publishes fw9 generation 6 with nobody
  polling. A FIFO named like a job file stalls `listJobs` inside the poll, after
  `invalidatePublished` has returned. A page load during the stall returns
  `items=11 audit=1 baseline={"fw9":6}`: the new generation with the old content. After the FIFO is
  released and the poll answers, a load returns `items=10 audit=2`. Recorded output:

  ```
  1. server acked (poll)      : {'fw9': 3}  page: items=11 audit=1 baseline=published":{"fw9":3}
  2. CLI build done, exit=0   : publications.json={"fw9":{"generation":6,...,"publishing":null}}
  3. page before any poll     : items=11 audit=1 baseline=published":{"fw9":3}   (expected)
  4. poll in flight (stalled after invalidatePublished); a second page load now: items=11 audit=1 baseline=published":{"fw9":6}
  5. poll answered 200: published={'fw9': 6}
  6. page after the poll      : items=10 audit=2 baseline=published":{"fw9":6}
  ```

- **Real browser (Appendix B, `browser-race.ts`).** A tab opened during the stalled poll showed
  10 items and audit 2. Twelve seconds later it still showed 10 / audit 2: 0 refreshes, while its
  3 polls all returned `{"fw9":9}`. A fresh tab at that moment showed 9 items and audit 3.
- **Natural timing, no FIFO (Appendix A, `race-natural.ts`).**
  - Setup: 20 trials. Each made one unpolled CLI publication, then one poll plus 14 page loads at
    0–30 ms offsets.
  - Stuck loads (new baseline, old content): 72 of 280. They came from 7 of the 9 trials in which the
    content changed. From trial 9 on, the fixture had dropped every review item, so a change could
    not be detected.
  - Stuck loads per trial: 4, 10, 0, 14, 14, 14, 0, 2, 14.
  - Poll time: median 68 ms, maximum 177 ms, on a small record.
  - The window grows with the number of job records, because `listJobs` reads every one.
- **Not seen in ordinary use.** A realistic run (the list plus two document tabs open through 8
  builds) ended correct every time. The bug needs a load to land in the window, so a passing manual
  test does not show the race is gone.

The guarding test `api.test.ts:294` ("a poll never reports a generation before this server has
expired it…") can't catch this. Its fake `revalidate` treats the expiry as done when the promise
resolves, which Next's deferred `revalidateTag` doesn't do. The r4 mutation of the same guard has the
same blind spot.

Fix direction (the implementer's choice, but it needs a test that models the deferral, or a check
against `next start`):

- **Preferred:** carry the generation in the cached data. The document's `"use cache"` read returns
  the publication generation it was rendered from. The client then refreshes while the content's
  generation is behind the poll's `published`, whatever order the expiry and the acknowledgement come
  in. This also lets F4 heal itself.
- **Narrower:** acknowledge only after the expiry has been applied, for example by recording the
  generation as pending in this request and promoting it on a later request, after this one's
  `finalizeResponse`. Then the proxy and the poll report it only once the cache can no longer serve
  the old entry. `after()` may run before or after `pendingWaitUntil`, so it would need to be checked
  rather than assumed.

### F2 (P2): with builds off, the pages are no longer static, and the docs say they are

The root layout's `connection()` island makes every page dynamic, whatever the gate's value:

| | main | merged, builds off |
| --- | --- | --- |
| route types in `next build` | `/`, `/about`, `/review` and `/docs/<slug>` are `○` (static) | every page is `◐` (partial prerender), plus a proxy |
| `Cache-Control` on `/about` | `s-maxage=31536000`, `x-nextjs-cache: HIT` | `private, no-cache, no-store, max-age=0, must-revalidate` |

The flight payload is also sent twice. A second copy comes as a binary row (`29:o1,~29:o4b0,…`):
Next's partial-prefetch seed for `◐` pages, also present in main's own `◐` page `/view/fw9`. It is
how Next handles a `◐` page, not a branch bug, but it is a cost of the change.

Bytes per page. Raw HTML is shown for main / off / on; the other columns compare main with off:

| page | raw HTML, main / off / on | gzip -9 | brotli | flight bytes |
| --- | --- | --- | --- | --- |
| `/` | 389614 / 421302 / 421386 | 20585 → 21732 | 11876 → 12420 | 31137 → 61805 |
| `/about` | 105070 / 167994 / 168078 | 14161 → 22055 | 9043 → 9899 | 64643 → 127223 |
| `/docs/fw9` | 108582 / 148688 / 148772 | 12559 → 18791 | 8861 → 9669 | 40837 → 80551 |
| `/view/fw9` (already `◐` on main) | 45885 / 47588 / — | — | — | 24666 → 25859 |
| `/inspect/fw9` | about equal | — | — | — |

Gzip bytes on the wire, as served by `next start`, main → off:

| page | main | off | change |
| --- | --- | --- | --- |
| `/` | 20702 | 27967 | +35% |
| `/about` | 14274 | 22949 | +61% |
| `/docs/fw9` | 12704 | 20836 | +64% |

On adds 84 bytes over off: the `EnableBuilds` reference and its `published` map.

Client JS with builds off:

- The root layout chunk (6,735 B raw / 2,881 B gzip) now loads on every page. It holds
  `BuildsProvider`, `EnableBuilds` and the view helpers.
- A 10,464 / 4,057 B chunk (the status and rebuild components) loads on `/view` and other pages.
- Per-page JS totals grew by 7 to 55 KB raw. Webpack regroups the chunks, so treat that range as
  rough.
- None of this code runs anything while builds are off: no `/api/builds` request was made over 4 s
  on each of `/`, `/docs/fw9` and `/view/fw9`, and no build control rendered.

What is fine: each page, off or on, has exactly one `<main>` and one content tree. There is no
duplicated fallback HTML. The off/on difference is only the 84-byte island payload.

Claims that are not true:

- `web/src/app/layout.tsx:18-19`: "The page stays static: only the BuildsSwitch island is rendered
  per request".
- `docs/builds.md:209`: "the HTML is the static page with nothing of the builds in it". The off HTML
  still names `BuildsProvider` twice.
- `docs/builds.md:362`, in the r4 verification table: "off contains nothing of the builds".

Requested change: state the real cost of builds off (`◐` instead of `○`, uncacheable HTTP responses,
the bytes above, a small inert client island). Better, keep main's static pages when builds are off.
Two ways to do that: decide the gate at build time for production builds, or move the island out of
the root layout to only the routes that need it. Self-hosting with `next start` and no CDN, the
`Cache-Control` change costs little. Behind any shared cache, it turns off HTTP caching for every
page.

### F3 (P2, integration): a second live region, and main's Ask harness fails with builds on

`BuildsProvider` renders `<div role="status" aria-live="polite" aria-atomic="true">`
(`web/src/components/builds/builds-provider.tsx:220`) on every page while builds are on. The viewer
already has its own polite status region (`DocumentViewer.tsx:1023` on main), so `/view/fw9` has two
`[role=status][aria-live]` regions. The provider's comment at line 11, "The one aria-live region of
the page is here", is false on the viewer.

Main's harness `web/scripts/ask-e2e.ts`, run on the merged tree with its own fake Ollama:

- With `REFLOW_BUILDS=1`: 25 of 27.
  - FAIL scenario 1 (Alt+Shift+A opens Ask… a verified quote): "exactly one polite status region".
  - FAIL scenario 22 (resizing from narrow to wide with the sheet open): "one status region".
  - Every axe pass: 0 violations.
- With `REFLOW_BUILDS=0`: 27 of 27.

Dev servers have builds on by default, so `bun run dev` plus that harness fails on the merged tree.
Fix: share one announcer between the viewer and the builds provider, or change the harness's
assertion with a stated reason why two polite regions are acceptable. Either way, the merged tree must
pass `ask-e2e` with builds on.

### F4 (P3, observed, root cause not isolated): a new tab on resnet after an expiry shows the build-time shell

Steps (`browser-newtab.ts`, one fresh browser context per round):

1. Load `/docs/resnet` once.
2. Rebuild resnet from the CLI.
3. Let another client's poll expire it.
4. One second later, open a new tab on `/docs/resnet`.

Result: the new tab showed the build-time "Not converted" shell. It stayed that way for 11 s with 0
refreshes, because its baseline was current. A fresh load at the end showed the converted document.

Counts:

- 3 of 3 rounds on port 3553, and 1 of 1 on a newly started server.
- With curl, the first full HTML load after each expiry was the shell in 4 of 4 trials.
- fw9 and p17 converged under the same script, including p17's first build.
- For resnet, the poll-driven `router.refresh` path did converge: one refresh per round.

With `NEXT_PRIVATE_DEBUG_CACHE`, the bad load made no route-cache get. A background regeneration
started by the earlier request was still running at that point. I did not find why only resnet
(`SAMPLE_DOCS[0]`) does this. Carrying the generation in the content, as proposed for F1, would let
the page heal itself whatever the cause. Please recheck this once F1 is fixed.

### F5 (P3): a client-sent baseline header reaches 404 pages

The proxy overwrites `x-reflow-builds-baseline` on every matched page, and a raw request could not
spoof it there. Unmatched paths and proxy-rewritten 404s don't get that overwrite, so a client's own
`{"fw9":999}` reaches the island. Examples: `/zzz`, `/docs/nope`, `/_not-found`, `/DOCS/fw9`. Only
the sender's own 404 page is affected, and it has no document on it. Two fixes would close it: delete
the header on every request the proxy sees, or have the island trust only a header the proxy marks.

### F6 (nit): one extra refresh on the first navigation after a publication

After any publication, the first client navigation to an unrelated page (`/about`) makes 1 extra RSC
refresh. The control run, with no publication, made 0. The arrival rule
(`builds-provider.tsx:185`, `shown.current.get(pathname) ?? rendered`) compares the whole map
against the first page's `rendered` baseline, so a page that never showed the document refreshes too.
A Back to the document makes 2 RSC requests (the traversal, then the arrival refresh), as intended.

## Verified OK (with what was observed)

- **Gate off:**
  - real 404s for `/builds`, `/builds/x`, unknown slugs and a malformed `%E0%A4%A`;
  - empty 404s for the API's GET, POST and cancel routes;
  - no build widgets, links or the build command in the page text;
  - 0 `/api/builds` requests.
- **Gate on:** `/builds` answers 200.
- **Startup with the build lock held** (private network namespace, flock held, a stale claim present):
  - `/about` answered after about 430 ms with the lock still held, and `/docs/fw9` in 26 ms.
  - The fake Ollama was started ("[ask] started Ollama pid … on 127.0.0.1:43897") with
    `REFLOW_BUILDS=1`, and again with `REFLOW_BUILDS=0`. The gate does not turn off Ask.
  - With builds on, `/api/builds` waited while the lock was held, and the claim was settled after
    release.
  - With builds off: 404, and the claim was left alone.
- **Mount:**
  - 0 refreshes in 7 s.
  - Focus stayed on "Read transcript"; initial focus was on `body`.
  - 0 refreshes in 6.5 s after a reload.
- **Delayed audit** (convert 1.5 s, audit 5 s; publication, then a real audit step, polled
  throughout):
  - The open document tab went from 11 items / audit 34 to 8 items with no audit while the job read
    "Auditing the source PDF".
  - It then showed 8 items / audit 35 after "done".
  - The 2 refreshes each came right after a poll with a higher `published` (104, then 105).
  - Focus stayed on the same element, and a fresh tab agreed: 8 / audit 35.
- **Cancel after publication** (the converter hangs after publishing):
  - The new content (7 items) stayed after Cancel on `/builds`, and the job ended "cancelled".
  - Focus was on the cancelled row, and a fresh server render agreed.
- **Back:**
  - Back showed the cached 7 items, then 6 items / audit 36 within 3 s.
  - A second Back made 0 requests and ended correct.
  - A brief stale Back from the client cache is the documented trade-off and is acceptable.
  - The merged tree has no intercepting or parallel routes.
- **Initial poll errors** (503 from the first poll): the list and `/builds` showed "Could not reach the
  server to check the builds. Retrying automatically…", then recovered.
- **Two builds-on servers on one data root:** acknowledgements are per process. A poll on A expired
  only A's cache, and B kept its old baseline until its own poll, then refreshed.
- **Crash during the first publication** (SIGKILL right after the swap):
  - `publications.json` held `{resnet: generation 0, publishing: <id>}`, and the poll did not report
    generation 0.
  - Recovery moved it to 1, and the next poll expired it. The page then hit F4.
- **First build from the notice's Build button (p17):**
  - The converted view appeared after the refresh.
  - Focus moved to `main` when the button went away.
- **Restart:** all 4 document pages converged after the first poll.
- **No helper processes without work:**
  - 0 helper starts by the server over 12 s idle with 2 pages open;
  - 0 over 8 s with one hanging build and one queued at concurrency 1 (16 polls).
  - (This was at `2ccbda1`. `5c2505b` makes the lock-free check always read the job records, but it
    still starts no helper.)

## Merge resolution for `web/src/instrumentation.ts`

This is the only conflict. The resolved file is in the scratch export, not in main or the branch.
sha256 `e6711f400b3de3d3ad2974770a2c5925d0a7430907730cb4f72b316f678686ed`, git blob
`f4d2f5f28f74f0e5d5baecbd41a1cfbf2896795b`:

```ts
// Runs once when the Next server starts. It starts the Ollama that "Ask this document" talks to
// (in development, or with REFLOW_ASK_OLLAMA=auto), so it is up before the first question (see
// docs/ask.md). When builds are on, it also starts the build runner, so jobs that were queued before
// a restart run without anyone opening a page (see docs/builds.md). Neither start is awaited, and
// neither depends on the other's gate.

export async function register(): Promise<void> {
  // The check must wrap the imports: Next compiles this file for the edge runtime too, and only
  // removes the imports there when they sit inside this exact condition.
  if (process.env.NEXT_RUNTIME === "nodejs") {
    const { startAskOllama } = await import("@/lib/ask");
    startAskOllama();
    const { startBuildsRunner } = await import("@/lib/builds/system");
    startBuildsRunner();
  }
}
```

`startAskOllama` comes first and starts on its own. Neither start is awaited. The startup check above
ran with this file.

## Tests run

On a copy of the merged tree (`/tmp/r5-ui-review/check`):

- `bun test src`: 441 pass, 0 fail, 1545 expects.
- `bun run typecheck` and `bun run lint`: both exit 0.
- Python fast suite:
  - Command: main venv
    `/home/doug/dev/reflow/.venv/bin/python -m pytest -o pythonpath=src -q -p no:cacheprovider`, with
    `PYTHONPATH` set to the copy's `src`.
  - Result: 1664 passed, 1 skipped, 795 deselected.
  - Import check: `reflow.__file__` was `/tmp/r5-ui-review/check/src/reflow/__init__.py`.
  - `GIT_DIR` / `GIT_WORK_TREE` were set, because `test_structure_eval` runs `git rev-parse`.
- `next build` for main and for the merged tree, which gave the route tables in F2.
- Main's `scripts/ask-e2e.ts` on the merged tree, with builds on and off (F3).
- The browser and curl scenarios above, scripts in the appendices.

Not run:

- the quick page checks on the merged tree (its `src/` differs from main only by `cli.py`
  `--progress-json`, which the fast suite covers);
- the full page suite (not allowed on a branch);
- anything at `5c2505b`.

## Limits

- The converter and audit are a fixture, so publication sizes and timings are not those of real
  documents. The race window in F1 grows with real records, if anything.
- All timings are from this machine. I make no performance claims beyond the byte counts, and the
  F1 window figures only show that the window is real.
- Headless Chromium reports background tabs as visible, so the 5 s hidden-tab poll interval was not
  exercised.
- F4's root cause is not isolated.
- Backend chaos (signals, locks, takeover, helper process trees) was left to the other reviewer.
- The scratch evidence under `/tmp/r5-ui-review` won't last. The key scripts are inlined below.

## Process hygiene

- I used ports 3553, 3554 and 11998. They are all free now. CDP 9358 was not needed, since
  Playwright launched its own browser.
- I stopped only listeners and wrappers that I started, by PID after checking their cwd (for example
  167019, 174019, 394580, 322897, 323199).
- Early on, my `next start` wrapper forked `next-server`, so `$!` was not the listener. Some early
  "off" gate results therefore came from my main-baseline server, and I reran them on the right
  server. The byte tables had been fetched from the right servers.
- I left untouched another reviewer's lock helper under `/tmp/r5-safety` and a `next-server` running
  from `/home/doug/dev/reflow`.
- No shared cache was deleted, and nothing ran on port 3000 or 11434.

## Appendix A: race scripts (`/tmp/r5-ui-review/harness`)

`race-fifo.sh`, the deterministic F1 repro:

```bash
#!/bin/bash
# Deterministic repro: proxy baseline vs. Next's deferred revalidateTag in a route handler.
# A FIFO job file stalls listJobs() inside GET /api/builds *after* invalidatePublished() returned.
R=/tmp/r5-ui-review; B=http://127.0.0.1:3553
page() { curl -s $B/docs/fw9 > $R/notes/race-page.html; printf "items=%s audit=%s baseline=%s" "$(grep -o '[0-9]* items\? to check' $R/notes/race-page.html | head -1 | cut -d' ' -f1)" "$(grep -o 'R5 fixture audit [0-9]*' $R/notes/race-page.html | head -1 | awk '{print $4}')" "$(grep -o 'published\\":{[^}]*}' $R/notes/race-page.html | head -1 | sed 's/\\//g')"; }
echo "1. server acked (poll)      : $(curl -s $B/api/builds | python3 -c 'import json,sys;print(json.load(sys.stdin)["published"])')  page: $(page)"
echo '{"convert_s": 0, "audit_s": 0, "then": "exit"}' > $R/fixture/plan.json
(cd $R/combined/web && REFLOW_DATA_ROOT=$R/data PATH=$R/shim:$PATH bun scripts/build-docs.ts fw9 > $R/notes/race-cli.log 2>&1)
echo "2. CLI build done, exit=$?   : publications.json=$(tr -d '\n' < $R/data/.builds/publications.json)"
echo "3. page before any poll     : $(page)   (old content, cache not expired yet: expected)"
mkfifo $R/data/.builds/jobs/zzzzzzzzz-00000000.json
curl -s -o $R/notes/race-poll.json -w "%{http_code}" $B/api/builds > $R/notes/race-poll.code &
POLL=$!
sleep 1.5
echo "4. poll in flight (stalled after invalidatePublished); a second page load now: $(page)"
echo '{}' > $R/data/.builds/jobs/zzzzzzzzz-00000000.json
wait $POLL; rm -f $R/data/.builds/jobs/zzzzzzzzz-00000000.json
echo "5. poll answered $(cat $R/notes/race-poll.code): published=$(python3 -c 'import json;print(json.load(open("/tmp/r5-ui-review/notes/race-poll.json"))["published"])')"
echo "6. page after the poll      : $(page)"
```

`race-natural.ts`, the same race with natural timing:

```ts
// After each unpolled CLI publication, one poll plus page loads fired at small offsets. A page is
// "stuck" when its baseline already names the new generation but its content is the old one: its
// own first poll then sees no change and never refreshes.
import { execFileSync } from "node:child_process";
import { readFileSync, writeFileSync } from "node:fs";
const R = "/tmp/r5-ui-review", B = "http://127.0.0.1:3553";
const trials = Number(process.argv[2] ?? 20), offsets = [0, 1, 2, 3, 4, 5, 6, 8, 10, 12, 15, 20, 25, 30];
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));
const read = async () => {
  const t = Date.now(); const html = await (await fetch(`${B}/docs/fw9`)).text();
  return { ms: Date.now() - t, items: html.match(/(\d+) items? to check/)?.[1] ?? "0", baseline: JSON.parse((html.match(/published\\":(\{[^}]*\})/)?.[1] ?? "{}").replace(/\\"/g, '"')).fw9 ?? 0 };
};
writeFileSync(`${R}/fixture/plan.json`, JSON.stringify({ convert_s: 0, audit_s: 0, then: "exit" }));
let stuck = 0, total = 0; const pollMs: number[] = []; const detail: string[] = [];
await fetch(`${B}/api/builds`);
for (let i = 0; i < trials; i++) {
  execFileSync("bun", ["scripts/build-docs.ts", "fw9"], { cwd: `${R}/combined/web`, env: { ...process.env, REFLOW_DATA_ROOT: `${R}/data`, PATH: `${R}/shim:${process.env.PATH}` }, stdio: "ignore" });
  const gen = JSON.parse(readFileSync(`${R}/data/.builds/publications.json`, "utf8")).fw9.generation;
  const old = await read(); // warms the stale cache entry (nothing has expired it yet)
  const t = Date.now();
  const poll = fetch(`${B}/api/builds`).then(async (r) => { await r.json(); pollMs.push(Date.now() - t); });
  const loads = offsets.map(async (o) => { await sleep(o); return read(); });
  const results = await Promise.all(loads); await poll;
  const fresh = await read();
  const bad = results.filter((r) => r.baseline === gen && r.items !== fresh.items);
  stuck += bad.length; total += results.length;
  detail.push(`trial ${i}: gen ${gen} old=${old.items} new=${fresh.items} stuck=${bad.length}/${results.length}`);
}
console.log(detail.join("\n"));
pollMs.sort((a, b) => a - b);
console.log(JSON.stringify({ trials, loads: total, stuck, pollMsMedian: pollMs[pollMs.length >> 1], pollMsMax: pollMs.at(-1) }));
```

## Appendix B: `browser-race.ts`, the F1 browser proof

```ts
// A page loaded while a poll sits between invalidatePublished() and Next's deferred tag expiry
// keeps old content and never refreshes. Run from /tmp/r5-ui-review/combined/web.
import { chromium } from "playwright";
import { execFileSync } from "node:child_process";
import { existsSync, rmSync, writeFileSync } from "node:fs";
const R = "/tmp/r5-ui-review", B = "http://127.0.0.1:3553", FIFO = `${R}/data/.builds/jobs/zzzzzzzzz-00000001.json`;
const t0 = Date.now(), at = () => Date.now() - t0;
const log = (o: object) => console.log(JSON.stringify({ t: at(), ...o }));
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));
const state = (p: import("playwright").Page) => p.evaluate(() => ({
  items: document.querySelector("#issues")?.textContent?.match(/(\d+) items? to check/)?.[1] ?? null,
  audit: (document.querySelector("#audit") as HTMLElement | null)?.innerText.match(/R5 fixture audit (\d+)/)?.[1] ?? null,
}));
writeFileSync(`${R}/fixture/plan.json`, JSON.stringify({ convert_s: 0, audit_s: 0, then: "exit" }));
log({ acked: (await (await fetch(`${B}/api/builds`)).json()).published });
execFileSync("bun", ["scripts/build-docs.ts", "fw9"], { cwd: `${R}/combined/web`, env: { ...process.env, REFLOW_DATA_ROOT: `${R}/data`, PATH: `${R}/shim:${process.env.PATH}` }, stdio: "ignore" });
execFileSync("mkfifo", [FIFO]);
const poll = fetch(`${B}/api/builds`).then((r) => r.json());
await sleep(1000);
const browser = await chromium.launch({ executablePath: "/usr/bin/chromium", headless: true });
try {
  const page = await (await browser.newContext()).newPage();
  const refreshes: number[] = []; const polls: unknown[] = [];
  page.on("request", (r) => { const h = r.headers(); if (h.rsc === "1" && !h["next-router-prefetch"]) refreshes.push(at()); });
  page.on("response", async (r) => { if (r.url().endsWith("/api/builds")) { try { polls.push((await r.json()).published); } catch { /* aborted */ } } });
  await page.goto(`${B}/docs/fw9`, { waitUntil: "load" });
  log({ step: "loaded during the stalled poll", dom: await state(page) });
  writeFileSync(FIFO, "{}");
  log({ outsidePoll: (await poll).published });
  rmSync(FIFO, { force: true });
  await sleep(12000);
  log({ step: "12 s later", dom: await state(page), refreshes: refreshes.length, polls });
  const fresh = await (await browser.newContext()).newPage();
  await fresh.goto(`${B}/docs/fw9`, { waitUntil: "load" });
  log({ step: "a fresh tab now", dom: await state(fresh) });
} finally {
  if (existsSync(FIFO)) { writeFileSync(FIFO, "{}"); rmSync(FIFO, { force: true }); }
  await browser.close();
}
```

Recorded output:

```
{"t":3,"acked":{"fw9":6}}
{"t":1752,"step":"loaded during the stalled poll","dom":{"items":"10","audit":"2"}}
{"t":1753,"outsidePoll":{"fw9":9}}
{"t":13760,"step":"12 s later","dom":{"items":"10","audit":"2"},"refreshes":0,"polls":[{"fw9":9},{"fw9":9},{"fw9":9}]}
{"t":13954,"step":"a fresh tab now","dom":{"items":"9","audit":"3"}}
```

## Appendix C: the converter fixture (`.venv/bin/reflow` of the export)

```python
#!/usr/bin/python3
# r5 fixture for `reflow convert-many` and `reflow audit` (review harness; not product code).
# plan.json: convert_s, audit_s, then ("exit"|"hang"|"fail"). Each conversion drops one more review item.
import json, os, shutil, sys, time
R = "/tmp/r5-ui-review/fixture"
plan = json.load(open(os.path.join(R, "plan.json")))
def bump(name):
    p = os.path.join(R, name)
    n = int(open(p).read()) + 1 if os.path.exists(p) else 1
    open(p, "w").write(str(n))
    return n
if sys.argv[1] == "audit":
    n = bump("audit.count")
    time.sleep(plan.get("audit_s", 0))
    print(json.dumps({"filename": os.path.basename(sys.argv[2]), "passed": False, "findings": [
        {"id": "R5-FIXTURE", "title": f"R5 fixture audit {n}", "wcag": "1.3.1", "status": "fail",
         "detail": "written by the r5 review fixture", "pages": []}]}), flush=True)
    sys.exit(1)
assert sys.argv[1] == "convert-many"
args = sys.argv[2:sys.argv.index("--max-docs")]
outs = [args[i + 1] for i in range(0, len(args), 2)]
n = bump("convert.count")
for out in outs:
    print("start\t" + out + "\t", flush=True)
steps = 6
for i in range(steps + 1):
    for out in outs:
        print(json.dumps({"event": "progress", "out": out, "stage": "Rendering page images", "done": i, "total": steps}), flush=True)
    time.sleep(plan.get("convert_s", 0) / steps)
if plan.get("then") == "fail":
    for out in outs: print("FAILED\t" + out + "\tfixture failure", flush=True)
    sys.exit(1)
for out in outs:
    slug = os.path.basename(out)
    tmp = out + ".r5tmp"
    shutil.rmtree(tmp, ignore_errors=True)
    shutil.copytree(os.path.join(R, "template", slug), tmp)  # a real converted output, copied
    items = json.load(open(os.path.join(tmp, "review.json")))
    json.dump(items[:max(0, len(items) - n)], open(os.path.join(tmp, "review.json"), "w"))
    shutil.rmtree(out, ignore_errors=True)
    os.rename(tmp, out)
    print("ok\t" + out, flush=True)
if plan.get("then") == "hang":
    while True: time.sleep(0.05)
```
