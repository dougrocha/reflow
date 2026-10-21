# Phase next: implementation units against the synthesized design

Companion to `design.md`. Every unit works in its own git worktree branched from
`feat/table-evidence` (plus every earlier batch, merged `--no-ff`), and only edits the files it
owns. Units in one batch are parallel-safe: their owned files are disjoint, or the shared file is
named with the region each unit may touch and a merge order.

Commands (from the worktree root unless stated):

- fast suite: `/home/doug/dev/work/reflow/.venv/bin/python -m pytest -o pythonpath=src -q`
- page checks (from the main checkout, `/home/doug/dev/work/reflow`, after the merge):
  `/home/doug/dev/work/reflow/.venv/bin/python -m pytest -o pythonpath=src -q -m pages -k <slug>`
- web: `cd web && bun run typecheck && bun run lint` (`bun run build` where the brief says)

Ground rules from `phase-next-plan.md` apply (conventional commits, no attribution, no installs,
scaffolds lose their `raise NotImplementedError` when implemented). Where this file and the
plan's brief for the same unit disagree on files or wiring, this file wins; the plan's "Do"
and "Tests" paragraphs still describe the behaviour.

Open-question markers: **Q1…Q7** are #72's questions; **D1…D6** are `design.md`'s. The default
in brackets applies until the human answers.

## Batch overview

| Batch | Units | Starts after |
|---|---|---|
| 1 | U18a spine, U13 audit/doctor, U28 ResNet tables, U34 home page | now |
| 2 | U18b source, U18c witness, U29 Arabic, U32 viewer diet, U36 table headers | batch 1 merged |
| 3 | U20 fuse, U21 sections, U23 spans, U27 forms, U30 FRCP, U33 srcset, U35 scorecard | batch 2 merged |
| 4 | U22 notes, U25 lang/CSS/title, U31 web data | batch 3 merged |
| 5 | U24 calibration | batch 4 merged |
| wave 3 | U40, U41, U42 | unchanged from the plan |

U14 (device auto, remote alt text) stays on hold behind Q4 and is not scheduled; when it lands it
flips `Options.device`'s default in `run.py` and the `DeviceOpt` help in `cli.py` only.

---

## Batch 1

### U18a — the spine: `run.py`, passes by mechanical move, `publish`, `Summary`, the CLI report

- **Closes:** #48 (sidecars written), #51 (row headers wired), #63 (manifest digest), #42
  (review from the ledger in the pipeline); the structural half of #65.
- **Model:** sonnet. **Depends on:** nothing. **Batch:** 1.
- **Owns:** `src/reflow/run.py` (new), `src/reflow/convert.py` (rewrite), `src/reflow/analyze/
  engine.py` (new), `src/reflow/analyze/structure.py` (new), `src/reflow/analyze/evidence.py`
  (`witness` only: today's `layout.choose_title(nodes, meta title) or pdf.stem` moved in and
  written to `root.attrs["title"]`; U18c swaps the chooser), `src/reflow/analyze/page_numbers.py`
  (`fill_labels`, moved from `convert.page_labels_with_inference`; it may still open pdfium for
  the raw labels in this unit, under `run.workers.pdfium`, until U18b records them at ingest),
  `src/reflow/analyze/enrich.py` (`describe`, `Figures`), `src/reflow/analyze/review.py`
  (`queue`), `src/reflow/output.py` (name constants; `PUBLIC_NAMES`/`INTERNAL_NAMES`/`CARRIED`
  derived; `SiteStats`; `publish`), `src/reflow/render/html.py` (`render_html(..., version="")`
  → `make_manifest`; delete `review_items` and the `review.json` write; return the four
  `SiteStats` numbers only), `src/reflow/model.py` (`PageInfo.label` field, serialized when
  set), `src/reflow/ingest/__init__.py` (`prepare` with today's behaviour: `normalize` to
  `stage/WORKING_PDF`, `publish_original` to `stage/ORIGINAL_PDF`, `ingest` under the lock,
  no restriction check, no OCR: `run.ocr = OcrResult()`; `RestrictedPdf` class declared),
  `src/reflow/cli.py` (`convert`, `convert_many_cmd`, the option aliases, `report`; **not**
  the end of the file, where U13 appends), `tests/test_convert.py` (monkeypatch target
  `reflow.analyze.engine.analyze`; `Summary` type; `PDFIUM_LOCK` identity), `tests/test_parallel.py`
  (`.summary.pages`), `tests/test_render_html.py`, `tests/test_enrich.py`, `tests/test_language.py`,
  `tests/test_trace.py`, `tests/test_review.py`, `tests/test_leaders.py` (`review_items` →
  `review.queue`; `summary["errors"]` → counts over `queue(doc)`), `tests/test_output.py`
  (names derive), `tests/test_cli.py` (**only** `test_convert_writes_a_site` and
  `test_convert_rejects_unknown_alt_text_provider` if their asserted lines change).
