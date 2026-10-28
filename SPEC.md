# reflow — Product Spec (draft)

The primary output is an **accessible HTML version** of each PDF. Tagged PDF/UA export is a
later phase.

## 1. Problem

Organizations covered by **Section 508**, **ADA Title II** (DOJ rule, 28 CFR Part 35,
WCAG 2.1 AA), or **EN 301 549** have to publish accessible documents. Most published
PDFs are untagged, tagged badly, or scanned images, and fixing them by hand in Acrobat
Pro takes 15 minutes to several hours per document.

**reflow** ingests PDFs and produces an accessible, WCAG 2.1 AA conformant HTML version
of each one. It is fast to read on any device, including for 1,000+ page documents.
Automation does most of the work and people review only what the machine isn't
confident about. Producing a tagged PDF/UA file is a later phase.

### Why HTML first
- Generating semantic HTML from a document model is much simpler and more reliable than
  rewriting tags inside existing PDF content streams.
- HTML works better with screen readers, reflow/zoom (WCAG 1.4.10), mobile, and search.
- Validation tooling (axe-core, Pa11y) is mature.

### ⚠️ Compliance caveat (needs legal review)
WCAG allows a *conforming alternate version*. The DOJ Title II rule appears to allow
alternate versions **only when making the original accessible isn't possible for
technical or legal reasons**. So an HTML alternative alone may not satisfy every customer.
The product should (a) make the HTML version the main, linked-first experience and
(b) keep PDF/UA export on the roadmap (Phase 5). Confirm with counsel before making any
compliance claims in marketing.

## 2. Users

| User | Need |
|---|---|
| Accessibility coordinator | Bulk-ingest a document library, track status, see what's waiting for review |
| Content author / admin staff | Upload a PDF, get an accessible version published, answer a few questions |
| Reviewer (internal or vendor specialist) | Work quickly through a queue of low-confidence items |
| End reader (incl. screen reader users) | Read, navigate, and search a large document quickly and accessibly |
| Developer / integrator | API + embeddable viewer to drop into a CMS / agenda / records portal |

## 3. Pipeline

`reflow convert` runs one conversion as a fixed sequence of passes, in
`src/reflow/convert.py`. Each pass reads a frozen `Run` (the options, the worker pool, the
staging folder, and the `Document`) and changes only the `Document` and its fact ledger (§5).
Nothing is written until the options, the model provider, and the output directory pass their
checks. The output is built in a staging folder that replaces the output directory only when
the conversion succeeds, so a failed run leaves the previous output as it was.

```
ingest.prepare                    source: original.pdf, working.pdf, page info, OCR
analyze.engine.build              engine: the node tree
analyze.evidence.witness          evidence: title, links, tag tree, bookmarks
analyze.order_evidence.apply      evidence: reading order
analyze.structure.finish          structure: tables, footnotes, sections, page labels, ids
analyze.structure_assist          opt-in: --assist-structure
analyze.label_assist              opt-in: --assist-labels, --assist-scan-fields
analyze.assist.transcribe         opt-in: --assist local
analyze.enrich.describe           figures: crops and alt text
analyze.page_integrity            pages whose ink has no text
analyze.review.queue              confidence from the facts, then the review items
output.publish                    every derived file
```

1. **Source** (`ingest.prepare`). Copies the input byte for byte to `original.pdf`. Writes
   `working.pdf`, which qpdf repairs, decrypts, and linearizes, and which every later pass
   reads. Records the metadata, the input's SHA-256, and each page's kind (born-digital,
   scanned, mixed, or empty) and printed label. A PDF whose owner forbids text extraction is
   refused (exit 3) unless `--allow-restricted` is given, which converts it and flags it.
   OCRmyPDF adds a text layer to image-only pages (`--ocr auto|none|ocrmypdf`). With `auto`
   and no OCRmyPDF installed, those pages are flagged instead. Nothing writes `working.pdf`
   after this pass.
