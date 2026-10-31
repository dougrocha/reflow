# Fast iteration in parallel worktrees

Research at `5227363`, 2026-10-30. Two investigators measured each case on their own, in T3
worktrees and in fresh `git worktree add` checkouts: **S** is gpt-6.1-sol and **F** is
claude-fable-5-1. A third pass, by S, reviewed this merge adversarially. Other agents ran tests
the whole time (1-minute load 2–11 on 12 logical CPUs). Where the two investigators' numbers
differ, both are given. Each number below is for one agent; nobody measured 16 agents at once.
The proposed issues are filed under tracker #175.

Representative documents: `resnet` (12 pages, columns, tables, figures) and `p17` (142 pages,
scanned, OCR). The edits were one-line probes: `render/` CSS, `analyze/headings.py`, and
`extract/parallel.py`.

## Today, target, and the change that gets there

| Case | Today (fresh / warm) | Where the time goes | Target | Change |
| --- | --- | --- | --- | --- |
| 1. Fast suite | S: 74 s fresh, 84–103 s warm. F: 114 s warm. The venv is shared, so fresh costs the same as warm | One process, CPU-bound. The top 15 tests are real conversions and take 55 s (`test_pageplan.py`, `test_parallel.py`, `test_assist.py`, `test_label_assist.py`, `test_passages.py`) | < 60 s | #6 |
| 2a. `--quick -k resnet` after a CSS edit | S: 14 s. F: 21 s. An unchanged repeat takes 1.6 s | `test_mark_layer.py`'s module fixture converts **15 documents** whatever `-k` selects (`tests/pages/test_mark_layer.py:21-34`) | < 10 s | #1. Running `test_pages.py` alone stands in for the result: resnet 2.2 s (F) or 5.3 s (S), p17 9.6 s (F) |
| 2b. Same, after an `analyze/headings.py` edit | S: 14 s. F: about 21 s | Same as 2a. Extraction survives *this* edit, but not every `analyze/` edit, because extraction imports `analyze.geometry` and `analyze.text_quality` | < 10 s | #1 |
| 2c. Same, after an `extract/parallel.py` edit | S: 22 s. With `test_pages.py` alone, p17 takes 15 s (F) | Same as 2a, plus extraction for all 15 documents | < 20 s | #1 |
| 3a. Viewer after a renderer edit | No documents in a fresh worktree. In a warm one, `build-docs resnet` takes 2.5–4.1 s and **p17 takes 52 s** (F), and **the browser kept showing the old text** (S) | `build-docs.ts` runs a full CLI conversion with page images and no stage cache. The publication version hashes only the model (`src/reflow/output.py:178-179`), and versioned chunks are cached as immutable for a year (`web/next.config.ts:46-53`) | < 30 s, and correct | #2 fixes the stale page, #3 provides documents, and #8 and #9 speed up the rebuild |
| 3b. Viewer after a viewer edit | 0.09 s (HMR) | — | — | Already fine |
| 4. `typecheck && lint` | 8.8–9.6 s / 6.2–7.2 s | tsc about 5 s, eslint about 3 s | < 60 s | Already fine |
| 5. Setup of a fresh worktree | `git worktree add` 0.3 s, `bun install` 0.35–0.42 s (hard links from bun's cache), `next dev` ready in 2.7 s, first route 1.4–2.4 s, first conversion 3–10 s | Nothing is slow; the documents are missing | < 60 s | #3 |

So cases 3b, 4 and 5 already meet the target, and case 2 meets it on unchanged repeats. Three
problems remain:
- An edit pays for 14 unrelated documents (case 2).
- The fast suite takes more than a minute (case 1).
- A new worktree's viewer has no documents, and after a rebuild it can show stale output
  (case 3a).

The single-agent numbers say nothing about 16 agents at once. A single fast-suite run already
uses about 83 CPU-seconds, so 16 of them exceed what a 12-core machine can do in a minute (see #5).

## Findings

**The page-check cache key.** The key hashes every file under `src/reflow`
(`tests/pages/corpus.py:207-220`), plus the tool versions, the PDF, OCR availability and the
excerpt pages (`:359-366`). So any edit, including CSS, misses every whole-conversion entry.
Four stages, not two, survive through `reflow.stagecache`: ingest, OCR, extract and the
tag/link page reads (`src/reflow/stagecache.py:1-21`). Each stage is keyed on the import
closure of its entry modules. Measured closures: ingest 8 modules, OCR 8, extract 23, page
reads 8.

**Those closures are narrow only because the scanner has holes.** Scratch examples confirmed
two:
- The scanner doesn't follow relative imports (`stagecache.py:66`).
- It doesn't follow a parent package's own imports (`:86-89`).

If the scanner followed parent packages, every stage closure would grow to 56 modules,
including `analyze/headings.py` and `render/html.py` (S, read-only traversal). Then a renderer
edit would invalidate extraction too. So making the keys sound requires untangling the package
imports first. Otherwise the keys get sound but stop surviving any edit.

The keys miss other inputs too:
- They don't hash non-Python resources.
- OCR keys on tool version strings, not on traineddata, configuration or `TESSDATA_PREFIX`
  (`stagecache.py:132-148`).
- OCR and page reads key on the *original* PDF, not on the identity of the working PDF they
  actually parse (`stagecache.py:237-239`, `extract/pagecontent.py:303-310`).

The one dynamic import (`ocrmypdf`) is covered by `tool_versions`.

**Splitting the key further.** The analyze stage gains little from its own key: its closure
is 65–73 of the 83 modules. The real gain is reusing the model when only rendering changed.
That needs **two identities**:
- A **model key**. It covers the upstream artifacts, the code and resources that build the
  model, the semantic options and the tool versions.
- A **render key**. It covers the model key plus `render/` and `output` code, the
  `render/templates/*` and `viewer/*` files, and the image settings.

An analysis or extraction edit invalidates the model. A render edit invalidates only the render
key. The render closure alone cannot validate a saved model: `document.json` stores schema,
metadata, pages and tree, but no provenance or options (`model.py:435-450`). Any saved output
whose identity can't be proved is rejected.

**Re-rendering from a saved model (#105).** #105 is still an open issue with no code. Its
design reuses the model only when the *whole* converter hash is unchanged, so a renderer edit
would still reconvert. A scratch replay loaded resnet's `document.json`, rebuilt the figure
sizes from the WebP headers, and called `render_html`. In 0.1–0.14 s it produced index,
chunks, toc and manifest **byte-identical** to a full conversion. That proves it works on
resnet, not in general.

Missing pieces:
- the model and render keys above;
- a persisted figures map, held only in memory today (`analyze/enrich.py:506-512`);
- a publish step that needs no `Backbone` (`output.py:150-195`).

#9 builds on #105 rather than adding a second mechanism.

**How a worktree's viewer gets documents.** `DOCS_ROOT` is fixed at `<cwd>/public/docs`
(`web/src/lib/docs-data.ts:42`). `REFLOW_DATA_ROOT` moves only `.reflow`
(`web/src/lib/builds/paths.ts:8-10`). Symlinks and hard links to main are unsafe, because
nothing makes a symlink read-only:
- `build-docs.ts` deletes `audit.json` and replaces public output
  (`web/scripts/build-docs.ts:92-101, 277-285`), so a worktree's rebuild would overwrite
  main's documents.
- Main's `.reflow/.builds` holds build records with live PIDs and queued jobs
  (`paths.ts:12-14`). A worktree that shares or copies them can dispatch main's queued jobs or
  kill main's build processes (`store.ts:173-195, 233-237`, `proc.ts:47-63`).

The right tool is a **reflink seed of the published documents only**:
- Copy `web/public/docs` and the per-document data in `web/.reflow`, and leave out `.builds`,
  claims, queues, locks and temporary output. The worktree starts with empty build state of
  its own.
- `/home` and `~/.t3` are btrfs. A reflink seed of the 1.6 GB and 2.4 GB trees took 0.3 s and
  0.7 s (F) and costs no disk until a file changes.
- Copy each document as a unit and skip any document main is rebuilding, because a recursive
  copy of a changing tree is not a snapshot.
- Where reflinks fail (EXDEV, for example to `/tmp`, which is tmpfs), copy only the documents
  the user asks for, or none. Never fall back to symlinks.

Main's output is a baseline, not the truth for another branch's renderer. A seeded document
stays main's output until the worktree rebuilds it. The bootstrap must say so.

**`node_modules` and `.next`.** Turbopack rejects a symlinked `node_modules`. Worktree
`t3-6307933a` has one, and its `.next` is 32 KB, so it never compiled. A real `bun install`
takes 0.35 s, and 93% of its files are hard links into bun's cache, so the 800 MB is mostly
shared. `.next` (160–515 MB) belongs to each worktree and can be deleted at any time; a warm
`.next` did not start faster.

**`.worktreeinclude` and T3 Code.** The installed T3 Code has no `.worktreeinclude` support.
It creates worktrees with a plain `git worktree add`, and `app.asar` never mentions the file.
The repo doesn't have one either. T3's hook is a project script with `runOnWorktreeCreate:
true`; with `async: false` it holds the agent until setup finishes. The hook runs in the
worktree's path. The reflow project registers no scripts today. Copying gigabytes per worktree
would be the wrong tool anyway.

**Running things over and over.**
- *Concurrent writers.* The whole-conversion cache publishes with a temp directory and a
  rename (`corpus.py:230-253, 429-474`). The stage cache names its temp file only by key and
  PID (`stagecache.py:297-302`), but `convert_many` runs documents on threads
  (`convert.py:298-325`). So two threads converting the same source share one temp file, and
  one can rename it while the other is still writing. Neither cache has a per-key lock, so
  agents convert the same thing twice. A rename or a prune can also remove an entry while a
  reader opens it. This comes from reading the code; nobody ran a stress test.
- *Eviction.* The caches keep 8 versions per slug (`corpus.py:73`) and 3 per PDF per stage
  (`stagecache.py:38`), shared by 16 or more worktrees.
  - Churn: 175 of about 416 whole-conversion entries were created in 3 hours. A resnet entry
    made at 10:39 was gone by 10:44, and a `naca` entry vanished mid-scan, which inside a test
    is a `FileNotFoundError`.
  - Debris: pruning skips dot-names (`corpus.py:470-471`), so 132 leftover `.tmp-<pid>` dirs
    from killed runs hold 2.4 GB.
  - Sizes: the page-check caches take about 17 GB (11 full + 2.6 quick + 3.2 stages).
    `reflow-golden` and `reflow-golden-quick` take another 9.2 GB. They are complete conversions from before the rename to page checks (`210df5d`, #75), and no code reads them. The `REFLOW_GOLDEN_*` env aliases point at the parent directory, not these folders (`tests/pages/corpus.py:57, 70-72`). Both were deleted by exact path on 2026-10-30; every `reflow-page-checks*` folder was left alone.
- *Workers.* The harness starts up to 6 document workers (`corpus.py:442-445`), and the CLI
  defaults to CPU count minus 2 (`convert.py:43-45`). With 16 agents, every one of them claims
  the whole machine. Adding xdist without a budget makes this worse.
- *Dev servers and browsers.* Four servers were already listening between 3000 and 3999.
  `bun dev` is a bare `next dev` (`web/package.json:6`). The `verify-reflow-web` helper already
  reads `REFLOW_PORT`, but every checkout defaults to CDP port 9333 and `/tmp/reflow-verify`
  (`scripts/env.sh:5-9`). Its skill says parallel runs must override both. `build-docs.ts`
  cleans up its worker trees on signals (`:206-262`). A dev server left over from a finished
  agent is the likely zombie.
- *Parallel guarantees.* `verify-parallel-conversion` requires `SameAsSerial`, `StageQuiet`
  and `PublishedWhole`. For any change to a covered file, it also asks for a model and
  coverage-record review, checks on the new paths, and `verify-parallel selftest`. It says
  a green run alone is not enough (`SKILL.md:179-180, 245-258`). Its checks leave out
  `stagecache`, so cache changes need their own checks: hits against misses, cold runs against
  cached ones, and contention.

## Owner's claims

| Claim | Verdict |
| --- | --- |
| The page-check cache is shared from main's `.pytest_cache` (about 25 GB) | True. 25 GB total, of which 17 GB is page checks and 9.2 GB is `reflow-golden*` |
| `code_hash()` hashes all of `src/reflow`, so CSS invalidates every conversion | True, measured. Edits under `web/` don't count |
| Only OCR and extraction survive | Partly. Ingest and the tag/link page reads survive too, but only because the closure scanner has holes (see Findings) |
| `public/docs` and `.reflow` exist only in main | Mostly. A fresh worktree shows "Not converted yet". A few T3 worktrees have their own small builds. `web/.gitignore:44-45` also ignores the generated docs |
| Each worktree needs its own 800 MB `node_modules` and 500 MB `.next` | Partly. It needs a real `node_modules`, but that is mostly hard links (about 50 MB of real disk). `.next` is 160–515 MB and disposable |
| T3 Code honours `.worktreeinclude` | False. Use T3's `runOnWorktreeCreate` script hook |

## Proposed issues, ranked

| # | Issue | Size | Risk | Saving |
| --- | --- | --- | --- | --- |
| 1 | `test_mark_layer` prepares only the documents its selected tests need. That includes the aggregate test at `:58-64`, which needs three documents. A collection test pins it. Keep the separate `--quick -k queue` gate: `-k resnet` selects no queue-cap test today and shouldn't | S | Low | Case 2: 14–22 s down to an estimated 2–10 s; less cross-worktree eviction |
| 2 | Version published output by its rendered content and assets, not only the model, and add a warm-browser rebuild test | S/M | Medium | Case 3a shows the change at all. This is a correctness fix |
| 3 | `scripts/worktree-setup`, registered as T3's `runOnWorktreeCreate` hook (`async: false`) and documented in AGENTS.md. It runs `bun install --frozen-lockfile` and reflink-seeds published documents only, as described in Findings (no symlink fallback, fresh local build state). It also adds a `dev` launcher that picks the port at startup, retries on collision, passes it to `next dev`, and records PID and start time. It isolates the CDP port and verify dir for `verify-reflow-web` too | M | Medium | Case 5: a worktree has documents in about 2 s, with no port or browser collisions |
| 4 | Cache coordination: unique temp names per writer, a per-key lock with a recheck after acquiring it, removal of corrupt entries that is safe for readers, an LRU byte budget with age instead of a count per slug, pinning of entries in use, a sweep of `.tmp-<pid>` dirs whose PID is dead, and contention tests. (The stale `reflow-golden*` folders are already deleted.) | M | Medium | Stops duplicate conversions and missing entries mid-test; frees 2.4 GB. Prerequisite for #8 |
| 5 | Worker budget for the whole machine: a shared cap on conversion workers across agents (harness, CLI, xdist), plus an acceptance measurement with several agents at once | M | Medium | Makes the single-agent targets hold under real load. Not measured |
| 6 | Fast suite under a minute: try `pytest-xdist` within #5's budget; share converted output only between tests that use the *same* configuration, and keep the independent serial, pooled and convert-many runs that the equivalence tests compare. Note that xdist fixtures are per worker | S/M | Medium | Case 1: 74–114 s down to an estimated 30–50 s for one agent. Not measured |
| 7 | Make the stage keys sound. First untangle the package imports so the stage closures stay narrow. Then follow relative and parent-package imports, hash non-Python resources, chain the upstream artifact identity, add the OCR data, config and `TESSDATA_PREFIX` to the keys, fail closed on dependencies the scanner doesn't support, and add a boundary test that pins each closure | M/L | Medium | Closes today's stale-output holes. Prerequisite for #8 and #9 |
| 8 | CLI `--stage-cache DIR`, passed by `build-docs.ts` under `next dev`; give the untimed passes in `convert.py:74-91` a `Run.step`. Needs #4 and #7, plus the full `verify-parallel-conversion` procedure | S/M | Medium | p17 viewer rebuild: 52 s down to about 25 s (estimate) |
| 9 | Render from a saved model, built on #105: model and render keys, a persisted figures map, publish without a `Backbone` (keeping staged publication, image completion and prefetch cleanup, `convert.py:69-100`), `reflow rerender`, and a render-stage cache in the harness. Needs #7, #10, and the full `verify-parallel-conversion` procedure | M/L | High | Render edits: p17 quick check 9.6 s to about 2 s; viewer rebuild 52 s to about 10 s (estimates) |
| 10 | Cache equivalence check. Bypass the whole-conversion cache on both sides, enable the stage cache on one, and compare outputs, excluding only known nondeterminism such as `working.pdf`'s `/ID` and timing files. Run it on targeted invalidation cases before #9 merges, and after merges on main | M | Low | Catches a stale stage entry that the guards missed |

Order of work: #1, #2 and #3 are independent and fix most of what agents feel today. #4 and #5
matter as soon as many agents share the machine and the cache. #7 must land before #8 or #9,
and #10 before #9.

Not measured: the xdist speedup, the savings for #1 (final form), #8 and #9, behaviour with
16 agents at once, and large scanned documents other than p17.

## Several agents at once (#180)

Measured on 2026-10-30 at `1378ff1` (before) and with the machine's worker budget
(`reflow.budget`, 10 slots on 12 logical CPUs). Each agent ran `-m pages --quick` with a cold
conversion cache of its own and a reflink copy of one warm stage cache, which is an agent's run
after an edit to analysis or rendering code on its own branch (`scripts/bench_agents.py`). The
agents shared no cache key. Two rounds per side, before and after alternating; the times are
each round's median agent, in seconds.

| Agents at once | Before | With the budget |
| --- | --- | --- |
| 1 | 58.0, 58.5 | 63.0, 59.5 |
| 4 | 113.8, 108.9 | 99.6, 98.3 |
| 8 | 240.4, 234.3 | 208.9, 214.4 |

The work is CPU-bound, so no budget makes 8 agents as fast as one: the machine has the same
cores. What the budget removes is oversubscription. Before, each agent started up to 6 document
processes, 48 for 8 agents; with it, all of them share 10, plus at most one per agent that has
none (a lease never waits, so no agent waits for another's whole run). That makes each agent
9–13% faster at 4 and 8 agents and leaves a lone agent as fast as before.

The targets in #175 are for one agent. Under load they stretch by the agent count over the
cores: at 8 agents a quick run takes about 3.6 times as long as alone, so a 10 s quick check
alone would take about 35 s (inferred from the whole quick run, not measured with `-k`).
The fast suite was not measured with several agents; its conversions call `convert` with fixed
`jobs` and are outside the budget until #181 sizes xdist by it.