- **Do:** the type sketch in `design.md`, with no behaviour change except: `layout/NNNN.json`
  is written, `manifest.json["v"]` is the digest, `review.json` is written by `publish` from
  `review.queue`, `row_headers.apply` runs in `finish`, `original.pdf` is byte-identical to the
  input and `working.pdf` is the normalized copy. `Options` fields `ocr` and `allow_restricted`
  are declared and validated (`OCR_MODES` imported from `ingest.ocr`, where this unit adds the
  tuple and makes `make_runner` use it) but `prepare` does not act on them yet; the CLI does
  **not** expose `--ocr`/`--allow-restricted` until U18b. `Summary.of` computes every field,
  including `facts`, `ocr_missing`, `title_origin` (from the `title` fact if present, else
  `"meta"` when `doc.meta["title"]` matched, else `"filename"`) and `title_suspect`. `report()`
  prints every line in `design.md`'s Usage; lines whose value is zero or empty are omitted.
  `engine.py` asserts its dispatch table equals `run.ENGINES` at import.
- **Done when:** fast suite passes; `grep -rn "review_items\|page_labels\|perf_counter" src/`
  is empty; `grep -n '"figures"\|"pages"\|"trace"\|"document.json"\|"working.pdf"' src/reflow/convert.py
  src/reflow/analyze src/reflow/ingest` finds nothing (names come from `output`); `wc -l
  src/reflow/convert.py` under 200; `convert.PDFIUM_LOCK is run.PDFIUM_LOCK`; a conversion of
  `make_pdf(["text"])` writes `layout/0001.json`, `working.pdf`, an `original.pdf`
  byte-identical to the input, and `manifest.json["v"] == sha256(document.json bytes)[:12]`;
  `review.json` equals `review.items` on the reloaded `document.json`; `convert_many` of two
  PDFs on one pool gives output byte-identical to `convert(jobs=1)` except `working.pdf`'s
  `/ID`; `reflow convert samples/fw9.pdf -o /tmp/fw9` prints the `Title:`, counts, review and
  `Time:` lines; page checks `-k "fw9 or resnet or p17"` has the same pass/xfail table as before
  (`tests/pages/report.py`).
- **Blocked on:** D1 [Summary dataclass: yes], D2 [one private pool per run: yes], D3
  [`PageInfo.label` additive: yes], Q4 [`Options.device` default stays `"cuda"`].

### U13 — `reflow audit` and `reflow doctor`

- **Closes:** #64. **Model:** haiku. **Depends on:** nothing. **Batch:** 1.
- **Owns:** `src/reflow/checks/source.py` (+ `AuditReport.by_id`), `src/reflow/checks/doctor.py`,
  `src/reflow/cli.py` (two new commands **appended at the end of the file**, plus their imports
  added at the end of the import block; nothing else), `tests/test_checks.py` (new),
  `tests/test_cli.py` (new tests appended at the end).
- **Do:** the plan's U13 brief. `read_tags(..., jobs=1)` for the FIG/TBL checks (no pool from a
  CLI check). `audit` reads the original (never normalizes). `doctor` probes qpdf (pikepdf's
  version, always ok), tesseract, ocrmypdf, docling, cuda, chromium; a raising import is one
  `broken` row.
- **Done when:** `pytest -o pythonpath=src -q tests/test_checks.py tests/test_cli.py` passes;
  `reflow audit samples/scan.pdf` exits 1 and names six pages; `--json` round-trips `to_dict()`;
  `audit` on a non-PDF returns a report, not an exception; `reflow doctor` prints every probe
  and survives a monkeypatched raising `importlib.import_module`; fast suite passes. Merge
  before or after U18a (append-only; rebase resolves cleanly).
- **Blocked on:** nothing.

### U28 — Remaining ResNet tables

- **Closes:** #17. **Model:** sonnet. **Depends on:** nothing. **Batch:** 1.
- **Owns:** as the plan: `src/reflow/extract/tables.py` (aligned-table functions only),
  `src/reflow/analyze/layout.py` (`_attach_tables` only), `tests/test_tables.py`,
  `tests/pages/specs/resnet-{5,7,11,12}.json`.