2. **Engine** (`analyze.engine.build`). Runs the layout engine that `--engine` names and puts
   its tree under the root.
   - `heuristic` (default). pypdfium2 reads each page's text lines and drawings, and
     pdfplumber finds ruled tables. `analyze.layout.analyze` then finds running headers,
     footers, and page numbers (artifacts), columns and reading order, blocks, headings,
     lists, paragraphs, tables, figures, and form fields. Each page is planned on its own.
     Then heading styles are ranked over the whole document, and a list that continues
     across a page break is joined.
   - `docling`. Docling's models over the whole document (the `docling` extra).
   - `hybrid`. The heuristic engine on every page, and Docling on the pages that need it:
     soft column gutters, ruled tables, vector figures, or many short blocks. A Docling table
     or figure replaces the heuristic one only when it keeps the page's text.

   With `--scan-fields`, in a PDF with no form fields of its own, rules read the image of
   each scanned page and add the blanks, boxes, and check boxes (squares and circles) they are sure of
   (`analyze.scan_fields`) before layout. `--assist-scan-fields` also asks a model about the
   doubtful ones. Whatever the engine, the tree's text holds no U+FFFD.
3. **Evidence** (`analyze.evidence.witness`, `analyze.order_evidence.apply`). Chooses the
   title from the metadata, the first bookmark, the first page's top heading, Docling's title,
   and the file name. Turns link annotations into inline links. Compares the tag tree
   (documents of up to 300 pages) and the bookmarks with the tree: each agreement or
   disagreement becomes a fact, and the tags supply alt text, header scope, and heading levels
   that the heuristics cannot know. Then compares each page's reading order with the tag
   tree's (Kendall's tau-b), or, in an untagged document, with Docling's on hybrid hard pages.
   A page that disagrees gets an `order-disagreement` fact.
4. **Structure** (`analyze.structure.finish`). Flags doubtful tables and headings and text
   problems (dropped ligatures, literal bullets, unfinished sentences). Fills row headers,
   links footnotes to their references, nests the flat node list into `SECTION` nodes, fills
   the page labels the file does not declare, and makes node ids unique.
5. **Opt-in assist.** Off by default. Each pass asks a model one narrow question and checks
   the answer against the page before it changes anything.
   - `--assist-structure`: is a doubtful heading on a form a heading, a label, or a value?
   - `--assist-labels`: which printed caption labels a form field the rules could not name?
     `--assist-scan-fields` asks the same about the fields it found on scanned pages.
   - `--assist local`: transcribes hard scans and handwriting after OCR, with an on-device
     model.

   The structure, label, and scan-field questions run on a local Ollama model by default
   (`gemma4:e4b`), or on the Anthropic API with the user's own key
   (`--assist-provider anthropic`). Answers are cached in `ai-assist-cache.json`, the
   uncached questions are capped per document, and each accepted answer is a fact with source
   `assist` that review lists as a warning. `docs/assist.md` lists what leaves the machine.
6. **Figures** (`analyze.enrich.describe`). Crops each figure to WebP. With
   `--alt-text local` (or `--assist local`), an on-device vision model (Qwen3-VL-8B) drafts alt
   text from the crop, its caption, and the text near it. Drafts are cached in
   `alt-text-cache.json` and still listed for review. Then `analyze.page_integrity` flags pages
   with no text in the transcript, and scanned pages with ink that the text layer does not
   explain.
7. **Review** (`analyze.review.queue`). `analyze.confidence.apply` scores every node from its
   facts: the engine's prior plus each fact's weight, against a threshold per role. Every fact
   with a severity, and every node below its role's threshold, becomes a review item.
8. **Publish** (`output.publish`). Writes `document.json`, `review.json`, the per-page layout
   sidecars, the heuristic engine's per-page trace, `passages.jsonl` (the passages the web
   app's "Ask a question" searches), the page images, and the site
   (`index.html`, `chunks/`, `toc.json`, `manifest.json`, `assets/`, see §6) into the staging
   folder. `output.staged` then swaps the staging folder in for the output directory.

