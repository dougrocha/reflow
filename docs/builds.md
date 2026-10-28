# Document builds in the web app

The owner can see every document build, start one from the documents list, watch its progress,
queue several, and cancel or retry them. A build started from the command line
(`bun run docs:build resnet`) shows up in the same list as one started from the page.

This is an operator tool: it spawns processes on the machine that runs the server, so it is **off
unless the server is a development server or `REFLOW_BUILDS=1`** (see [The gate](#the-gate)).
Nothing here calls `claude -p` or Claude Code.

## Quick start

```sh
cd web
bun run dev                               # builds are on in development
REFLOW_BUILDS=1 bun run start -p 3447     # or a production build, explicitly (never port 3000)
REFLOW_BUILDS_CONCURRENCY=2 ...           # two page builds at once (default 1)
bun run docs:build fw9                    # shows up in the page as a "cli" job
```

Requirements: Linux with pidfd support and `python3` 3.9 or newer (standard library only).
`build-docs.ts` finds its helper, the web folder and the default data root from its own path, so
`bun /abs/path/web/scripts/build-docs.ts fw9` works from any folder. In a worktree the converter
uses the main checkout's venv with the current checkout on `PYTHONPATH`, and samples missing from
the worktree are read from the main checkout.

## The build record

Everything lives under `<data root>/.builds/` (`web/.reflow/.builds/`, or
`$REFLOW_DATA_ROOT/.builds/`). `.reflow/` is gitignored and never served, and `.builds` is not a
document slug.

```
.builds/
  jobs/<id>.json        one file per job
  jobs/<id>.cancel      exists when a cancel was asked for
  claims/<slug>.json    the job that owns the document: {"job": "<id>"}
  publications.json     per document: its publication generation, and a write in progress
  coordination.lock     a kernel flock shared by every server and CLI writer
```

A job (`JobRecord`, `web/src/lib/builds/record.ts`):

| field | meaning |
| --- | --- |
| `id` | `<ms since epoch, base 36>-<8 random hex>`: sorts by time, safe as a file name |
| `slug` | a document from `SAMPLE_DOCS` |
| `who` | `ui` (queued by the page) or `cli` (`bun run docs:build`) |
| `state` | `queued`, `running`, `done`, `failed`, `cancelled`, `interrupted` |
| `stage`, `done`, `total` | the stage reflow is in ("Rendering page images") and its progress in pages or chunks; `total` is null when unknown |
| `enqueuedAt`, `startedAt`, `finishedAt` | epoch ms, null until they happen |
| `error` | one line, for `failed` and `interrupted` |
| `pid`, `pidStart` | the build script (`build-docs.ts`) and its start time from `/proc/<pid>/stat`, so a reused pid is not mistaken for it |
| `runnerPid`, `runnerStart` | the server that dispatched a page job, until the script's pid is recorded |
| `childPid`, `childStart` | the current converter or audit worker, recorded before it may run |

The queue order is not a separate file: it is the queued jobs sorted by `enqueuedAt`, then `id`.
Every file is written to `<name>.<pid>.tmp` and renamed over the target, so a reader sees the old
file or the new one; a file that fails to parse is skipped. History keeps the newest 50 finished
jobs.

The server and the CLI both write through `BuildStore` (`web/src/lib/builds/store.ts`). Every
decision that reads and changes shared state (enqueue, claims, dispatch, progress, cancel,
recovery) holds `coordination.lock` through `web/scripts/build-process.py`, which keeps a Linux
`flock` until its pipe closes. A writer that dies closes the pipe and so releases the lock; there is
no lease to expire. Do not delete or replace `coordination.lock` while writers are active. The
build directory is trusted local storage on one host: it must not be writable by untrusted users or
shared across machines.

## One build of a document at a time

`claims/<slug>.json` names the job that owns a document. Enqueue checks the current owner and
writes the new claim before the job record, in one transaction; a second enqueue of the same slug
returns the existing job with `created: false`. The claim stays while the job is queued, and while
its script or its recorded worker lives, so a converter that survives its killed script still
keeps the document. The runner checks the claim before dispatch, and the script checks the claim,
state, pid and start time before it adopts a job; a duplicate exits before it can start a converter.

## The runner

`web/src/lib/builds/runner.ts` runs the queue of `ui` jobs inside the Next server. One instance
lives on `globalThis`, and `web/src/instrumentation.ts` starts it at boot, so queued jobs run after a
restart even if nobody opens the page.

- **Concurrency**: `REFLOW_BUILDS_CONCURRENCY`, default 1. Free slots are filled from the front of
  the queue when a job is added or finishes, on each page poll, and on a one-second timer. Servers
  sharing a data root must use the same setting. A command-line build does not count against it.
- **No lock without work**: each pass first reads the record without the lock and takes it only if
  something would change (a job whose process is gone, a claim or publication left by a dead
  process, or a queued page job with a free slot). An idle server starts no helper process.
- **Spawn**: `nice -n 19 bun scripts/build-docs.ts <slug>` in `web/`, with `REFLOW_BUILD_JOB=<id>`.
  `REFLOW_BUILDS_BUN` overrides the `bun` executable. The slug, checked against `SAMPLE_DOCS`, is
  the only variable argument. The runner records the child's pid before releasing the transaction,
  so a child whose server died before that cannot adopt the job.
- **`build-docs.ts` does every build** and writes its progress, for the page and the CLI alike. With
  `REFLOW_BUILD_JOB` it adopts that job; without it, it creates one `cli` job per slug and takes
  their claims. Progress comes from `reflow convert-many --progress-json`: JSON lines on stdout such
  as `{"event":"progress","out":"<dir>","stage":"Rendering page images","done":12,"total":52}`,
  written to the job at most about four times a second.
- **Workers**: each converter and audit starts through a Python wrapper that waits until the script
  has recorded its pid and start time, then `exec`s (keeping both). A wrapper whose script died
  first gets EOF and exits without running anything.
- **Restart recovery**: a running job whose script and recorded worker are gone becomes
  `interrupted`, or `cancelled` if its cancel marker exists. A queued page job stays queued. A live
  recorded converter keeps its job active after its script dies, and Cancel can stop it.
- **Cancel** writes the marker in the same transaction as dispatch, so a queued job cannot slip into
  running. One CLI invocation shares one converter across its documents, so cancelling one of them
  stops every active document of that invocation; the UI says so beside the Cancel buttons.
- **Stopping a process tree**: the helper opens pidfds, checks each saved pid against its `/proc`
  start time, freezes the tree while it finds it, sends TERM and CONT, waits five seconds, then
  KILLs what is left, and waits for exit. Signals go through the pinned pidfds, so a reused pid is
  never hit. It does not defend against hostile process creation or daemonized descendants:
  workers must stop on TERM. The helper runs in its own session, ignores INT, TERM and HUP, and
  resumes anything it froze before it exits; if it is SIGKILLed, the caller runs it again.
- **A stop during startup** ends every record as "Stopped by <signal>", frees the claims and exits
  130 or 143. Any other failure exits 1.
- **Retry** is an ordinary enqueue of the same slug, allowed for `failed`, `interrupted` and
  `cancelled` jobs.

## API

All under `/api/builds`, JSON, `Cache-Control: no-store`. Errors are `{error: "<sentence>"}`.

| route | |
| --- | --- |
| `GET /api/builds/enabled` | `{enabled: boolean}`, 200 whether builds are on or off. It reads only the gate. |
| `GET /api/builds` | `{concurrency, active, recent, built, published}`. `active`: running jobs, then queued in order. `recent`: the 20 newest finished. `built`: the mtime of `public/docs/<slug>/manifest.json`. `published`: each document's publication generation. Optional `?behind=<slug>:<generation>,...` (see [After a build](#after-a-build)). |
| `POST /api/builds` `{slug}` | 202 `{job, created: true}`; 200 `{job, created: false}` when the slug is already queued or running |
| `POST /api/builds/<id>/cancel` | 200 `{job}`; 404 unknown job; 409 already finished |
| `POST /api/builds/<id>/retry` | 202 or 200 as above; 404; 409 when the job is not failed, interrupted or cancelled |

The page polls `GET /api/builds` every second while a job is queued or running (or for its first
ten polls while it is behind a publication), every 5 s otherwise, and not while the tab is hidden.
Polling rather than a stream: a CLI build is a file the server only sees by reading the directory
anyway, and a poll needs no connection cleanup, survives a server restart and reads at most about
70 small files.

## The gate

`buildsEnabled(env)` (`web/src/lib/builds/gate.ts`): `NODE_ENV === "development"` or
`REFLOW_BUILDS === "1"`, read on every request, never at build time. One production build serves
builds on or off.

- **Off**: every `/api/builds` route except `enabled` answers an empty 404, `/builds` is a 404, the
  runner does not start, and no build control renders.
- **On**: the Rebuild buttons, the status cells and the Builds page exist.
- **Every request**: `Sec-Fetch-Site`, when present, must be `same-origin` (`none` is allowed for
  `GET`); `Origin`, when present, must match the request's host; enqueue needs `application/json`
  and at most 1,000 bytes; `slug` must equal a `SAMPLE_DOCS` slug. Requests without
  `Sec-Fetch-Site` (curl, scripts) are accepted. This is not authentication: **do not set
  `REFLOW_BUILDS=1` on a server the public can reach**, since anyone who can reach the port can
  spend the machine's CPU.

`web/src/proxy.ts` gates `/builds` before anything renders, by rewriting to a path that does not
exist. A page cannot do this itself: under Cache Components it streams inside a `Suspense`
boundary, so the status is already 200 by the time it could call `notFound()`. The same proxy gives
a real 404 for `/docs/<slug>`, `/view/<slug>` and `/inspect/<slug>` when the slug is not in
`SAMPLE_DOCS`, or is malformed percent-encoding. It is a set lookup, and the published files
(`/docs/<slug>/<file>`) do not pass through it.

The pages read nothing per request for builds: they stay static, with the same `Cache-Control` as
with builds off. The root layout wraps the content in a client `BuildsProvider`, which asks
`GET /api/builds/enabled` once after hydration. Off, that is all it does; on, the controls appear
and polling starts. With builds off, each page still carries the provider's client code (about
3.6 KB gzip) and one probe request per load.

## After a build

What a page shows changes when a build **publishes**, not when it finishes. The public swap of
`public/docs/<slug>`, the source audit (`audit.json`) and the removal of the old audit before a
conversion are each a publication. `build-docs.ts` runs each through `BuildStore.publish`: it marks
the document as publishing in `publications.json`, does the write, then adds one to the document's
generation, whatever the job then becomes. A write that throws still counts. If the script dies
halfway, recovery adds the generation once the job's processes are gone.

**Stamped reads.** `web/src/lib/docs-data.ts` has two reads, `readDocument(slug)` and
`readPage(slug, page)`. Each is one `"use cache"` entry tagged `doc:<slug>` that reads the
document's generation **before** its files and returns it with them, so a read's generation is never
newer than its content. Every page that shows a document renders `RenderedFrom`, which puts
`{slug: generation}` into the page (the lowest, when a page read a document twice).

**The poll.** `GET /api/builds` returns `published`, each document's current generation, and marks
the cached reads of every document whose generation changed since this server last asked as stale
(`revalidateTag("doc:<slug>", "max")`). What it has marked is kept in the server's memory, so each
server on a shared data root marks every publication itself, and a restarted server marks every
published document on its first poll. The cache itself survives a restart.

**The page** (`Freshness`, `web/src/lib/builds/view.ts`) compares the generations it rendered with
`published`. While one differs it calls `router.refresh()`, at most once per poll answer, once after
a client navigation, and never while a refresh is in flight. After a refresh focus stays where it
was, or goes to `main` if the focused element was removed. A current page never refreshes.

**Re-marking a stuck page.** Next compares a mark with the time a cache entry was *saved*, not with
when its data was read. A render that read publication A and is still running when B is published
and marked saves A's page after the mark, and Next takes that entry as fresh: refreshes keep getting
A. So after three poll answers in a row that find it behind (`STUCK_POLLS`), the page sends
`?behind=fw9:154`, the generations it rendered. The server treats this as untrusted input (known
slugs, whole numbers, at most 100 pairs) and marks a document again when a page reports a
generation below the published one, at most once every 3 s per document (`RENEW_AFTER_MS`). A page
that is only waiting normally becomes current before its third answer and never reports.

**Why stale, not expired.** With `{ expire: 0 }`, the next request is a blocking miss, and Next
answers an RSC refresh of a prerendered page that meets a miss with an empty 404; the router then
reloads the whole page, losing focus and scroll. With `"max"`, the stale entry is served while Next
reads the new one, and the page asks again at its next poll. `web/src/lib/builds/system.test.ts`
fails if the poll marks with anything but `doc:<slug>` and `"max"`.

Measured on 2026-10-26 on a production build with a fixture converter: an open tab already polling
quickly was current 2.0 to 2.1 s after a publication; one that first had to notice a build at the
idle pace, 5.2 to 6.6 s; one stuck behind an overtaking render, 5.1 to 6.5 s (six runs). A page
behind its document typically makes three refreshes (the first two answered from the stale entry
and the browser's HTTP cache), each one cached RSC request (about 30 KB for a document page).
Plain loads after the poll had the new generation from the second load, 110 to 170 ms later. No
load ever paired a generation with older content.

## Files of a document built after the server started

`next start` indexes `public/` once at boot; a file added later would be a 404. `web/next.config.ts`
therefore has **fallback rewrites**: `/docs/:slug/:path+` and `/pdfs/:file` go to
`/api/files/docs/...` and `/api/files/pdfs/...` only when no static file matched. The route
(`web/src/app/api/files/[kind]/[...path]/route.ts`, logic in `web/src/lib/public-files.ts`) reads
the file from `public/` on each request:

- Only `public/docs/<slug>/...` of a `SAMPLE_DOCS` slug and `public/pdfs/<slug>.pdf`. The
  conversion in the data root (`audit.json`, `layout/`, `trace/`) is not reachable.
- Every path segment must be a plain name; the extension one of html, json, css, js, webp, png,
  jpg, gif, svg, pdf, txt; and the real path (symlinks followed) a file inside that document's
  folder. Anything else is 404.
- Headers match the static ones: `immutable` for a versioned URL (`?v=`) under `pages`, `figures`,
  `chunks` or `assets`, `max-age=0, must-revalidate` for the rest of those and the entry JSON,
  `max-age=0` otherwise; plus `ETag`, `Last-Modified`, 304 and HEAD.

## The interface

- **Documents list** (`DocumentsTable`): per row a status (built at a time, queued with its place,
  building with stage and progress bar, failed with the error) and a Rebuild button, plus a link to
  the Builds page with the number of active jobs. On narrow screens the status sits under the title.
- **Not converted** notice on a document page: a **Build** button and the build status in place of
  the command.
- **`/builds`**: the queue (running, then queued, with Cancel) and recent jobs (with Retry), live.
- **Accessibility**: every button's name includes the document; progress is a native `<progress>`
  with `aria-label`, `aria-valuetext` and visible text ("12 of 52 pages"); a polite live region
  named "Build status" announces state changes ("resnet: queued", "resnet: built"), never ticks. A
  busy button stays focusable (`aria-disabled`); after Cancel or Retry focus moves to the affected
  row. The viewer has its own unnamed polite region, so `/view/<slug>` has two with builds on;
  `scripts/ask-e2e.ts` fails if a page has any other polite region without a name.

## Known limits

- **Recovery needs an open polling page.** A stale document heals only while a page showing it is
  open and polling: a hidden tab updates when shown again, and a document no page has open stays as
  it is until one does. A program that loads the HTML without polling is not repaired.
- **The 3 s re-mark limit is per process.** Each server keeps its own marks and its own
  `RENEW_AFTER_MS` clock; two servers on one data root each mark every publication.
- **Recheck the overtaking-render case after a Next upgrade.** The re-mark depends on how Next
  compares a mark with an entry's save time. The production check for it, `crossing-mark.ts`, is
  not in the tree: it is in git at commit `627c0b3`, under
  `docs/handoff/reviews-2026-10-26/builds-r8-evidence/harness/` (`setup.sh` builds the scratch
  export with the fixture converter `fixture-reflow.py`, `crossing-trace.cjs` is loaded into the
  server to hold one read of fw9's manifest, and `lib.ts` has the helpers). Restore it with
  `git show` and rerun it after any Next upgrade.
- With builds off, nothing marks the cached reads stale: they follow the default cache life
  (regenerated in the background by a request more than 15 minutes after the read).
- A page shown from the client cache (Back, Forward, a prefetch) shows what was cached until its
  refresh arrives.
- Behind a shared HTTP cache, that cache keeps serving the HTML and RSC responses it holds after a
  publication. Builds are meant for a server with no cache in front of it.
- A mark Next never applies (its cache handler failed) leaves the pages behind until the next
  publication; they keep reporting, which marks again at most every 3 s.
- The converter swaps its data-root folder (the sidecars and traces `readPage` reads) just before
  the public swap's publication. A stop between the two leaves those reads unmarked until the
  document's next publication.

## Testing

```sh
cd web
bun test src/lib/builds          # record, claims, queue, runner, recovery, cancel, gate, routes,
                                 # races (races.test.ts) and real processes (process.integration.test.ts)
bun run typecheck && bun run lint
cd .. && .venv/bin/python -m pytest -o pythonpath=src -q tests/test_build_process.py   # the Python helper
```

For a manual check, run a production build with `REFLOW_BUILDS=1 bun run start -p 3447` and use the
`verify-reflow-web` skill: rebuild from the list, queue a second document, cancel and retry from
`/builds`, run `bun run docs:build <slug>` in a terminal while the server runs (it appears as a
`cli` job; one for a slug already queued or building prints "skipped, already running as job ..."), and kill
and restart the server while a build runs (the job keeps running and keeps its claim). With
`REFLOW_BUILDS` unset, `/builds` and `/api/builds` must answer 404 and the list must show no build
controls.