- **Done when:** the plan's U28 acceptance (page-check suite no FAIL, fixed xfails removed,
  `report.py` before/after in the report, fast suite passes).
- **Blocked on:** nothing.

### U34 — Home page opens `/view/<slug>`

- **Closes:** #60. **Model:** haiku. **Depends on:** nothing. **Batch:** 1.
- **Owns:** `web/src/app/(site)/page.tsx` (links only; U32 later owns the server-side sort of
  the same file: keep this change to the `href`s), the documents table component,
  `web/src/reflow/react/ReflowLinks.tsx`.
- **Done when:** the plan's U34 acceptance; `bun run typecheck && bun run lint`.
- **Blocked on:** nothing.

---

## Batch 2

### U18b — source: original/working split, restriction, OCR, labels at ingest

- **Closes:** #41 (wired), #44, the rest of #65. **Model:** sonnet (lock order and the
  atomic replace). **Depends on:** U18a. **Batch:** 2.
- **Owns:** `src/reflow/ingest/__init__.py` (`prepare` body per the sketch; `ingest` records
  `PageInfo.label` from `get_page_label`), `src/reflow/ingest/ocr.py` (only if `needs_ocr`'s
  lock note or `OCR_MODES` need adjusting), `src/reflow/analyze/page_numbers.py` (`fill_labels`
  stops opening pdfium: reads `page.label`), `src/reflow/cli.py` (`OcrOpt`, `AllowRestrictedOpt`
  aliases; both parameters on `convert` and `--ocr` on `convert-many`; `RestrictedPdf` → exit 3;
  `OcrUnavailable` → exit 2), `tests/test_convert.py`, `tests/test_cli.py`, `tests/test_ingest.py`,
  `tests/test_page_numbers.py`, `tests/conftest.py` (`make_pdf(owner_only=True)` if U9 did not
  add it: check first).
- **Do:** the plan's U18 steps 1–3 and 9 (OCR and restriction parts), inside `prepare`. Re-read
  `page_info` for `result.done` under the lock (D5). `Summary` and `report` need no change: the
  OCR line reads `summary.ocr_missing`, which is already derived from facts.
- **Done when:** a conversion of `make_pdf(["text", "scan"])` with `ocr="none"` writes
  `working.pdf` and a byte-identical `original.pdf`, and `review.json` holds one `ocr-missing`
  page item and one `ocr-doc` doc item; a `FakeRunner` (from `test_ocr.py`) produces `ocr-page`
  facts and the page's `kind` describes the OCR'd copy; an owner-locked input raises
  `RestrictedPdf` and leaves no output (the CLI exits 3); `allow_restricted=True` converts and
  flags `extract-forbidden`; fw9's `document.json` pages carry labels and `fill_labels` opens
  no pdfium (`grep -n pdfium src/reflow/analyze/page_numbers.py` empty); `reflow convert
  samples/scan.pdf -o /tmp/scan` prints a red `6 image-only pages without text` and `review.json`
  holds 7 errors; page checks `-k "fw9 or resnet or scan"` has no new failures; `scan-1` xfails that
  now pass are removed (Q2: if OCR tools are absent, they stay and the report says so).
- **Blocked on:** Q1 [refuse; `REFUSE_RESTRICTED` stays the switch], Q2 [skip with a reason],
  Q7 [`samples/scan.pdf` is the fixture], D5 [re-read OCR'd pages], D6 [no OCR throttle].

### U18c — witness: title from evidence, bookmarks, `read_tags(executor=)`

- **Closes:** #49 (choice wired), the tag-pool ask of #43/#65. **Model:** haiku.
  **Depends on:** U18a. **Batch:** 2.
- **Owns:** `src/reflow/analyze/evidence.py` (`witness` body: `read_bookmarks`,
  `title.choose_title`, the `title` fact; `fuse` stays a scaffold), `src/reflow/extract/tags.py`
  (`executor` on `read_tags`/`_read_contents`; `TagWitness.open(pdf, *, jobs, executor)`),
  `src/reflow/analyze/confidence.py` (one `"title"` entry in `CODES`: weight 0, severity None,
  scope `"doc"`), `tests/test_evidence.py` (new: the pass on a hand-built `Run`), `tests/test_tags.py`
  (a `ThreadPoolExecutor` stands in for the pool: no process spawned), `tests/test_title.py`
  (additions only).
- **Done when:** `reflow convert samples/fw9.pdf -o /tmp/fw9` prints `Title: Form W-9 (from
  meta)`; `samples/scan.pdf` prints `Title: scan (from filename, suspect)` in red;
  `grep -rn "choose_title" src/` shows `title.py` and `evidence.py` only (`layout.choose_title`
  keeps its `test_layout.py` callers until U40); `test_code_registry_is_well_formed` passes;
  fast suite passes.
- **Blocked on:** D4 [`title` fact: yes].

### U29 — Arabic wrapped lines in logical order

- **Closes:** #37. **Model:** sonnet. **Depends on:** U28 merged (same file, different
  functions). **Batch:** 2. **Owns / done when:** as the plan.