### Parallel work

With `--jobs N` above 1 (the default is the CPU count minus 2), one pool of N spawned worker
processes serves the whole conversion. The pool reads the page info of a long document,
extracts text and tables in runs of pages, and, for the heuristic engine, plans the layout of
each page of a document of six pages or more. It also parses the pages the tag tree and the
links need, renders the page images, and crops the figures. The parent process keeps every
cross-page step. Two threads in the parent start the evidence pass's reads early. One reads the
tag tree and the link annotations while the pool extracts. The other asks the pool to parse
their pages behind the layout planning. The page images start once the engine pass ends and
render while the serial passes run.

The output of `--jobs N` is the same as the output of `--jobs 1`. `mise run verify-parallel`
checks this with a TLA+ model of the orchestration and Hypothesis tests on the real code.
`reflow convert-many` converts several documents at once (`--max-docs`, default 2) on threads
that share one pool. A document that fails does not stop the others. With `--engine docling`
or `hybrid`, or with `--alt-text local`, it converts one document at a time.

### Not in the pipeline yet

- **Validation.** axe-core runs against the web viewer (`bun run a11y` in `web/`), not inside
  `reflow convert`, and it does not block publishing.
- **Human review.** The web app lists the review items. Decisions are not yet saved as
  overrides keyed by node id (Phase 4).
- **Publishing to object storage or a CDN.** The output is a static folder.
- **AI repair of headings and tables beyond the assist passes**, and decorative-or-informative
  decisions for figures.

## 4. Phases

Status: Phase 0 is built. Phase 1 has `reflow audit` (text or JSON); the Markdown/HTML reports
and veraPDF are not built. Phase 2 is built except axe-core inside the pipeline (it runs on the
web viewer instead). Phase 3 has OCR, local alt text, the opt-in assist, and confidence scoring,
but no saved overrides. The web app has a review list, an inspector, and conversion jobs, but
no service, editing, or upload (Phase 4). Phase 5 is not started.

### Phase 0: Ingest & inspect
- Loader, page classification, document model, `reflow inspect file.pdf` → JSON.

### Phase 1: Audit the source PDF (still useful by itself)
- Matterhorn/WCAG-mapped checks on the *original* PDF (see §7, "source checks").
- JSON/Markdown/HTML report; non-zero exit code for CI; optional veraPDF merge.
- Lets customers measure their backlog before converting anything.

### Phase 2: HTML generation, born-digital PDFs (first shippable product)
- Layout → model → chunked semantic HTML + page images.
- Static viewer (§6) you can open locally: `reflow convert file.pdf -o out/`.
- axe-core validation in the pipeline.

### Phase 3: Scanned docs, AI enrichment, confidence
- OCR, LLM alt text and heading/table repair, confidence scoring.
- Review queue persisted as a sidecar `file.reflow.json` (overrides keyed by node ID).

### Phase 4: Review UI + service
- FastAPI service: upload, job status, review queue, publish.
- Reviewer UI: page image with overlaid boxes, reading-order numbers, tag type,
  editable alt text and table headers; keyboard-first.
- Embeddable viewer + share links; API for CMS integrations.

### Phase 5: Tagged PDF/UA export
- Write the struct tree/MCIDs back into the original PDF using the *same* model the
  HTML came from, or render the HTML to a tagged PDF (e.g. WeasyPrint PDF/UA output)
  as a simpler path that doesn't preserve the original layout.
- Validate with veraPDF PDF/UA-1.

### Out of scope (for now)
- Non-PDF inputs (DOCX/PPTX); this could come later through the same model.
- Automatically fixing problems that need human judgment (color-only meaning,
  meaningful sequence in ambiguous designs). We **flag** these and don't claim to fix them.

## 5. Document model (sketch)

