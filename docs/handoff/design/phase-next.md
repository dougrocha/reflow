# Phase next: evidence-first fidelity, a measured corpus, a nested model, a viewer on budget

Date: 2026-10-14. Base: `feat/table-evidence` at `200c13f`. Scope: GitHub issues #41–#49, #51,
#53–#60, #62–#64, plus #17, #37, #39 and #40. The work units are in `phase-next-plan.md`.
The scaffold is committed next to this document (`feat(model): scaffold evidence ledger …`).

Ten Haiku workers are fixing #1, #4–#14, #18–#36, #38, #50, #52 and #61 in parallel, mostly
in `analyze/layout.py`, `extract/tables.py`, `render/html.py`, `web/src/**` and the page checks
JSON. This design keeps the first wave out of those files and lands the `layout.py` split
last.

## Problem

Five things are wrong at once, and they share one root.

1. **Confidence is not evidence.** `node.confidence` is a constant chosen where the node is
   built: `CONF_SIZE_HEADING = 0.8 … CONF_ALIGNED_TABLE = 0.5` (`analyze/layout.py:151-157`),
   `CONF_DOCLING = 0.85` (`analyze/docling_layout.py:343`), `CONF_LOCAL = 0.5`
   (`analyze/enrich.py:37`). The queue flags `confidence < 0.5` (`render/html.py:43,550`), so
   no structural node ever reaches it (#42). What does reach it are four unrelated side
   channels: `attrs.needs` (alt, set in `layout.py:2581` and `docling_layout.py:395`),
   `attrs.warn` (language, in `render/html.py:564-573`; `table-collapsed` and
   `heading-fragment`, in `analyze/table_evidence.py:flag_structure` called from
   `convert.py:203`), `attrs.why` (free text) and `Routing.decisions` (`analyze/hybrid.py`).
   `web/src/lib/review.ts:24-30` keeps a hand-synced copy of the warn labels.
2. **Two of the three witnesses are never heard.** The tag tree is read as one boolean
   (`ingest/load.py:101`), although pdfplumber already puts `mcid` and `tag` on every char
   (fw9 page 1: 5,615 of 5,615), the struct tree walks with pikepdf (fw9: `/H2`–`/H4`, `/TH`,
   `/LI`, `/Caption`), p17 has 122 bookmarks and 2,958 `/Link` annotations. Docling's reading
   order is computed on every hard page and then discarded (`hybrid.py:18-26`: "Docling's
   text is never used"), so #58 cannot be answered. Scanned pages are left blank with no
   error (#41).
3. **The model is flat and link-blind.** `Role.SECTION`, `Role.LINK`, `Role.FORM` are never
   produced, `NOTE` only by Docling. The contents nesting is rebuilt in `html.py:_nest`,
   chunking tests `nodes[0].role == Role.H2` (`html.py:411`), and "Show on page" computes
   section regions on the client (`web/src/lib/source-region.ts`). Links in the output are
   `linkify`'s regex matches (`html.py:119-160`). Row headers never happen in the heuristic
   path (`html.py:278` emits `scope="col"` for every TH).
4. **The corpus is not measured.** 8 of 24 samples have page checks; the only metric is word
   recall (`tests/pages/checks.py:132`); there is no CI, no scorecard, no perf measurement.
5. **The web app ignores its own budgets.** `/view/resnet` ships 256 KB of gzipped JS against
   a 200 KB total budget, `a11y-check.ts` counts only the HTML, `docs-data.ts:111-149` holds
   every `document.json` (up to 109 MB) in memory, every `/docs/*` file is served with
   `max-age=0`, and `document.json`, `trace/` and `alt-text-cache.json` are public.

The root: there is no place where *what the engines know* is separated from *what it is
worth*. Each engine both detects and judges, in its own vocabulary, so nothing can be
compared, calibrated or explained.

## Usage (caller's view)

Written first; the types in the scaffold follow from it.

### The converter (`reflow/convert.py`, `_convert`)

```python
# 1. ingest, as today; then OCR before anything reads the working copy
scanned = ocr.needs_ocr(doc)
result = ocr.ocr_pages(working, scanned, ocr.make_runner(ocr_mode))   # "auto" | "none"
ocr.record(doc, result, scanned)        # PageInfo.facts: ocr-page / ocr-missing; doc: ocr-doc

# 2. the engine runs unchanged and owns the backbone
nodes = analyze(pages, tables, trace=trace)             # or analyze_hybrid(...)
doc.root.children = nodes

# 3. the title is chosen from evidence
choice = title.choose_title(nodes, doc.meta.get("title"), bookmarks[0].title if bookmarks
                            else None, pdf.name)
doc.root.facts += choice.facts

# 4. witnesses speak; nothing is rewritten, facts are appended, gaps are filled
witnesses = [w for w in (TagWitness.open(working), LinkWitness.open(working),
                         BookmarkWitness(bookmarks, page_texts),
                         DoclingWitness(routing.docling_nodes) if routing else None) if w]
report = evidence.fuse(doc, witnesses)

# 5. the post-passes that read the tree, not the lines
row_headers.apply(doc.root)
notes.attach_footnotes(doc.root.children, pages, body)
doc.root.children = sections.nest_sections(doc.root.children)

# 6. one writer of confidence, one reader for the queue
confidence.apply(doc)
review = review.items(doc)
```

The engines append facts where they already know something:

```python
# analyze/layout.py (after the point fixes merge; until then confidence.legacy_facts reads attrs)
node.facts.append(Fact("aligned-table", Source.HEURISTIC, t.why))
node.facts.append(Fact("unheld-lines", Source.HEURISTIC, UNHELD_WHY, {"lines": n}))
# analyze/hybrid.py, on a rejected adoption
target.facts.append(Fact("docling-rejected", Source.DOCLING, reason, {"recall": recall}))
# analyze/forms.py
field.facts.append(Fact("label-missing", Source.HEURISTIC, "no tooltip, label or cell header"))
```

### The renderer (`render/html.py`)

```python
for section_fragment in page_sections(page_nodes):        # SECTION split per page
    f'<section aria-labelledby="{heading_anchor}">'       # or aria-label="… (continued)"
render_text(node)   # applies node.spans: <a href>, <a role="doc-noteref" href="#n-…">
f'<th scope="row">'  if cell.attrs.get("scope") == "row"
f'<aside role="doc-footnote" id="n-{note.id}">'
review.json ← review.items(doc)   # html.review_items deleted
layout/0001.json ← sidecars.write_page_layouts(doc, out_dir)
```

### The web app

```ts
// docs-data.ts: no document.json in memory
const page = await pageLayout(slug, n);          // reads <DATA_ROOT>/<slug>/layout/0001.json
// review.ts: no label table
item.label                                       // from review.json
// next.config.ts
headers: [{ source: "/docs/:slug/(pages|figures|chunks)/:path*", headers: [immutable] }]
```

### The CLI

```
reflow convert in.pdf -o out/ [--ocr auto|none] [--device auto] [--alt-text none|local|claude]
reflow audit in.pdf [--json]        # SRC-* table, exit 1 on a failure
reflow doctor                       # tesseract, ocrmypdf, docling, cuda, chromium
```

### Tests and the corpus

```
pytest -o pythonpath=src -q                              # fast, every unit
pytest -o pythonpath=src -m pages -k <slug>              # one document
python tests/pages/score.py [--json scorecard.json]      # recall, heading P/R, cell F1, order
pytest -o pythonpath=src -m pages tests/pages/test_calibration.py   # 80% of xfail pages flagged
```

## Shape

### Candidate A: parallel witnesses, arbitrated into one tree

Every source (tags, Docling, heuristics) produces a full candidate tree for the page in one
claim vocabulary; an arbiter merges them region by region, picking the best-supported role
per region, and sets confidence from the vote.

- Strength: symmetric; the tag tree can win a heading level outright.
- Red flags: a *shallow module with a large interface*. The claim vocabulary has to carry
  every role's attributes (cells, spans, levels, labels) to be mergeable, so it becomes a
  second model. *Two ways to do one task*: the heuristic text pipeline already decides blocks
  and order; an arbiter that can override reading order duplicates `xy_cut` at a coarser
  level, and every merge bug becomes a text-loss bug. The hybrid engine already learned this
  lesson (`hybrid.py:18-26`: Docling's text is never used, tables are adopted only when they
  validate).

### Candidate B: an evidence ledger on the node, scored once

Sources stay what they are. Each appends typed facts to the node, page or document it has an
opinion on. One registry says what a code means (label, severity, weight). One function
turns a ledger into a confidence; one function turns ledgers into review items. Other
sources are *witnesses* that only compare: they match their claims to the heuristic nodes
by geometry, record agreement or disagreement as facts, and fill attributes the heuristics
cannot know and the witness is authoritative on (alt, scope, href, bookmark level).

- Strength: *deep modules*. `evidence.fuse` hides geometry matching, Kendall tau and
  attribute filling behind one call; `confidence.CODES` is the single source of truth for
  what every signal is worth; `review.items` replaces four channels with one reader. Sources
  need no shared tree. The explanation is the ledger itself ("always show the reason").
- Weakness: calibration is a table, not a model. Mitigated by making calibration a test
  (U24) rather than a formula.

### Candidate C: tag tree as the skeleton when well formed

For tagged PDFs, build the tree from the struct tree (roles, order, scope, alt, links) and
use the heuristics only to fill text lines; untagged PDFs keep today's path.

- Strength: #43's "tagged-PDF heading page checks pass without the heuristics" falls out.
- Red flags: *two ways to do one task* (two tree builders, two sets of block rules, two
  places that lose text). Tag trees are often junk (budget-app has a struct tree that is a
  `/Div` soup; fw9's chars are tagged `Content`/`Caption` only), so the "well formed" switch
  is a cliff. And it throws away disagreement: once tags are trusted, nothing lowers
  confidence when they are wrong.

### Synthesis

Base: **B**. Grafted from **A**: the witness interface is a *page-level ordered claim list*,
not a tree. It is enough to compute order agreement (#58), role and level agreement (#43)
and to attach authoritative attributes, and it is small (`Claim(bbox, role, text, attrs)`).
Grafted from **C**: a trusted tag witness *fills* what the heuristics have no way to know
(`/Alt`, `/TH /Scope`, link targets, bookmark levels) and records that it did; it never
replaces the backbone. Rejected: the arbiter, the second tree builder, and any override of
reading order by a witness.

The core modules (scaffolded):

| Module | Knows | Public surface |
|---|---|---|
| `model.Fact`, `model.Span`, `Node.facts/spans`, `PageInfo.facts` | the shape of evidence and inline annotations | two frozen dataclasses |
| `analyze/confidence.py` | what each code is worth; per-role thresholds | `CODES`, `ROLE_THRESHOLD`, `score`, `apply`, `legacy_facts` |
| `analyze/review.py` | how ledgers become `review.json` | `items`, `summary` |
| `analyze/evidence.py` | how a witness' claims meet the tree | `Witness`, `Claim`, `PageClaims`, `fuse`, `DoclingWitness` |
| `extract/tags.py`, `extract/links.py` | the PDF's own structure | `read_tags`, `read_bookmarks`, `read_links`, `TagWitness`, `BookmarkWitness`, `LinkWitness` |
| `ingest/ocr.py` | when and how pages get a text layer | `needs_ocr`, `ocr_pages`, `record`, `Runner` |
| `analyze/sections.py`, `notes.py`, `row_headers.py`, `title.py` | tree post-passes that read nodes, not lines | one `apply`/`nest`/`attach`/`choose` each |
| `analyze/geometry.py` | box arithmetic, once | `area`, `share`, `overlap`, `inside`, `union`, … |
| `render/sidecars.py` | the per-page file the web reads | `write_page_layouts` |
| `checks/source.py`, `checks/doctor.py` | the SRC-* table and the machine probes | `audit`, `probes` |

The model grows three things, all additive: `Node.facts`, `Node.spans` (links and note
references as offsets over `text`, so no consumer that reads `node.text` changes), and
`SECTION` nodes produced once by `sections.nest_sections`, with `Document.flow()` as the
reading-order iterator every consumer switches to. `Role.LINK` stays unused: a link that
split `text` into child nodes would touch every reader of `node.text` for no gain over a
span. `Source` gains `TAGS` (U2) so facts and the inspector can name the witness.

Invariants, each owned once:
- `node.confidence` is written only by `confidence.apply` (engines' values are priors,
  recorded as a `prior` fact so the ledger is complete and recomputable).
- A fact's meaning lives only in `confidence.CODES`; `review.json` carries `label`, so the
  web keeps no list.
- Reading order is owned by the heuristic engine (or Docling in `--engine docling`);
  witnesses record disagreement and never reorder.
- What is public in an output directory is declared once, in `output.py`
  (`PUBLIC_NAMES` / `INTERNAL_NAMES`); `build-docs.ts` and the Next server read that split.
- Geometry helpers are defined once, in `analyze/geometry.py`; the duplicates go in the
  layout split (U40), not before.

### Red-flag screen of the synthesis

- Shallow module: `evidence.fuse` is one call hiding matching, tau, attribute filling and
  fact recording. `Claim` has four fields. Pass.
- Information leakage: thresholds and weights are in one registry; the renderer, the CLI and
  the web read labels from the data, not from their own copies. Pass once U3 and U31 land.
- Temporal decomposition: the post-passes are organised by what they know (rows, notes,
  sections, title), not by when they run; the order in `_convert` is a consequence of data
  dependencies (sections after notes, confidence after everything). Pass.
- Pass-through: `review.items` computes, it does not forward; `confidence.apply` computes.
  `Document.flow()` is a real iterator, not a getter. Pass.
- Split ownership: confidence (one writer), public names (one list), labels (one registry).
  `needs`/`warn` remain for one phase as a *derived* compatibility output of `review.items`,
  read by nothing in the converter. Accepted, time-boxed.
- Two ways: OCR goes through the working copy, so there is one extraction path; Docling OCR
  is deliberately not a second path (open question 3).
- Importable internals: `hybrid.py` imports `_caption_for`, `_text` from `layout` and
  `table_evidence`; U40 makes them public. `extract/tags.py` exposes no pikepdf objects.
- Hand-synced lists: `OUTPUT_NAMES`, `review.ts` labels, `SAMPLE_DOCS` vs
  `tests/pages/corpus.py:DOCUMENTS`. The first two are fixed in this phase (U9, U31); the
  third is listed as an open question.

## Synthesis decision

- **Base:** candidate B (ledger + registry + one scorer + one reader).
- **Grafted from A:** the page-level `Witness` / `Claim` interface, geometry-matched to the
  tree, with order agreement as Kendall tau.
- **Grafted from C:** trusted tag witnesses fill `alt`, `scope`, link spans and bookmark
  heading levels, and record a fact for each fill.
- **Rejected:** a per-page arbiter, a tag-first tree builder, any witness overriding reading
  order, and `Role.LINK` as a child node.

## Tradeoffs accepted

1. **Calibration is a table plus a test**, not a fitted model. Weights in `CODES` are tuned
   until `test_calibration` passes (80% of page-check xfail pages carry an item). A learned
   calibration would need labelled data the corpus does not have yet; the scorecard (U35)
   produces it for a later phase.
2. **`needs`/`warn` stay in `review.json` for one phase** as derived fields, so the web and
   the existing tests keep working while U31 switches the web to `label`.
3. **Sections are split per page in the HTML.** A `<section>` cannot span two page `<div>`s,
   so a section spanning pages renders as one fragment per page; fragments after the first
   use `aria-label="<heading> (continued)"`. Screen readers get regions on every page; the
   structural truth stays in the model.
4. **OCR goes into the working copy**, which is the published `original.pdf` today. U9
   separates the untouched original (published) from `working.pdf` (internal), which also
   fixes #44. The published PDF is then not linearized; range requests still work, only the
   first-page-first ordering is lost. Acceptable for a download link.
5. **Page images at two widths double the image storage** (maricopa 222 MB → about 600 MB).
   The second width is behind `--page-widths 800,1600`; `docs:build` sets it. Rendering on
   demand was assessed before and rejected (TODO.md); unchanged.
6. **The layout split (#56) is last.** It is the right thing and it conflicts with every
   point fix in flight. Wave 3 does it mechanically once the tree is quiet; new code imports
   `geometry.py` from day one so the split has less to move.
7. **Cache headers use a query-string version**, not content-hashed directories: `manifest.json`
   carries `"v": <sha256 of document.json>[:12]`, the viewer appends `?v=` to every image,
   chunk and figure URL, and `next.config.ts` sends `immutable` for those paths. CDNs honour
   it; the output directory layout, slugs and deep links do not change.

## Alternatives considered

- **Confidence as a product of likelihoods** (`prior × Π(1 + w)`): rejected for an additive
  clamp because reviewers reason additively ("minus 0.3 for disputed order") and the test
  tunes integers of 0.05 more easily.
- **Facts in `attrs["facts"]`** instead of a typed field: rejected; `attrs` is the untyped
  bag for engine-specific detail, and a typed field lets `from_dict` validate.
- **Docling with `do_ocr=True` as the OCR path:** rejected as the default because it would be
  a second extraction path (Docling text replacing pdfium text on some pages) and needs the
  docling extra; kept as a possible runner behind the same `Runner` protocol (open question 3).
- **Content-hashed output directories** (SPEC §3 step 11): rejected for this phase; it changes
  every URL and the slug-based routes, and the version query achieves the cache behaviour.
- **A `/api/docs/<slug>/document.json` route** to keep the file private: rejected; the file
  is not needed by any client once sidecars exist, and `build-docs.ts` simply stops copying
  internal names into `public/`.
- **Per-node language detection in `fuse`:** rejected; language is a render-time decision
  (`render/language.py`) with its own confidence gate, and it has no witness.

## Open questions and risks

Decisions needed from the user (also listed in the report):

1. **Restricted PDFs (#44).** When `allow.extract` is False: refuse the conversion (exit 3,
   `--allow-restricted` to proceed and flag), or always proceed and flag? The plan assumes
   refuse-by-default.
2. **OCR engine.** OCRmyPDF/Tesseract are not installed here. Install them for the page checks
   suite (`paru -S ocrmypdf tesseract tesseract-data-eng`), or accept that `scan.pdf`'s
   page check runs only where they exist (skip with a reason)? The plan assumes the latter
   with a fake runner in the fast tests.
3. **Docling OCR as a second runner.** Worth a `DoclingRunner` behind the same protocol for
   machines with a GPU and no Tesseract? Not in the plan by default.
4. **Remote alt text (#57).** Which provider: Claude vision through the `anthropic` SDK (the
   SPEC's choice; the implementer must read the `claude-api` skill), or something else? Any
   redaction requirement before images leave the machine?
5. **Page image widths (#62).** Accept the storage cost for the published corpus, or render
   1600 px only for documents under N pages?
6. **The corpus list is duplicated** (`web/src/docs.ts:SAMPLE_DOCS`, `tests/pages/corpus.py:
   DOCUMENTS`, `samples/README.md`). Move it to one `samples/corpus.json` read by all three?
   Not in the plan; it touches the workers' files.
7. **`scan.pdf` is a scan of fw9.** For a page check with `min_recall` it is ideal (the
   ground truth is fw9's text layer); confirm that is acceptable as the OCR fixture.

Risks:

- **Tag trees that lie.** A trusted tag tree with wrong `/H` levels would push wrong facts.
  Mitigation: `trusted` requires 80% char coverage under standard roles, levels are only
  *filled* when the heuristic has no style evidence, and disagreement lowers confidence
  rather than changing roles. Validate on fw9, p17, pima (tagged) in U20.
- **Kendall tau on few regions is noisy.** `ORDER_MIN_REGIONS = 4` and a per-document
  summary in the conversion output; U24 tunes the threshold against the `contains_in_order`
  xfails.
- **Section nesting breaks a flat consumer somewhere.** `flow()` is the only migration path;
  U21 greps every `root.children` reader (`make_chunks`, `toc_entries`, `page_text_sizes`,
  `figure_contexts`, `hybrid.merge`, `flag_structure`, `choose_title`, `review`).
- **Facts bloat `document.json`.** Facts with weight 0 and no severity (`prior`, `link`)
  are the common case. If the budget appendix grows past 20%, drop `prior` from
  serialization (it is recomputable from `source`).
- **Parallel workers touch `html.py`** (`#1`, review flags). Wave 1 edits `html.py` in one
  place only (the `review_items` call); the renderer changes are in wave 2.

## Next implementation step

Run wave 1 of `phase-next-plan.md`: U1 (geometry), U2 (model: `Source.TAGS`, span
validation), U3 (confidence + review over the ledger, with `legacy_facts` reading today's
`needs`/`warn`/`why`), U4 (tags), U5 (links), U6 (OCR), U7 (title), U8 (row headers), U9
(original vs working PDF, public/internal names), U10 (#40), U11 (#47 extraction), U12
(sidecars), U13 (audit/doctor), U14 (#57), U15 (page checks), U16 (CI), U17 (headers and the
total transfer budget). All of them are new modules or files outside the workers' set, so they
can start now. Wave 2 starts when the workers' point fixes have merged into `main`.