### U32 — Viewer first load under 200 KB

- **Closes:** #46, #66. **Model:** sonnet. **Depends on:** U17 (merged), U34 (same `page.tsx`).
  **Batch:** 2. **Owns / done when:** as the plan. `bun run typecheck && bun run lint && bun run build`.

### U36 — Table header ids, row-header rendering, focus only on overflow

- **Closes:** render half of #51. **Model:** haiku. **Depends on:** U18a (row headers now run
  in every conversion). **Batch:** 2.
- **Owns:** `src/reflow/render/html.py` (**`_table` only**), `src/reflow/viewer/viewer.js`,
  the React page-card mount effect or `transcript-style.ts`, `tests/test_render_html.py`
  (additions), `tests/pages/checks.py` (`row_headers`), `tests/pages/specs/resnet-{3,5}.json`.
- **Done when:** as the plan (`row_headers` passes on resnet Tables 1 and 3; `bun run a11y
  resnet budget-appendix` zero violations; no static `tabindex="0"` in the budget's chunks).

---

## Batch 3

Shared file in this batch: `src/reflow/render/html.py`. U23 owns the new `inline()` and the
leaf renderers' `escape(node.text)`/`linkify` call sites; U21 owns `make_chunks`, `_page_html`,
`toc_entries`, `page_text_sizes`, `_nest` and the `Role.SECTION` dispatch; U33 owns
`make_manifest`'s `images` field. Merge order: U23, U33, U21.

### U20 — `fuse`: witnesses recorded as facts, attributes filled

- **Closes:** #43, #58. **Model:** sonnet. **Depends on:** U18c. **Batch:** 3.
- **Owns:** `src/reflow/analyze/evidence.py` (`match_claims`, `order_agreement`, `fuse`,
  `DoclingWitness`, the witness list in `witness`), `src/reflow/analyze/hybrid.py` (`Routing.
  docling_nodes`; `_adopt`'s `reject` fact), `src/reflow/model.py` (`Node.anchor()` moved from
  `render.html.anchor`; `html.py` imports it: one import line, called out as the only `html.py`
  edit), `tests/test_evidence.py`. **Not** `convert.py`, **not** `structure.py`.
- **Done when:** the plan's U20 acceptance (p17 pages 1–20 keep at least 90% of links as spans;
  fw9's `/TH` cells gain `scope`; page checks `-k p17` unchanged); `Summary.facts` of fw9 shows
  `tag-scope` without any `Summary`/`cli.py` edit; fast suite passes.

### U21 — Sections in the tree, `flow()`, section rendering and chunking

- **Closes:** sections part of #59. **Model:** sonnet. **Depends on:** U18a. **Batch:** 3.
- **Owns:** `src/reflow/analyze/sections.py`, `src/reflow/model.py` (`Document.flow`),
  `src/reflow/analyze/structure.py` (**one line**: `nest_sections` before `fill_labels`),
  `src/reflow/render/html.py` (its region above), `src/reflow/render/sidecars.py` (`sections`
  field), `src/reflow/analyze/enrich.py` (`figure_contexts` → `flow()`), `web/src/lib/
  source-region.ts`, `web/src/app/api/source/[slug]/[page]/route.ts`, `tests/test_sections.py`,
  `tests/test_render_html.py` (additions).
- **Done when:** the plan's U21 acceptance; `grep -n "root.children" src/` shows only
  `engine.py`, `structure.py`, `sections.py`, `evidence.py` (title candidates read the flat list
  before nesting) and `hybrid.py`; `bun run typecheck`.

### U23 — Inline span rendering and the page checks `links` check

- **Closes:** output half of #43's links, #59's links. **Model:** haiku. **Depends on:** U18a.
  **Batch:** 3. **Owns / done when:** as the plan (its `html.py` region above; `links` page checks
  assertions `xfail` until U20 merges).

### U27 — Form control names and groups

- **Closes:** #45. **Model:** sonnet. **Depends on:** U18a (facts flow to the review queue).
  **Batch:** 3. **Owns / done when:** as the plan.

### U30 — FRCP chained legal labels

- **Closes:** #39. **Model:** sonnet. **Depends on:** U29 merged. **Batch:** 3.
  **Owns / done when:** as the plan.

### U33 — Page images at two widths with `srcset`

- **Closes:** #62. **Model:** haiku. **Depends on:** U32. **Batch:** 3.
- **Owns:** `src/reflow/render/pages.py` (`render_pages(..., widths=)`), `src/reflow/render/
  html.py` (`make_manifest`'s `images` field only), `src/reflow/output.py` (`publish` step 1:
  `widths=run.options.page_widths`; one argument), `src/reflow/run.py` (remove the TODO on
  `page_widths`; validation already exists), `src/reflow/cli.py` (`PageWidthsOpt` alias and the
  parameter on both commands), `web/scripts/build-docs.ts`, `web/src/reflow/core.ts`,
  `web/src/reflow/react/DocumentViewer.tsx` (**only** `PageCard`'s `<img>`),
  `tests/test_render_pages.py`, `tests/test_render_html.py`. **Not** `convert.py`.
- **Done when:** the plan's U33 acceptance; report the storage delta for resnet.
- **Blocked on:** Q5 [ship `(800, 1600)`; the storage policy is decided from the reported delta].

### U35 — Corpus scorecard and the §6 performance test

- **Closes:** scorecard of #54, perf half of #55. **Model:** sonnet. **Depends on:** U15, U16
  (merged). **Batch:** 3. **Owns / done when:** as the plan. `Summary.facts` gives review items
  per 100 pages. **Blocked on:** Q6 [do not unify the corpus lists].

---

## Batch 4

### U22 — Footnotes as NOTE and noteref

- **Closes:** notes part of #59, #18. **Model:** sonnet. **Depends on:** U21, U23. **Batch:** 4.
- **Owns:** `src/reflow/analyze/notes.py`, `src/reflow/analyze/structure.py` (**one line** before
  `nest_sections`, guarded by `backbone.pages is not None`), `src/reflow/render/html.py`
  (`Role.NOTE` branch, `_note`), `tests/test_notes.py`, `tests/pages/specs/resnet-*.json`,
  `tests/pages/checks.py` (`footnotes`, `noterefs`). **Not** `convert.py`.
- **Done when:** the plan's U22 acceptance.

### U25 — Per-block `lang`, logical CSS, title kept on page 1

- **Closes:** #53, render half of #49. **Model:** haiku. **Depends on:** U23. **Batch:** 4.
  **Owns / done when:** as the plan.

### U31 — Web data layer on sidecars; internal files out of `public/`; labels from `review.json`

- **Closes:** #48 (reader), #63 (files), review link of #64. **Model:** sonnet.
  **Depends on:** U13, U18a, U21 (the sidecar's `sections` field). **Batch:** 4.
- **Owns:** as the plan, plus `src/reflow/render/sidecars.py` (**the `labels` key only**, after
  U21's `sections` is merged). `build-docs.ts` reads the public names by running
  `python -c "from reflow.output import PUBLIC_NAMES; print(*sorted(PUBLIC_NAMES))"` and runs
  `reflow audit --json` per sample.
- **Done when:** the plan's U31 acceptance; `bun run typecheck && bun run lint && bun run build`.

---

## Batch 5

### U24 — Calibration test and weight tuning

- **Closes:** done-when of #42 and #58. **Model:** sonnet. **Depends on:** U20, U22.
  **Batch:** 5. **Owns / done when:** as the plan (`confidence.py` weights and thresholds,
  `evidence.py` constants, `tests/pages/test_calibration.py`, `docs/handoff/design/calibration.md`).

---

## Wave 3 (unchanged)

U40 split `layout.py` and retire `legacy_facts` (after every wave-2 unit that edits `layout.py`:
U28, U29, U30); U41 parallel per-page analysis (its pool stage slots into `engine.build` and
reads `run.workers`; no `convert.py` edit); U42 docs (`SPEC.md` §3 describes the six passes).

## Convert.py touch list after U18a

No unit in batches 2–5 edits `src/reflow/convert.py`. The files a wave-2 unit may add one line
to are `analyze/structure.py` (U21, U22), `analyze/evidence.py` (U20), `output.py` (U33) and
`cli.py` (U18b, U33: aliases and parameters only).