The model is in `src/reflow/model.py`. Coordinates are PDF points with a top-left origin, and
pages are 1-based.

```python
class Node:
    role: Role              # doc, section, h1..h6, p, list, li, table, tr, th, td, figure,
                            # caption, link, note, form, field, group, artifact
    id: str                 # f"{page}:{sha1(rounded bbox, text)[:12]}": survives re-runs and
                            # a change of role, so overrides can key on it
    page: int | None
    bbox: tuple[float, float, float, float] | None
    text: str | None
    attrs: dict             # alt, lang, scope, colspan, level, label...
    children: list[Node]
    confidence: float       # 0..1, written only by analyze.confidence.apply
    source: Source          # heuristic | tags | docling | ocr | llm | assist | human
    facts: list[Fact]       # the evidence about this node
    spans: list[Span]       # inline links and note references, as offsets into text

class Fact:                 # who found what; never what it is worth
    code: str               # "order-disagreement", "alt-missing", "label-assisted"...
    source: Source
    detail: str             # the reason a reviewer reads
    data: dict              # measurements, JSON scalars only

class PageInfo:             # number, size, rotation, kind, label, and the page's facts
class Document:             # root: Node, pages: list[PageInfo], meta: dict
```

Every pass reads and writes this tree (§3). Facts are the ledger: an engine or a pass
appends what it found, and `analyze.confidence.CODES` is the one place that gives each code
its label, severity, and weight. A node's confidence is its engine's prior plus the weights
of its facts, and `analyze.review` reads the review items from the same facts. The HTML
renderer, the review queue, and the web app's inspector all read the tree, so detection,
decisions, and output stay separate and testable. `document.json` is the serialized
`Document`.

## 6. Web viewer & performance (1,000+ page documents)

### Principles
- **Do the heavy work at processing time, not in the browser.** The browser receives
  pre-split static HTML and images, not a PDF it has to parse.
- **Don't list-virtualize the accessible view.** Windowing (only visible rows exist in
  the DOM) breaks screen-reader browse mode, heading navigation, and Ctrl+F, which defeats
  the purpose. Keep content in the DOM and let the browser skip rendering it instead.

