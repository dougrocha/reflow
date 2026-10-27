# Document builds in the web app

The owner can see every document build, start one from the documents list, watch its progress,
queue several and cancel or retry them. A build started by an agent from the command line
(`bun run docs:build resnet`) shows up in the same list as one started from the page.

This is an operator tool. It spawns processes on the machine that runs the server, so it is **off
unless the server is a development server or `REFLOW_BUILDS=1`** (see [The gate](#the-gate)).
Nothing here calls `claude -p` or Claude Code.

## One shared build record

Everything lives under `DATA_ROOT/.builds/` (`web/.reflow/.builds/`, or `$REFLOW_DATA_ROOT/.builds/`).
`.reflow/` is gitignored and never served, and `.builds` cannot be mistaken for a document: it is
not in `SAMPLE_DOCS`.

```
.builds/
  jobs/<id>.json        one file per job
  jobs/<id>.cancel      exists when a cancel was asked for (see Cancel)
  claims/<slug>.json    the document owner: {"job": "<id>"}
  publications.json     per document: how many times it has published, and a write in progress
  coordination.lock     a kernel flock shared by every server and CLI writer
```

A job (`JobRecord`, `web/src/lib/builds/record.ts`):

| field | meaning |
| --- | --- |
| `id` | `<ms since epoch, base 36>-<8 random hex>`: sorts by time, safe to use as a file name |
| `slug` | a document from `SAMPLE_DOCS` |
| `who` | `ui` (queued by the page) or `cli` (`bun run docs:build`) |
| `state` | `queued`, `running`, `done`, `failed`, `cancelled`, `interrupted` |
| `stage`, `done`, `total` | the stage reflow is in ("Rendering page images") and its progress in units (pages, chunks); `total` is null when not known |
| `enqueuedAt`, `startedAt`, `finishedAt` | epoch ms; null until they happen |
| `error` | one line, for `failed` and `interrupted` |
| `pid`, `pidStart` | the build process (`build-docs.ts`) and its start time from `/proc/<pid>/stat`, so a reused pid is not mistaken for it |
| `runnerPid`, `runnerStart` | the dispatcher during the reservation before PID publication; cleared at handoff |
| `childPid`, `childStart` | the current converter or audit worker, saved before that worker can execute |

**The queue order is not a separate file.** It is the queued jobs sorted by `enqueuedAt`, then `id`.
Two processes (the server and a CLI build) both add jobs, and a shared list file would need a lock
of its own; a sort of immutable fields cannot be corrupted or lost.

**Every file is written atomically**: `jobs/<id>.json.<pid>.tmp` is written and `rename`d over the
target, so a reader sees the old file or the new one, never half of one. A file that fails to parse
(an editor, a crashed older writer) is skipped, not fatal.

The server and CLI both write through `BuildStore`. Each decision that reads and changes shared
state holds `coordination.lock`, using Linux `flock` through `scripts/build-process.py`.
The helper holds the lock until its pipe closes. Server death closes the pipe and releases the
lock without deleting a lock pathname or guessing whether a lease expired. The same lock covers
claim replacement, recovery, progress updates, cancellation markers, and dispatch.
Readers still see complete JSON files through atomic rename.

History keeps the newest 50 finished jobs; enqueue prunes the rest. Nothing waits on an old job:
what the web app must expire is in `publications.json`, one entry per document, so the history
limit, the 20 jobs shown in Recent and the number of builds of one document do not change it
(see [After a build](#after-a-build)).

## One build of a slug at a time

`claims/<slug>.json` identifies the job that owns a document. Enqueue checks the existing owner
and publishes the new claim before its job record, within one transaction. A crash in between
leaves a stale claim without a runnable record. A losing enqueue publishes no job.

A queued UI job retains its claim. A dispatched job also retains it while the build script or
its recorded worker lives. A surviving converter therefore keeps exclusion after the script
is killed. Recovery, takeover, and release use the same transaction, so recovery cannot unlink
a replacement claim between its ownership check and removal.

A second enqueue returns the existing owner with `created: false`. The runner checks the claim
before dispatch. The script checks the claim, running state, PID, and start time before adoption.
A duplicate or unclaimed child exits before it can launch a converter.

## The runner (in the Next server process)

`web/src/lib/builds/runner.ts` owns the queue of `ui` jobs. A single instance lives on
`globalThis` (the route handlers and `instrumentation.ts` are bundled separately and would
otherwise each get their own). `src/instrumentation.ts` starts it when the server starts, so queued jobs
run after a restart even if nobody opens the page.

- **Concurrency**: `REFLOW_BUILDS_CONCURRENCY`, default 1. Whenever a job is added, one finishes, the
  runner starts, or a page polls, it fills the free slots from the front of the queue. An
  unreferenced one-second timer does the same, so a surviving build can finish after a server
  restart without needing a browser poll. Every server uses the same transaction to settle dead
  jobs, count running jobs and reserve slots before spawn. Servers sharing a data root must use the
  same concurrency setting.
- **No lock without work**: each pass first reads the record without the lock
  (`BuildStore.needsTransaction`) and takes it only when the transaction would change something:
  an active job, a claim or a publication in progress whose process is gone, or a queued page job
  while fewer than the concurrency of page jobs run. It always reads the job records, because an
  active job need not hold its slug's claim: a takeover replaces a dead holder's claim and the claim
  goes when the new job ends, leaving the old record with nothing that points at it. An idle server, or one whose every slot is
  held by a live build, starts no helper process on its timer or on a poll. The read can race a
  writer; it is repeated every second, and a server's own enqueue and child exit pump again at once.
  Passes that ask while one waits share it. A pass that keeps failing (a broken helper) is logged
  once, not every second.
- **Spawn**: `nice -n 19 bun scripts/build-docs.ts <slug>` in `web/`, with `REFLOW_BUILD_JOB=<id>` in
  the environment. `bun` is looked up on `PATH` (`REFLOW_BUILDS_BUN` overrides). The slug is
  validated against `SAMPLE_DOCS` before a job exists, and it is the only variable argument. The
  runner reserves the running state before spawn and stores the child's PID before releasing
  the transaction. Adoption waits for that transaction. If the server dies before the PID is
  saved, that child fails adoption and cannot execute a converter.
- **`build-docs.ts` is the one place that does the build and writes progress**, for the page and
  for the CLI alike. Given `REFLOW_BUILD_JOB` it adopts that job; without it, it creates one `cli`
  job per slug it was asked for (state `queued` until `convert-many` starts that document) and
  takes their claims. CLI jobs carry the script's pid from the start, so a CLI job whose process
  was killed is found and marked `interrupted` like any other.
- **Progress** comes from `reflow convert-many --progress-json` (new, opt-in): extra JSON lines
  on stdout, `{"event":"progress","out":"<output dir>","stage":"Rendering page images","done":12,"total":52}`,
  at most about four a second per document, plus the first line of each stage and the one that reaches its total. The human lines
  (`start`/`ok`/`FAILED`, and the stage lines on stderr) are unchanged and still printed. `build-docs.ts` reads the lines,
  writes the job (throttled to about four writes a second), and does not print them.
- **Worker handoff**: every converter and audit starts through a waiting Python wrapper.
  The script persists the wrapper's PID and start time before sending its execution byte.
  An unrecorded wrapper receives EOF when the script dies and exits without executing.
  The wrapper uses `exec`, preserving its PID and start time for recovery.
- **Restart recovery**: a running job whose script and recorded worker are gone becomes
  `interrupted`, or `cancelled` when its cancel marker exists. A queued UI job stays queued.
  A live recorded converter keeps the job active even after its script dies. Cancel can stop
  that converter directly. A dead dispatcher with no published child becomes interrupted.
- **Cancel**: the marker and queued cancellation decision run in the same transaction as
  dispatch, closing the queued-to-running race. Termination waits outside the transaction,
  allowing the script to finish its records. Claims remain while recorded workers are alive.
  A CLI invocation shares one converter across its documents. Cancel marks and stops every
  active document in that invocation, and the UI states that scope beside its Cancel buttons.
- **Process termination**: the Linux helper opens pidfds and validates each saved PID and
  `/proc` start time before signalling those handles. It freezes the discovered tree during
  discovery, sends TERM and CONT, waits five seconds, then sends KILL to surviving handles.
  It validates the root after the process-table scan and checks parent identities during the
  walk. Signals through a pinned pidfd do not retarget a replacement PID. Persisted identity
  still has the clock-tick resolution of `/proc` start times. This is not a guarantee against
  arbitrary hostile process creation or daemonized descendants. Workers must stop work on
  TERM rather than fork new background work. The helper waits for exit before returning.
- **A stop that is interrupted** must not leave the tree frozen, which would also keep
  `coordination.lock` held if the frozen script was inside a transaction. The helper runs in a
  session of its own, so a Ctrl-C to the terminal's group does not reach it; it ignores INT, TERM
  and HUP once started; and whatever ends it early (an error included) sends CONT to every handle
  it froze before it exits. SIGKILL cannot be caught: the caller then runs the helper once more,
  which resumes the same tree and stops it. Only a SIGKILL of both runs leaves the tree stopped,
  until something sends it CONT.
- **A stop during startup** (the PUBLIC_NAMES read, the audit removal, the converter's launch)
  makes those steps fail, because `build-docs.ts` starts no worker once it is stopping and the stop
  kills a running one. The script then waits for the signal handler instead of crashing: the handler
  ends every record as "Stopped by <signal>", frees the claims and exits 130 or 143, with no stack
  trace. A failure while not stopping still ends the script with exit 1.
- **Retry** (`POST /api/builds/<id>/retry`): only for `failed`, `interrupted` or `cancelled`. It is
  an ordinary enqueue of the same slug, so it makes a new job (or returns the one already queued or
  running).

## API

All under `/api/builds`, JSON, `Cache-Control: no-store`. Every route but `enabled` is behind the gate.

| route | |
| --- | --- |
| `GET /api/builds/enabled` | `{ enabled: boolean }`, **200 whether builds are on or off**: the one request a page makes with builds off (see [The gate](#the-gate)). It reads only the gate: no store, job, runner or process. |
| `GET /api/builds` | `{ concurrency, active: Job[], recent: Job[], built: { [slug]: epoch ms \| null }, published: { [slug]: generation } }`. `active` is running jobs, then queued jobs in order; `recent` is the 20 newest finished. `built` is the modification time of `public/docs/<slug>/manifest.json`, for display. `published` is each document's publication generation now, from `publications.json` (see [After a build](#after-a-build)). A page that has stayed behind a publication adds `?behind=<slug>:<generation>,...`, the generations it rendered (see [After a build](#after-a-build)); unknown slugs and anything that is not a whole number are ignored. |
| `POST /api/builds` `{slug}` | 202 `{job, created: true}`; 200 `{job, created: false}` when the slug is already queued or running |
| `POST /api/builds/<id>/cancel` | 200 `{job}`; 404 unknown job; 409 already finished |
| `POST /api/builds/<id>/retry` | 202/200 as above; 404; 409 when the job is not failed, interrupted or cancelled |

Errors are `{error: "<sentence>"}`.

### Polling, not SSE

With builds on, the page polls `GET /api/builds`: every second while a job is queued or running
(or for the first ten polls the page is behind, see [After a build](#after-a-build)), every 5 s
otherwise, and not at all while the tab is hidden. Reasons: a build started by the CLI is a
file the server only learns about by reading the directory, so a stream would be a poll
inside the server anyway; a poll needs no connection cleanup, no `maxDuration`, nothing a proxy can
buffer, and it survives a server restart without a reconnect protocol; one poll reads at most
about 70 files of a few hundred bytes. Latency is one second, which is the resolution of the
progress anyway.

## The gate

`buildsEnabled(env)`: `NODE_ENV === "development"` or `REFLOW_BUILDS === "1"`. Read on every request
(never at build time: `next build` runs with `NODE_ENV=production`, and `REFLOW_BUILDS` is set
when the server starts).

- Off: every `/api/builds` route except `/api/builds/enabled` answers an empty **404**, `/builds` is a real **404** (see below), `instrumentation.ts` does not start the runner, and no button, status or link is rendered. `/api/builds/enabled` answers 200 `{"enabled": false}`.
- On: the Rebuild button, the status cell and the Builds page exist.
- Every request: `Sec-Fetch-Site`, when present, must be `same-origin` (a `GET` typed into the address
  bar sends `none`, which is allowed for `GET` only); `Origin`, when present, must have the host of
  the request; enqueue requires `application/json` with a body of at most 1,000 bytes read as it
  streams in. Cancel and retry accept bodyless POSTs. A request with no `Sec-Fetch-Site` (curl, scripts) is accepted, as for the ask
  route: this is not authentication, so **do not set `REFLOW_BUILDS=1` on a server the public can
  reach.** It lets anyone who can reach the port spend the machine's CPU.
- `slug` must be a string equal to a `SAMPLE_DOCS` slug. Nothing else from a request reaches the child.

`/builds` itself is gated in `src/proxy.ts` (matcher `/builds`), which runs before anything renders:
off, it rewrites to a path that does not exist, so the response is the not-found page with status
404. A page cannot do this: under Cache Components it streams from inside a `Suspense` boundary
(the `(site)` layout's `loading.tsx` is one), so by the time its code could call `notFound()` the
status is already 200. The page still calls `notFound()` as a second guard.

The same proxy answers an unknown document with a real 404: `/docs/<slug>`, `/view/<slug>` and
`/inspect/<slug>` for a slug that is not in `SAMPLE_DOCS` used to return 200 with the not-found
content, for the same reason. It is a lookup in a set built once, with no file read per request, and
the matcher is only those three one-segment paths plus `/builds`, so the published files
(`/docs/<slug>/<file>`) never pass through it. A malformed percent-encoding (`/docs/%E0%A4%A`),
which used to be a 500, is a 404 too.

On the pages the gate is read by the browser, not by the page. The pages read nothing per request
for the builds, so the route table of `next build` is main's (`/`, `/about`, `/review` and the
`/docs/<slug>` pages it lists are `○`; `/view/<slug>` and `/inspect/<slug>` are `◐`, as on main), plus
the builds routes and the proxy, and each page has the `Cache-Control` it has on main (for example
`s-maxage=31536000` for `/about`, `s-maxage=900, stale-while-revalidate=31535100` for the list and the
document pages, and `private, no-store` for the viewer and inspector). One production build serves
builds on or off: the flag is read when the server runs. The root layout wraps the one content tree in a client `BuildsProvider`. After
hydration it asks `GET /api/builds/enabled` once. Off, that is all it ever does: no context, no
polling, no live region, and the build controls render nothing. On, it turns on: the controls
appear and the page starts polling. Before hydration, and until that answer, there are no build
controls.

What builds off costs, in the static page: the provider's client code (about 8.6 KB raw, 3.6 KB gzip,
in the root layout's chunk on every page), each document page's `RenderedFrom` element (a client
reference and a `{slug: generation}` map in the flight data, a few dozen bytes; see
[After a build](#after-a-build)), and the one probe request per page load. Measured against main
(`builds-r8-evidence/logs/static-check.txt` and `js-bytes.txt`): +0.7% to +1.8% gzip on the HTML of
`/`, `/about` and `/docs/<slug>`, and 9 to 15 KB raw (3.6 to 5.7 KB gzip) more client JavaScript per
page. Not zero bytes, and nothing per request on the server.

## After a build

What a page shows changes when a build **publishes**, not when it finishes: the public swap of
`public/docs/<slug>` is one publication, the source audit (`audit.json`, shown on the document page)
another, and removing the old audit before a conversion a third. `build-docs.ts` runs each of them
through `BuildStore.publish`, which marks the document as publishing in `publications.json`, does the
write, then adds one to the document's generation, in that order and whatever the job then becomes:
done, failed, cancelled or interrupted. A write that throws still counts (it may have changed files).
If the script dies halfway, recovery adds the generation once the job's processes are gone. The
audit is written atomically, like the swap.

**Stamped reads.** `src/lib/docs-data.ts` has two reads, `readDocument(slug)` (page count, labels,
image widths and digest, review items, source audit) and `readPage(slug, page)` (one page's layout
sidecar and trace). Each is one `"use cache"` entry tagged `doc:<slug>`, and each reads the
document's generation from `publications.json` **before** its files, inside that entry, and returns
it with them. Because a publication writes first and bumps after, a read's generation is never newer
than its files: content from publication N or later carries N or less. The generation and the content
are stored, marked stale and served together, and neither read calls another cached read, so no old entry
is reused under a newer stamp. Every page that shows a document renders `RenderedFrom` with the reads
it used. That sends `{slug: generation}`, the lowest when a page read a document twice (the
inspector reads the document and one page), into the page's own content, so the static HTML, a
regenerated page and an RSC refresh each carry the generation of the data they were rendered from.
A page that shows no document (`/about`, `/builds`) has none.

**The poll.** `GET /api/builds` answers `published`: each document's generation now (generation 0, a
first publication still being written, is left out). It also marks the cached reads of every
document whose generation changed since this server last asked as stale
(`revalidateTag("doc:<slug>", "max")`, once per document however many builds published in between).
In a route handler Next applies the mark only after the handler has returned, and drops it if the
handler throws, so the poll asks last, after reading the jobs, and remembers what it asked for only
once every mark was asked for. What it remembers lives in the server process's memory: each server
has a cache of its own, and two servers on one data root each mark every publication. `published` is
not a claim about this server's cache; the answer may reach a page before the mark is applied.

**Why one mark per publication is not enough.** Next compares a mark with the time a cache entry was
*saved*, not with when the data in it was read. A render that read publication A, still running when
publication B finishes and its mark is asked for, saves A's page after the mark, and Next takes that
entry as fresh. The server has remembered B and nothing else marks it: the stamp tells the page it is
behind, but its refreshes only get the same entry (`HIT`). The r8 review made the overlap wide by
holding one read of the manifest (`harness/crossing-trace.cjs`, `harness/crossing-mark.ts`): before
the fix a new tab stayed on the first build for 30 s, 27 refreshes, all `HIT` (14 whose stamp was
the old generation, 13 whose stamp the probe could not read), and a plain load carried the old
generation too (`logs/crossing-mark-before.txt`). It is not only a test setup: a render that a stale
answer started can still be running when the next publication of a build arrives.

So a page that stays behind says so. After three poll answers in a row that find it behind
(`STUCK_POLLS`), its polls carry `?behind=fw9:154`, the generation it rendered of each document it is
behind on. The server reads this as untrusted input (known slugs, whole numbers, at most 100 pairs, the
lowest per slug) and marks a document again when a page reports a generation below the published one,
no sooner than 3 s (`RENEW_AFTER_MS`) after this server last marked it, and not in the pass that marks
it for a new publication. The mark is made after the save, so the entry is stale, the next refresh is
answered stale and starts the read, and the one after that is current. A page that is behind but only
waiting (the usual two stale answers, then the new data) is current before its third answer and never
reports. A document that no page has open stays as it is until one does; a program that loads the HTML
without polling with reports is not repaired.

**Why stale, not expired.** (`logs/` below is `docs/handoff/reviews-2026-10-26/builds-r8-evidence/logs/`.)
`{ expire: 0 }` makes the next request for the data a blocking cache
miss, and an RSC request for a prerendered page (what `router.refresh()` sends) that meets a miss is
answered **404 with an empty body**. The router then loads the whole page again, and the reader loses
focus, scroll and whatever they had open. With the `"max"` profile, the one Next recommends, the next
request is answered from the stale entry while Next reads it again. The stale entry carries its old
generation, so the page knows it is behind and asks again at its next poll. The profile is the only
difference between the two runs in `logs/expire-control.txt` and `logs/reload-control.txt` (one tree,
built twice): with `{ expire: 0 }` the open tab's first refresh was a 404 and the page loaded again
(3 of 3 runs; focus on `body`, the page's state gone). With `"max"` it made three refreshes, all
200 (the first two stale, the third the new generation), no reload, and focus stayed on the same link
(3 of 3 runs). `src/lib/builds/system.test.ts` runs the production callback (`getBuilds()`), replaces
only `revalidateTag` with a recorder, and fails if the arguments are anything but `doc:<slug>` and
`"max"`; that the page then keeps its state is these production runs, which no unit test can show.

**The page.** The provider compares the generations the page rendered with `published`
(`Freshness`, `src/lib/builds/view.ts`). While one differs the page is behind, and it refreshes
(`router.refresh()`), but only once per poll answer, and once after arriving at another path by a
client navigation, and never while a refresh is in flight. A refresh that comes back still behind
(the mark had not been applied yet, or the stale entry was served while the new one is read) waits
for the next poll answer, which tries again, and after three such answers the page reports what it
rendered (above). So a page heals once the new data has been read, whenever that is, and it cannot
loop. While behind it polls every second for its first ten polls, then every 5 s. The first poll is
made at once and the document's generations hydrate a few hundred ms later, so the page learns it is
behind after it chose its pace: its next poll is then at most 1 s away (it used to wait 5 s, which
doubled the time a tab opened on a stale page took to heal).

Measured on the fixture (`logs/browser-checks.txt`, `logs/crossing-mark*.txt`): an open tab made three
refreshes (four on Back, which makes two requests as it arrives). From the publication it was current
after 2.0 to 2.1 s when it was already polling at the quick pace (a new tab on a document first
converted, Back), after 5.2 to 6.6 s when a build nobody was watching had to be noticed by the idle
poll first (up to 5 s), and after 5.1 to 6.5 s on a page stuck by a crossing render (six runs): four
or five refreshes at the old generation, one stale after the report's mark, one current. The two
stale answers of the usual path are the server's stale entry and then the browser's own HTTP cache
(the pages carry `stale-while-revalidate`); with Chromium's cache disabled the same tab needed two
refreshes (r8 review, `builds-r8-sol-evidence/logs/http-cache-refresh.txt`). Plain loads of a page
after the poll got the new generation on the second load, 110 to 170 ms later, for the list, the
review page, the document page, the viewer and the inspector (`logs/convergence.txt`). A page that is
current makes no refresh on mount, on polls, or on a navigation to it, and nothing moves focus. After
a refresh, focus stays where it was, unless the focused element was removed (the notice's Build
button), and then it goes to `main`.

This covers, with one rule: a page loaded while the mark was pending (it shows its old generation),
a page stuck behind a render that a publication overtook, a new tab served the build-time page of a
document that was not converted then (generation 0), a publication by a build that was later
cancelled or interrupted, the audit's own publication, and a page shown from the router's client
cache (Back, Forward, a prefetch), which refreshes once after arriving when it is behind. A
navigation to a page that is current, or that shows no document, makes no refresh. Viewer and
inspector keys include the document version, so their manifest and chunk state resets after a
rebuild. Poll requests are aborted on unmount. A failed initial poll shows its error and that it
retries.

**What this guarantees, and what it does not.** A page never carries a generation newer than its
content, because the stamp and the files are one cache entry: content older than a page's generation
cannot be served. A page that is behind, whatever the reason, heals while it is open, as long as
renders finish: each report ends in a mark made after the saves that were under way, and a render
that still overtakes it is reported again 3 s later. Old content is served, with its old generation,
until the server has been told (the next poll: up to 5 s for a build nobody was watching), until the
stale entry has been read again, and, for the crossing above, until the page's third poll answer and
the reply to its report. The second window was short on the fixture (`logs/race-natural.txt`: 301 of
320 loads made within 60 ms of the poll were still the old page, every one with its old generation,
and none paired a generation with older content). After a build queued from the page reported done
(and the same poll already reported the final generation), the first load, 32 to 33 ms in, was still
the old page with its old generation, then every load was the final one (`logs/after-done.txt`, 5
builds). The window grows with the cost of reading a document. An open tab replaces the old page
at its next refresh; a page loaded in the window is behind, and refreshes the same way.

**A restart does not clear the cache.** Next keeps prerendered and regenerated pages on disk; only
its tag state is in memory. A restarted server has asked for nothing, so its first poll marks every
published document stale, and a page it served from before that is behind and refreshes.

## Files of a document built after the server started

`next start` indexes `public/` once, when it boots; a file added later is a 404 (measured: a first
build of fw9 under `next start` gave 404 for `/docs/fw9/manifest.json`, the page images and the
PDF). `next.config.ts` therefore has **fallback rewrites**: `/docs/:slug/:path+` and `/pdfs/:file` go
to `/api/files/docs/...` and `/api/files/pdfs/...` when, and only when, no static file matched
(`fallback` runs after the filesystem check, so files that existed at boot are still served by Next
itself, and a development server never reaches the route). The route (`src/lib/public-files.ts`)
reads the file from `public/` on every request:

- Only `public/docs/<slug>/...` of a `SAMPLE_DOCS` slug and `public/pdfs/<slug>.pdf`. The
  conversion in DATA_ROOT (`audit.json`, `layout/`, `trace/`) is not under `public/` and is not
  reachable.
- Every path segment must be a plain name (no `.`, `..`, empty, leading dot, separators, NUL or
  control characters); the extension must be one of html, json, css, js, webp, png, jpg, gif, svg,
  pdf, txt; the resolved real path (symlinks followed) must still be inside that document's real
  folder, and a file. Anything else is 404.
- Headers are the static ones: `immutable` at a versioned URL (`?v=`) of `pages`, `figures`,
  `chunks`, `assets`, `max-age=0, must-revalidate` for the rest of those and the entry JSON,
  `max-age=0` for the rest; plus `ETag` and `Last-Modified`, 304 for a matching `If-None-Match`, and
  HEAD.

## The interface

- **Documents list** (`DocumentsTable`): a status cell per row (built at a time, queued with its
  place, building with stage and a progress bar, failed with the error), a Rebuild button per
  row, and a link to the Builds page with the number of active jobs. On narrow screens the same
  status sits under the title and in the card.
- **Not converted** notice: a "Convert now" button in place of the command.
- **/builds**: the queue (running, then queued, with Cancel) and recent jobs (with Retry), live.
- **Accessibility**: every button has a name that includes the document; progress is a native
  `<progress>` with `aria-label`, `aria-valuetext` and visible text ("12 of 52 pages"); a
  `role="status"` `aria-live="polite"` region named "Build status" says "resnet: queued", "resnet:
  building", "resnet: built", "resnet: failed", "resnet: cancelled", only when a job's state changes,
  never per tick. It is not the page's only polite region: the viewer has its own, unnamed, for its
  announcements, so `/view/<slug>` has two with builds on. `scripts/ask-e2e.ts` reads and counts the
  viewer's own (the region beside its Document view toolbar), and fails if the page has any other
  polite region without a name. A button that is busy
  stays focusable (`aria-disabled`), and after Cancel or Retry focus moves to the affected row.

## Operator notes

```sh
cd web
bun run dev                          # builds are on in development
REFLOW_BUILDS=1 bun run start -p 3447   # or in a production build, explicitly
REFLOW_BUILDS_CONCURRENCY=2 ...      # two builds at once (default 1)
bun run docs:build fw9               # shows up in the page as a "cli" job
```

Build coordination requires Linux with pidfd support and `python3` version 3.9 or newer.
Python performs only standard-library process and file-lock operations. `build-docs.ts` finds its
helper, the web folder and the default DATA_ROOT from its own file, so
`bun /abs/path/web/scripts/build-docs.ts fw9` works from any folder. The Python converter
uses the main checkout's venv in a worktree, with the current checkout on `PYTHONPATH`.
Samples absent from a worktree are read from the main checkout. The build directory is trusted
local storage on one host. It must not be writable by untrusted users or shared across machines.
Do not delete or replace `coordination.lock` while writers are active.

Limits worth knowing:

- **A command-line build does not count against `REFLOW_BUILDS_CONCURRENCY`.** Only the page's own
  jobs are limited; the per-slug claim is the only thing that links the two.
- A page that was open when a build published is refreshed by the poll (`router.refresh()`), but only
  while that page's poll runs: a hidden tab updates when it is shown again.
- With builds off, nothing marks the cached reads stale: they follow the default cache life
  (regenerated in the background by a request more than 15 minutes after the read), across restarts.
- A page shown from the client cache (Back, Forward, a prefetched link) shows what was cached until
  its refresh arrives: a document page left while a build published showed its old 9 items on Back,
  then 8 within the next three seconds, once the refresh came back.
- The pages are static with builds on too, with the same `Cache-Control` as on main (see
  [The gate](#the-gate)). Behind a shared HTTP cache, that cache keeps serving the HTML it holds after
  a publication: each page then refreshes from its client once its poll shows it behind, through the
  RSC request, which a shared cache may hold as well. Builds are meant for a server that nothing
  caches in front of.
- A mark that Next never applies (its cache handler failed) leaves the pages that read the
  document behind until its next publication; they keep retrying every 5 s, and reporting, which
  marks again (at most every 3 s per document).
- A page behind its document refreshes about three times before it is current (the first two come
  back from the stale entry). Each refresh is one cached RSC request of the page (30 KB for a
  document page on the fixture).
- The converter swaps its own DATA_ROOT folder (the sidecars and traces `readPage` reads) just
  before the public swap's publication. A stop between the two leaves those reads unmarked until the
  next publication of that document (noted in the r5 safety review; unchanged).

## Verification of the r8 and r9 changes

Run on production builds (`next build --webpack`, `next start`) of exports of the branch (which
contains main since r9), with the fixture converter (`builds-r8-evidence/harness/fixture-reflow.py`)
standing in for `reflow`, so a publication changes what the page shows and says which one it was. The
scripts are in `builds-r8-evidence/harness/` and their logs in `builds-r8-evidence/logs/`;
`docs/handoff/reviews-2026-10-26/builds-r8-implementation.md` and `builds-r9-implementation.md` list
each with its result and what was not done.

- Unit tests (`bun test src`), typecheck, lint.
- Guard mutations in a scratch copy (`harness/guard-mutations.sh`, `logs/guard-mutations.txt`): the
  stamp read after the files, a refresh while one is in flight, a mark remembered before every one was
  asked for, the marks asked for first, `lowest` taking the highest, `behind` as less-than, a report
  that never marks again, that ignores `RENEW_AFTER_MS`, that is not behind, a page that reports at
  once, the profile `{ expire: 0 }`, a report read as the highest. The named test failed for each
  (12 of 12). The kinds of failure that only a production server shows are the control runs
  (`logs/expire-control.txt`, `logs/reload-control.txt`) and the crossing runs below.
- Static pages and gate (`static-check.sh`, `js-bytes.sh`, `gate-browser.ts`, `hydration-check.ts`):
  main, builds off and builds on, one build, three servers.
- The Ask browser harness (`scripts/ask-e2e.ts`) with builds off and on.
- A page loaded while a poll is held after marking (`race-fifo.ts`), natural timing (`race-natural.ts`),
  every page that shows a document after a publication (`convergence.ts`), the pages right after a
  page-queued build reports done (`after-done.ts`), and browser runs (`browser-checks.ts`) of the same
  window, a new tab on a document that was not converted at build time, an audit-only and a cancelled
  publication, Back, a current page, and two servers on one data root. Each browser run also asserts
  that the tab never loaded the page again, that every refresh answered 200, and that no poll carried
  a `?behind=` report.
- A publication that overtakes a render (`crossing-mark.ts`, with `crossing-trace.cjs` loaded into the
  server): before the fix a tab stayed behind for 30 s; after it, six runs healed in 5.1 to 6.5 s.

## Verification of the October 26 fixes

These describe `5c2505b` and earlier. The r8 changes replaced the acknowledgement, the proxy's
baseline header and the per-request island: the route classification (`◐`), the 84 bytes of the
island, and the two guard rows that name them (a poll acknowledging after it expires, and the
proxy's baseline) no longer apply.

Checks: `cd web && bun test src` (379 pass, 0 fail), `bun run typecheck`, `bun run lint`, `bun run
build` (every page `◐`, partial prerender; the API routes `ƒ`); Python `pytest -o pythonpath=src`
(1421 passed, 1 skipped), `tests/test_build_process.py` (8 passed) and `-m pages --quick` (631
passed, 6 skipped, 43 xfailed), with the main checkout's venv importing this checkout's `src`.

Guard sensitivity: each guard below was broken in a disposable copy of the checkout, and the named
test failed for every one (18 of 18).

| broken guard | failing test |
| --- | --- |
| dispatch checks the claim holder | dispatch never starts a queued job whose claim another job holds |
| adoption checks the PID; the start time (two mutations) | adoption needs exactly the PID and the start time the dispatcher recorded |
| the go byte follows the save | a worker runs only after its identity is in the record |
| the wrapper waits for the go byte | `test_worker_runs_its_command_only_after_the_go_byte` |
| the lock-free check counts free slots | with every slot busy … neither the timer nor a pump takes the lock (and two more) |
| a poll expires before it acknowledges | a poll never reports a generation before this server has expired it |
| a stop helper killed by a signal is run again | a stop helper killed while it has the tree frozen is run again |
| the helper is found from the script's own file | the command line works by absolute path from any folder |
| generation 0 is not acknowledged | a publisher that died mid-write is recorded by recovery, then expired |
| the stop helper ignores INT, TERM and HUP | `test_an_interrupted_stop_never_leaves_the_tree_frozen` |
| the lock-free check sees a dead job | the lock-free check sees a dead job whose claim a live build has already taken over |
| the proxy overwrites a baseline the request brought | on: every page is told what this server had expired when the request arrived |
| a publication that throws still counts | a publication that fails halfway still counts |
| the lock-free check returns early when no claim or publication exists | a dead job whose claim a finished takeover removed is still settled when a server starts (and the integration variant with real processes) |
| a failed startup step crashes a stopping script | SIGINT / SIGTERM while PUBLIC_NAMES is read ends the records as stopped, exits 130 / 143 and leaves nothing behind |
| a stopping script never finalizes | a stop during an audit keeps the document's claim until the audit's whole tree has exited |
| recovery counts a dead publisher's write | a publisher that died mid-write is recorded by recovery, then expired |

Runtime run: a copy of this checkout built with `next build`, two `next start` servers on one data
root (`REFLOW_BUILDS=1` on one, off on the other), headless Chromium with real clicks. The converter
and audit were a fixture that copies a prepared output (one fewer review item each time) and sleeps
as told; `python3` was a shim that logs each helper start with its parent PID.

| what | what was seen |
| --- | --- |
| Raw HTML, off and on, of `/`, `/docs/fw9`, `/view/fw9` | one `<main>` and one content tree in each; on adds 84 bytes (the `EnableBuilds` reference and its `published` map); off contains nothing of the builds |
| A document page loaded, focus put on "Read transcript" by Tab, 7 s | 0 refreshes; the same element still focused |
| Rebuild from the list, with a 4 s audit, the document page open in another tab | refresh 1 after the old audit's removal was expired (audit gone, 12 items), refresh 2 after the swap (11 items, while "Auditing the source PDF"), refresh 3 after the audit (the new audit shown, job done); each refresh followed a poll with a higher `published`; focus unmoved |
| Rebuild whose converter hangs after publishing, cancelled from `/builds` | the page showed the new output (10 items) while the build ran, and kept it after the cancel; `/docs/fw9` from the server: 10 |
| Two pages polling, idle, 12 s | 0 helper processes started by the server |
| One build hanging, one queued (concurrency 1), two pages polling, 5 s | 0 helper processes started by the server |
| A command-line build while the server was down (9 items), then a restart | the restarted server rendered the old 10 items (the cache survives a restart); the page's first poll expired it and the page showed 9 about 0.3 s later; a reload then made 0 refreshes |
| Leave the document page for `/view/fw9`, build, Back | 9 items from the client cache, then 8 after the navigation refresh |
| A page build running; `bun run docs:build fw9` | "-- fw9: skipped, already running as job … (ui)" |
| The server SIGKILLed (not its build), restarted, the build cancelled | the build still running after the restart, its claim held; Cancel stopped its whole tree and released the claim |

After the first refresh of a page loaded just after a restart, Chromium kept two of the prefetch
requests the refresh started open, so the page never reached `networkidle`. Replayed, those
requests answered in milliseconds, and identical prefetches raced against the first poll from
outside a browser all answered. The page itself showed the new content.

## Verification before the October 26 fixes

The results below describe earlier commits. The October 26 race and process checks are
`web/src/lib/builds/races.test.ts`, `web/src/lib/builds/process.integration.test.ts`, and
`tests/test_build_process.py`. Run them with `cd web && bun test src/lib/builds` and
`/home/doug/dev/reflow/.venv/bin/python -m pytest -o pythonpath=src -q tests/test_build_process.py`
from the repository root for the Python check.

Checks: `cd web && bun test src` (336 tests, 0 failing, of which 96 are new: record, claim,
queue, runner, restart recovery, cancel, the gate, the routes, the wording; the process helper tests
start real `sleep` processes and stop them by pid), `bun run typecheck`, `bun run lint`; Python
`pytest -o pythonpath=src` (1413 passed) and `-m pages --quick` (631 passed).

Follow-up (the two limits of the first version), production build, `next start`:

- `curl -i localhost:3448/builds` with `REFLOW_BUILDS` unset: `HTTP/1.1 404 Not Found`, body "Page
  not found"; `/builds/x` 404; `/api/builds` 404; `/` 200. With `REFLOW_BUILDS=1`: `/builds` 200.
- Unknown documents, production build, curl (status line, `<title>` of the body): `/docs/nope`,
  `/view/nope`, `/inspect/nope`, and `nope.json`, `NOPE`, `fw9%20`, `%E0%A4%A` on each: all `404`
  with the not-found page (title `reflow`). Before: `200` (and `500` for the malformed one). Known
  slugs `fw9`, `resnet`, `p17` on all three routes: `200`, titled with the document. The same on a
  server with builds off. `/`, `/review`, `/about`, `/docs/fw9/manifest.json`, `/pdfs/fw9.pdf`: `200`.
  `/api/source/nope/1` and `POST /api/ask/nope` were already `404`.
- With no `public/docs` at all, a server started, fw9 built from `POST /api/builds` while it ran: no
  restart, and `/docs/fw9/manifest.json`, `toc.json`, `review.json`, `index.html`, `pages/0001.webp`,
  `pdfs/fw9.pdf` answered 200 (404 before the build). `?v=740da4dbb44d` URLs got `public,
  max-age=31536000, immutable`; the same without `v` got `max-age=0, must-revalidate`. `audit.json`
  and `layout/0001.json` of the conversion answered 404.
- In headless Chromium, `/view/fw9` loaded the transcript and, under "Original pages", the page
  images (6 pages, 0 broken images; every `/docs/fw9/...` request 200). Screenshots
  `20-view-fw9-transcript-no-restart.png` and `21-view-fw9-original-pages-no-restart.png` in
  [`builds-runs/`](builds-runs/).
- After restarting the server (the files now existed at boot) the same URLs were served by Next's
  static handler with the same headers.

Browser run (production build, `REFLOW_BUILDS=1 bun run start -p 3447`, headless Chromium through
`verify-reflow-web`; builds went through a wrapper in `REFLOW_BUILDS_BUN` that sleeps before
starting `bun`, only so a build stays in view long enough to click it). Screenshots are in
[`builds-runs/`](builds-runs/):

| what | what was seen | screenshot |
| --- | --- | --- |
| Rebuild resnet, then fw9, from the list | resnet "Building / Starting" with an indeterminate bar, fw9 "Queued, next"; buttons read "Building…" and "Queued" and stay focusable (`aria-disabled`); live region said "fw9: queued." | `02-queued-and-starting.png` |
| Open `/builds` | the running and the queued job, each with Cancel; the finished ones under Recent | `09-builds-queue-running-and-queued.png` |
| Kill and restart the server (not the build) | the running job is still running (its process was found alive and still a build), the queued one still queued; nothing lost | `10-after-server-restart.png` |
| Cancel the queued fw9, then the running resnet | both end as "Cancelled"; the running one's whole process tree was gone (`ps`); live region said "fw9: build cancelled." / "resnet: build cancelled."; focus moved to the cancelled job's row in Recent | `12-running-resnet-cancelled.png` |
| Retry resnet | a new job, running; focus moved to its row; live region "resnet: building." | `13-after-retry-queued.png` |
| `bun run docs:build fw9` in a terminal while the server ran | a second row, "Started from the command line", stage "Publishing", then "Built just now, took 2 s" | `14-cli-build-visible.png` |
| `bun run docs:build resnet` while the page's resnet job ran | "-- resnet: skipped, already running as job … (ui)", exit 0, no second job | (terminal) |
| fw9 not converted: `/docs/fw9` with a "Build" button in the notice, press it | the notice showed "Building / Starting"; when the job finished the page turned into the converted document (6 pages, 12 warnings) without a reload, and focus was on `main` | `07b-…`, `08-doc-page-after-build.png` |
| Determinate progress | a `<progress value=7 max=12 aria-valuetext="7 of 12">` with "7 of 12" beside it. The builds were too fast to catch a real one in the browser (the job record showed `Reading pages 12/12`, `Rendering page images 1/12` in a poll), so this screenshot is **canned data** injected into the page's `fetch` to check the rendering | `19-determinate-progress-canned-data.png` |
| `NODE_ENV=production` without `REFLOW_BUILDS` (port 3448) | `GET`/`POST /api/builds` and `POST …/cancel` answer an empty 404; the list has no Builds link, no status, no Rebuild button (0 of each); `/builds` is a 404 (see the follow-up above) | `17-gate-off-list.png`, `18-gate-off-builds-page.png` |

Found and fixed during the run: the Rebuild button was clipped at 1280 px (the actions cell now
wraps), and focus did not reach the cancelled job's row (it was given to the row of the running
job, which was about to move).
