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
  coordination.lock    a kernel flock shared by every server and CLI writer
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
| `revalidatedAt` | when the web app expired the document's cached data after the job finished |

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

History keeps the newest 50 finished jobs after cache invalidation. A successful job awaiting
invalidation is retained regardless of that limit. The 20 records displayed in Recent do not
limit the pending invalidation work.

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

- **Concurrency**: `REFLOW_BUILDS_CONCURRENCY`, default 1. Whenever a job is added, one finishes, or the
  runner starts, it fills the free slots from the front of the queue. An unreferenced one-second
  timer also recovers and pumps, so a surviving build can finish after a server restart without
  needing a browser poll. Every server uses the same transaction to count running jobs and reserve
  slots before spawn. Servers sharing a data root must use the same concurrency setting.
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
- **Retry** (`POST /api/builds/<id>/retry`): only for `failed`, `interrupted` or `cancelled`. It is
  an ordinary enqueue of the same slug, so it makes a new job (or returns the one already queued or
  running).

## API

All under `/api/builds`, JSON, `Cache-Control: no-store`.

| route | |
| --- | --- |
| `GET /api/builds` | `{ concurrency, active: Job[], recent: Job[], built: { [slug]: epoch ms \| null } }`. `active` is running jobs, then queued jobs in order; `recent` is the 20 newest finished. `built` is the modification time of `public/docs/<slug>/manifest.json`. |
| `POST /api/builds` `{slug}` | 202 `{job, created: true}`; 200 `{job, created: false}` when the slug is already queued or running |
| `POST /api/builds/<id>/cancel` | 200 `{job}`; 404 unknown job; 409 already finished |
| `POST /api/builds/<id>/retry` | 202/200 as above; 404; 409 when the job is not failed, interrupted or cancelled |

Errors are `{error: "<sentence>"}`.

### Polling, not SSE

The page polls `GET /api/builds`: every second while a job is queued or running, every 5 s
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

- Off: every `/api/builds` route answers an empty **404**, `/builds` is a real **404** (see below), `instrumentation.ts` does not start the runner, and no button, status or link is rendered.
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

On the other pages the gate is a small async server component (`BuildsGate`) in a `Suspense`: it calls
`connection()`, so the check happens per request, outside the prerendered shell.

## After a build

The cached readers in `src/lib/docs-data.ts` (`"use cache"`) are tagged `doc:<slug>`. When
`GET /api/builds` sees a finished `done` job that has no `revalidatedAt` it calls
`revalidateTag("doc:<slug>", { expire: 0 })`, so the next render reads the new files, and writes
`revalidatedAt`. This happens in a request, not in the runner, because `revalidateTag` needs one; it
also covers a CLI build that finished while the server was running. The page then calls
`router.refresh()` when it sees a job finish, so the open document or list shows the new output
without a reload. All enabled site and workspace pages share one provider, including already
converted documents. Refresh detection compares publication timestamps rather than the limited
recent history or announcement age. Viewer and inspector keys include the document version,
so their existing manifest and chunk state resets after a rebuild. The initial poll refreshes
once after pending invalidations have been processed. Poll requests and focus timers are
cancelled on unmount. A failed initial poll shows its error and automatic retry status.
A server restart also clears the cache.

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
  `<progress>` with `aria-label`, `aria-valuetext` and visible text ("12 of 52 pages"); one
  `role="status"` `aria-live="polite"` region per page says "resnet: queued", "resnet: building",
  "resnet: built", "resnet: failed", "resnet: cancelled", only when a job's state changes, never per
  tick; a button that is busy stays focusable (`aria-disabled`), and after Cancel or Retry
  focus moves to the affected row.

## Operator notes

```sh
cd web
bun run dev                          # builds are on in development
REFLOW_BUILDS=1 bun run start -p 3447   # or in a production build, explicitly
REFLOW_BUILDS_CONCURRENCY=2 ...      # two builds at once (default 1)
bun run docs:build fw9               # shows up in the page as a "cli" job
```

Build coordination requires Linux with pidfd support and `python3` version 3.9 or newer.
Python performs only standard-library process and file-lock operations. The Python converter
uses the main checkout's venv in a worktree, with the current checkout on `PYTHONPATH`.
Samples absent from a worktree are read from the main checkout. The build directory is trusted
local storage on one host. It must not be writable by untrusted users or shared across machines.
Do not delete or replace `coordination.lock` while writers are active.

Limits worth knowing:


- **A command-line build does not count against `REFLOW_BUILDS_CONCURRENCY`.** Only the page's own
  jobs are limited; the per-slug claim is the only thing that links the two.
- A page that was open when a build finished is refreshed by the poll (`router.refresh()`), but only
  while that page's poll runs: a hidden tab updates when it is shown again.

## Verification before the October 26 fixes

The results below describe earlier commits. The October 26 race and process checks are
`web/src/lib/builds/races.test.ts`, `web/src/lib/builds/process.integration.test.ts`, and
`tests/test_build_process.py`. Run them with `cd web && bun test src/lib/builds` and
`/home/doug/dev/work/reflow/.venv/bin/python -m pytest -o pythonpath=src -q tests/test_build_process.py`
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