### Accessible HTML view (primary)
- **Chunking:** split server-side into runs of whole pages (`render/html.py`). The first
  chunk keeps within 30 KB, because the viewer fetches it first. A later chunk ends at a page
  boundary once it reaches 150 KB, or at a page that opens a top-level section once it has
  40 KB. Output:
  ```
  out/
    index.html          # shell: title, lang, skip link, contents, the first chunks inline
    toc.json            # every heading → chunk + anchor
    manifest.json       # chunks, pages and their sizes, contents, version: for other front ends
    chunks/0001.html …  # semantic fragments, each also a standalone page
    pages/0001.webp …   # page renders, 800 px; 0001-1200.webp for srcset (up to 300 pages)
    figures/            # figure crops, p0001-0.webp …
    assets/             # viewer.css, viewer.js
    review.json         # the review queue
    original.pdf        # the input, byte for byte, for download
  ```
  The output folder also keeps working files that are not for the reader: `working.pdf`
  (qpdf's linearized copy), `document.json`, `layout/` and `trace/` (per-page records), and
  the alt-text and assist caches that the next run reuses, and `passages.jsonl`, which the web
  app's "Ask a question" searches.
- **Loading:** first chunk inlined for fast first paint. Next chunks prefetched when
  the reader nears the end of the current one (IntersectionObserver sentinel). Jumping
  through the TOC or search loads the target chunk directly. Chunks stay in the DOM once loaded.
- **`content-visibility: auto`** + `contain-intrinsic-size` per page wrapper, so
  off-screen content costs almost nothing to render but stays in the DOM and in the
  accessibility tree.
- **Page parity:** each page is wrapped with a marker such as
  `<div class="pg" id="p37" data-page="37"><p class="pg-label"><span>Page 37</span>…`, so
  "see page 37" works and `#p37` deep links work.
- **Search (not built yet):** full-document search with a prebuilt static index (Pagefind;
  works on a CDN, no server) or a backend endpoint. Results deep-link to `#p37` / heading
  anchors.
- **Images:** `loading="lazy"`, explicit width/height (no layout shift), alt text from the model.
- **Progressive enhancement:** without JS, the TOC links to standalone chunk pages
  (each chunk is also served as a full HTML page). JS adds continuous scrolling.
- **Accessibility of the shell:** landmarks, skip link, focus management when a chunk
  loads from TOC/search (move focus to the target heading), `aria-live` only for
  status messages, reflow at 320 CSS px, respects `prefers-reduced-motion`.

### "View original" (secondary)
Default: **page images.** We already render each page during analysis, so we keep them
as WebP and show them lazily. That means no PDF engine in the browser, instant scrolling,
and CDN-friendly delivery.

Optional: **PDF.js** for true PDF rendering/zoom:
- serve the linearized PDF with HTTP range requests (`Accept-Ranges`),
- `disableAutoFetch: true` (and `disableStream` as needed) so only bytes for the pages being viewed load,
- use the PDF.js viewer's built-in lazy page rendering and canvas recycling.

Only if editing/annotation features are added later: consider **PDFium-in-WASM**
(EmbedPDF, or commercial Nutrient/Apryse) for faster rendering of complex pages.

### Performance budgets (1,000-page reference document)
| Metric | Budget |
|---|---|
| Time to first readable content (4G) | < 1.5 s |
| Initial transfer (shell + first chunk) | < 200 KB |
| Main-thread work per chunk append | < 50 ms |
| Memory after scrolling the full document | < 300 MB |
| TOC/search jump to any page | < 1 s |

The viewer's first load (document, scripts, styles, manifest and first chunk, compressed) has a
soft target of 200 KB: `bun run a11y` warns over it (and early, above 180 KB) but does not fail.
The shell + first-chunk HTML transfer above stays a hard limit.

## 7. Checks

### Source checks (Phase 1, on the original PDF)
| ID | Check | WCAG |
|---|---|---|
| SRC-META-001 | Tagged (`MarkInfo/Marked`, StructTreeRoot) | 1.3.1 |
| SRC-META-002 | Title present + `DisplayDocTitle` | 2.4.2 |
| SRC-META-003 | Language set | 3.1.1 |
| SRC-META-004 | Security doesn't block assistive tech | 4.1.2 |
| SRC-TXT-001 | Real text present (not image-only) | 1.4.5 |
| SRC-TXT-002 | Fonts embedded + Unicode-mapped | 1.3.1 |
| SRC-FIG-001 | Figures have alt text | 1.1.1 |
| SRC-TBL-001 | Tables have header cells | 1.3.1 |
| SRC-FRM-001 | Form fields have tooltips | 4.1.2 |

(Map each to Matterhorn Protocol 1.1 checkpoint IDs during implementation.)

### Output checks (Phase 2+, on generated HTML; block publishing)
| ID | Check | WCAG |
|---|---|---|
| OUT-AXE | axe-core passes (wcag2a, wcag2aa, wcag21aa tags) on every chunk | various |
| OUT-H-001 | Exactly one h1; no skipped heading levels | 1.3.1 / 2.4.6 |
| OUT-IMG-001 | Every informative image has non-empty, non-filename alt; decorative = `alt=""` | 1.1.1 |
| OUT-TBL-001 | Data tables have `<th>` with `scope`/`headers`; complex tables have a caption/summary | 1.3.1 |
| OUT-LNK-001 | Link text is descriptive (no "click here"/raw URLs without context) | 2.4.4 |
| OUT-LANG-001 | `lang` on `<html>`, `lang` on foreign-language passages | 3.1.1 / 3.1.2 |
| OUT-ORD-001 | Reading order confidence ≥ threshold or human-approved | 1.3.2 |
| OUT-CLR-001 | Text contrast ≥ 4.5:1 in our CSS | 1.4.3 |
| OUT-RFL-001 | No horizontal scroll at 320 px (Playwright screenshot test) | 1.4.10 |
| OUT-REV-001 | Zero unresolved review items | — |

## 8. Architecture & package layout

```
src/reflow/
  cli.py              # typer: inspect | convert | convert-many | audit | doctor
  convert.py          # the order of the passes (§3), Summary, convert_many
  run.py              # Options (validated once), Workers (the pool and the pdfium lock), Run
  model.py            # Node tree, facts and spans (§5) + (de)serialization
  output.py           # output names, the staging folder and swap, publish
  stagecache.py       # opt-in cache of ingest, OCR and extraction, for the page-check harness
  ingest/             # load, repair and linearize (qpdf), classify pages, OCR (OCRmyPDF)
  extract/            # text lines and drawings (pypdfium2), tables, form fields, tags,
                      # links, the pool's page chunks (parallel.py)
  analyze/
    engine.py         # the engine pass: heuristic, docling or hybrid
    layout.py         # heuristics → Node tree: runs the stages in order (analyze)
    pageplan.py       # per-page layout planning on the worker pool
    artifacts.py columns.py blocks.py breaks.py lists.py worksheets.py headings.py
    figures.py forms.py
                      # the layout stages; constants.py holds tunables shared between them
    geometry.py       # box arithmetic, defined once
    docling_layout.py hybrid.py   # the Docling and hybrid engines
    evidence.py order_evidence.py title.py prefetch.py   # the evidence pass
    structure.py      # the structure pass: row headers, notes, sections, labels, ids
    row_headers.py notes.py sections.py page_numbers.py   # its steps
    table_evidence.py text_evidence.py text_quality.py    # checks that become facts
    scan_rules.py scan_fields.py   # fields on scanned forms
    structure_assist.py label_assist.py assist.py   # the opt-in assist passes
    enrich.py         # figure crops and alt text (local vision model, or none)
    page_integrity.py # pages whose ink has no text in the transcript
    confidence.py review.py   # scoring from facts, the review queue
  checks/
    source.py         # Phase 1 PDF checks (SRC-*)
    doctor.py         # which optional tools this machine has
  render/
    html.py           # Node tree → chunked semantic HTML (Jinja2)
    pages.py          # page → WebP (pypdfium2) at each srcset width, figure crops
    language.py sidecars.py
    passages.py       # passages.jsonl, for "Ask a question" in the web app
    templates/        # index.html (shell), chunk.html (standalone chunk page)
  viewer/             # small vanilla JS + CSS (no framework); chunk loader, contents
tests/                # unit tests; pages/ holds the page checks on the sample PDFs
web/                  # Next.js app (bun): document pages, viewer, inspector, review list,
                      # "Ask a question" (docs/ask.md), conversion jobs (docs/builds.md),
                      # a11y check (scripts/a11y-check.ts)
```

Not built yet: a search index (`render/search.py`, Pagefind), HTML output checks inside the
pipeline (`checks/output/`), the review overrides and service (`review/`, Phase 4), and PDF/UA
export (`export/pdfua.py`, Phase 5).

## 9. Technology choices

| Concern | Choice | Notes |
|---|---|---|
| Env / packaging | **uv**, Python ≥ 3.12 | `uv run reflow`, `uv tool install` |
| PDF object access | **pikepdf** (qpdf) | MPL-2.0; repair, linearize, read tags/metadata |
| Text extraction | **pypdfium2**; pdfplumber kept for ruled tables and for the page parse the tag tree and links need | ~6x faster than pdfplumber (19 vs 124 ms/page on p17) |
| Page rasterization | **pypdfium2** | Apache/BSD; fast; avoids PyMuPDF's AGPL |
| Layout analysis | heuristics (default); **Docling** optional (`--engine docling`, `hybrid`) | Docling is MIT; reading order, tables, headings |
| OCR | **OCRmyPDF** + Tesseract | system deps |
| AI enrichment | alt text: Qwen3-VL-8B on the machine (transformers); assist passes: **Ollama** (`gemma4:e4b`) by default, or the Anthropic API with the user's own key | optional and off by default; the default runs fully offline |
| HTML templating | **Jinja2** | |
| Search | **Pagefind** (not built yet) | static index, CDN-friendly |
| Questions in the web app | BM25 over `passages.jsonl`; **Ollama** (`gemma4:e4b`) by default, or the Anthropic API with the user's own key | the quote is checked against the document before it is shown (`docs/ask.md`) |
| Viewer | vanilla JS + CSS, no framework, in every output; the Next.js app in `web/` | small, fast, easy to audit for a11y |
| "View original" | page WebP images; optional **PDF.js** | range requests, `disableAutoFetch` |
| Validation | **axe-core** via **Playwright** (`bun run a11y`); veraPDF (Phase 1/5, not used yet) | |
| Service (Phase 4) | FastAPI + job queue (e.g. arq/RQ) + S3-compatible storage | |
| Tests | pytest and Hypothesis; page checks on the sample PDFs; a TLA+ model of parallel conversion; Playwright a11y check | |

## 10. Key risks

1. **Reading order & complex tables.** This is where automated tools fail. Mitigation:
   confidence scoring, review queue, and never silently guessing on low confidence.
2. **AI alt-text quality / hallucination.** Mitigation: constrained prompts that use
   surrounding text, confidence thresholds, human approval for charts/diagrams, and a
   stored `source=llm` so edits can be audited.
3. **Data sensitivity.** Customer PDFs may contain PII/CUI. Mitigation: provider is
   pluggable, local-only mode, no training on customer data, retention controls.
4. **Legal positioning of HTML alternates** (see §1 caveat). Mitigation: legal review;
   Phase 5 PDF/UA export.
5. **System deps** (Tesseract, Ghostscript, Java for veraPDF, Chromium for Playwright).
   Mitigation: `reflow doctor` + Docker image.

## 11. Success metrics

- Phase 2: 100% of born-digital fixtures pass axe-core with zero violations; HTML is
  judged faithful to the source in manual spot checks.
- Phase 3: ≥ 85% of nodes auto-accepted (above threshold); median review time < 5 min/doc.
- Viewer meets §6 budgets on the 1,000-page synthetic fixture (Playwright perf test in CI).
- Screen-reader smoke tests (NVDA + Chrome, VoiceOver + Safari) pass for every release.

## 12. POC scope & assumptions

This is a **proof of concept**. Defaults until we decide otherwise:
- Local CLI only (`reflow convert file.pdf -o out/`) plus a static viewer opened from disk/`python -m http.server`.
- Born-digital PDFs first. OCR (OCRmyPDF, used by default when installed), local alt text,
  and the opt-in assist are built as well.
- No review editing, service, auth, or storage. Review items are listed in `review.json` and on the web app's Review page.
- WCAG 2.1 AA as the target; legal positioning is deferred.
- Success = a 1,000-page PDF converts to HTML that passes axe-core and meets the §6 budgets.

### Deferred questions (post-POC)

1. **Deployment:** CLI/library only, or a hosted multi-tenant service from day one?
2. **AI:** external LLM allowed, or local-only models required? Decided for the assist passes:
   a local model through Ollama by default, the Anthropic API only with the user's own key.
3. **Corpus:** what do the real inputs look like (agendas/minutes, scanned forms, long
   reports, financial statements)? This sets which analyzers to build first.
4. **Review staffing:** do customers review their own docs, or do we provide specialists
   (as DocAccess does)?
5. **Legal:** confirm the positioning of HTML alternates vs. remediated PDFs for target customers.
6. **Standard target:** WCAG 2.1 AA now; WCAG 2.2 AA too?
