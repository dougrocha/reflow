# Phase next: work units and waves

Companion to `phase-next.md` (read its Usage and Shape sections first). Base branch:
`feat/table-evidence` plus the scaffold commit `feat(model): scaffold evidence ledger …`.
Every unit is a self-contained brief: an implementer who has not seen the design discussion
can act on it.

## Ground rules for every unit

- Work in your own worktree branched from the integration branch; merge back with
  `git merge --no-ff`. Commits are conventional (`feat(evidence): …`, `fix(tables): …`,
  `test(pages): …`), with no `Co-Authored-By` and no AI attribution (AGENTS.md).
- Run the fast tests from the worktree root with
  `/home/doug/dev/work/reflow/.venv/bin/python -m pytest -o pythonpath=src -q`. Never set
  `PYTHONPATH=`. Page checks: add `-m pages -k <slug>`. Web: `cd web && bun run typecheck &&
  bun run lint && bun run build`.
- Do not install anything; do not use pip, uv or pipx. If a tool is missing (tesseract,
  ocrmypdf, ruff, mypy), make the code degrade and the test skip with a reason, and say so in
  the report.
- Only the files a unit *owns* may change. A unit that needs an edit elsewhere lists it under
  "asks", and the wiring unit (U18) or the owner makes it.
- Every scaffold body you implement loses its `raise NotImplementedError` and its `TODO(Ux)`
  comment. A scaffold function you do not implement stays as it is.
- Page checks JSON: keep the hand formatting; one assertion per line; `xfail` only for a defect
  you verified against the page image.
- Report: files changed, tests added, the acceptance command and its output, and anything
  you could not do.

## Waves

Wave 1 units touch new modules or files outside the point-fix workers' set
(`analyze/layout.py`, `extract/tables.py`, `render/html.py` except one function,
`web/src/**`, existing page-check JSON). Wave 2 starts when those workers have merged. Wave 3 is
the layout split, after everything else that edits `layout.py`.

| Wave | ID | Title | Model | Closes | Depends on | Parallel with |
|---|---|---|---|---|---|---|
| 1 | U1 | Geometry module | haiku | part of #56 | — | all of wave 1 |
| 1 | U2 | Model: `Source.TAGS`, span and fact validation | haiku | — | — | all |
| 1 | U3 | Confidence registry, scorer and review reader over the ledger | sonnet | #42 (core) | U2 | U1, U4–U17 |
| 1 | U4 | Tag tree and bookmarks extractor | sonnet | #43 (read side) | U2 | all |
| 1 | U5 | Link annotations extractor | haiku | #43 (links read side) | U2 | all |
| 1 | U6 | OCR stage | sonnet | #41 | U2 | all |
| 1 | U7 | Title choice from evidence | haiku | #49 (choice) | U2 | all |
| 1 | U8 | Row headers and header bands post-pass | haiku | #51 (model side) | — | all |
| 1 | U9 | Original kept, working copy internal, public/internal output names | haiku | #44, #63 (names) | — | all |
| 1 | U10 | Hybrid paragraphs joined across page breaks | haiku | #40 | — | all |
| 1 | U11 | Faster character extraction and chunk sizing | sonnet | #47 (extract half) | — | all |
| 1 | U12 | Per-page layout sidecars | haiku | #48 (writer) | — | all |
| 1 | U13 | `reflow audit` and `reflow doctor` | haiku | #64 | U4 (soft) | all |
| 1 | U14 | Device `auto` and a remote alt-text provider | sonnet | #57 | — | all |
| 1 | U15a/b | Page checks for the 16 samples without one | haiku ×2 | #54 (pages) | — | all |
| 1 | U16 | CI workflow, ruff/mypy config, README | haiku | #55 (CI, README) | — | all |
| 1 | U17 | Security and cache headers; total-transfer budget measured | haiku | #63 (headers), #46 (measure) | — | all |
| 1 end | U18 | Wire wave 1 into `convert.py` and the CLI | haiku | #41 (now), #44, #48, #49, #51, #57 | U3, U6, U7, U8, U9, U12, U14 | — (runs alone) |
| 2 | U20 | `fuse`: witnesses recorded as facts, attributes filled | sonnet | #43, #58 | U18, U4, U5 | U21–U36 except U24 |
| 2 | U21 | Sections in the tree, `flow()`, section rendering and chunking | sonnet | #59 (sections) | U18 | U20, U23–U36 |
| 2 | U22 | Footnotes as NOTE and noteref | sonnet | #59 (notes), #18 | U21, U23 | U20, U24–U36 |
| 2 | U23 | Inline span rendering and the page checks `links` check | haiku | #43 (output), #59 (links) | U18 | U20, U21, U24–U36 |
| 2 | U24 | Calibration test and weight tuning | sonnet | #42 (done-when), #58 (done-when) | U20, U22 | U25–U36 |
| 2 | U25 | Per-block `lang`, logical CSS, title kept on page 1 | haiku | #53, #49 (render) | U23 | U20–U22, U24, U26–U36 |
| 2 | U27 | Form control names and groups | sonnet | #45 | U18 | all of wave 2 |
| 2 | U28 | Remaining ResNet tables | sonnet | #17 | — | U29, U30 (merge serially) |
| 2 | U29 | Arabic wrapped lines in logical order | sonnet | #37 | — | U28, U30 |
| 2 | U30 | FRCP chained legal labels | sonnet | #39 | — | U28, U29 |
| 2 | U31 | Web data layer on sidecars; internal files out of `public/`; labels from `review.json` | sonnet | #48, #63, #64 (link) | U12, U9, U3 | U32–U36 |
| 2 | U32 | Viewer first load under 200 KB | sonnet | #46 | U17 | U31, U34–U36 |
| 2 | U33 | Page images at two widths with `srcset` | haiku | #62 | U32 | U31, U34–U36 |
| 2 | U34 | Home page opens `/view/<slug>` | haiku | #60 | — | all of wave 2 |
| 2 | U35 | Corpus scorecard and the §6 performance test | sonnet | #54 (scorecard), #55 (perf) | U15, U16 | all |
| 2 | U36 | Table header ids, row-header rendering, focus only on overflow | haiku | #51 (render) | U8 | all except U25 |
| 3 | U40 | Split `analyze/layout.py`; retire `legacy_facts` | sonnet | #56 | every wave-2 unit that edits `layout.py` | — |
| 3 | U41 | Parallel per-page analysis | sonnet | #47 (analyze half) | U40 | — |
| 3 | U42 | Docs: SPEC, HANDOFF, README, scorecard committed | haiku | — | U35, U40 | — |

Within a wave, no two units edit the same function. Where two units need the same file
(`convert.py`, `cli.py`, `render/html.py`, `DocumentViewer.tsx`) the table's dependencies
serialize them, and the briefs name the functions each owns.

---

## Wave 1

### U1 — Geometry module

- **Model:** haiku. **Closes:** the `_area` duplication named in #56 (the callers switch in U40).
- **Owns:** `src/reflow/analyze/geometry.py`, `tests/test_geometry.py`.
- **Scaffold:** `analyze/geometry.py` (all signatures present).
- **Do:** implement `area`, `intersection`, `overlap`, `share`, `iou`, `inside`, `union`,
  `horizontal_overlap`, `vertical_gap`. Semantics must match the existing helpers exactly,
  so U40 can swap them in without changing output: `area` as `layout.py:_area` (line ~2117),
  `overlap` as `layout.py:_overlap`, `share` as `hybrid.py:_share`, `inside` as
  `layout.py:_inside` (slack on all four sides).
- **Tests:** property-style cases: disjoint, touching, nested, identical, inverted boxes;
  `share(a, a) == 1`, `iou` symmetric, `union([])` is None. One test asserts equality with
  the three existing private helpers on 50 random boxes (import them; they still exist).
- **Accept:** `pytest -o pythonpath=src -q tests/test_geometry.py` passes; the full fast
  suite passes.

### U2 — Model: `Source.TAGS`, validation of spans and facts

- **Model:** haiku. **Closes:** nothing by itself; unblocks U3–U7.
- **Owns:** `src/reflow/model.py` (only `Source`, `Fact`, `Span`), `tests/test_model_evidence.py`.
- **Do:**
  1. Add `TAGS = "tags"` to `Source` (the PDF's own tag tree, bookmarks and link annotations
     as a witness). Replace the `source = Source.HEURISTIC  # placeholder` lines in
     `extract/tags.py` (two) and `extract/links.py` (one) with `Source.TAGS`.
  2. `Span.__post_init__`: raise `ValueError` for `end <= start`, `start < 0`, or `kind` not in
     `("link", "noteref")`.
  3. `Fact.__post_init__`: `code` must be lower-case with no spaces; `data` values must be
     JSON scalars or lists of scalars (raise `TypeError` otherwise).
  4. A helper on `Node`: `def fact(self, code: str, source: Source, detail: str = "",
     **data) -> Fact` that appends and returns the fact (saves every engine a line).
- **Tests:** extend `tests/test_model_evidence.py`: invalid spans and facts raise; `node.fact`
  appends; `Source("tags")` round-trips; the web type `source` union in
  `web/src/lib/inspect.ts` needs no change (it is a string).
- **Accept:** fast suite passes.

### U3 — Confidence registry, scorer and review reader

- **Model:** sonnet. **Closes:** the core of #42 (the done-when is U24).
- **Owns:** `src/reflow/analyze/confidence.py`, `src/reflow/analyze/review.py`,
  `tests/test_confidence.py`, `tests/test_review.py`; one function in
  `src/reflow/render/html.py`: `review_items` (make it `return review.items(doc)` after
  `confidence.apply(doc)`, keep the name so `render_html` and `tests/test_render_html.py` are
  untouched; delete its body and the `REVIEW_THRESHOLD` constant).
- **Scaffold:** `confidence.py` (`CODES`, `ROLE_THRESHOLD`, `Score`, `prior_fact`, `score`,
  `apply`, `legacy_facts`, `facts_of`), `review.py` (`items`, `item_for`, `summary`).
- **Do:**
  1. `prior_fact`: `Fact("prior", node.source, f"{node.source.value} prior",
     {"value": round(node.confidence, 3)})`. `apply` appends it once (idempotent: skip when a
     `prior` fact exists) **before** calling `legacy_facts`, then sets
     `node.confidence = score(node.facts, page_facts).value`. Page facts: the `PageInfo.facts`
     of `node.page`; their weights apply to every node on the page (that is how
     `order-disagreement` and `ocr-page` lower a page's nodes).
  2. `score`: additive, clamped to [0, 1]; `reasons` are the labels of facts with non-zero
     weight, by `|weight|` descending, then code. Unknown code → `KeyError` (a test asserts
     this: silent unknown codes are how lists drift).
  3. `legacy_facts(node)`: the bridge from today's attrs, one fact per signal, source
     `node.source`:
     - `attrs["needs"] == "alt"` → `alt-missing`; `"label"` → `label-missing`;
     - `attrs["warn"]` in `CODES` → that code (`table-collapsed`, `heading-fragment`,
       `suggested-*`); unknown warn → `KeyError` with the value named;
     - `attrs["method"] == "aligned"` on a TABLE → `aligned-table` with `detail=attrs["why"][0]`;
     - a heuristic TABLE with `header_rows` → `header-guess`;
     - `UNHELD_WHY` (`layout.py:2098`, import the constant) in `attrs["why"]` → `unheld-lines`;
     - `"reading order: columns (soft gutter"` prefix in a `why` entry → `soft-columns`
       (append it to the node, not the page, in this bridge);
     - `attrs.get("unicode_errors", 0) > 0` → `unicode-errors`.
     Facts already present with the same code are not duplicated (compare `code`).
  4. `review.items`: document facts (root) → items with `role "doc"`, `page None`; page facts
     with a severity → items with `id f"page:{n}"`, `role "page"`, `bbox None`,
     `pageSize [w, h]`; nodes: skip `ARTIFACT`; `worst` = an error fact, else a warning fact,
     else below-threshold → `severity "warning"`, `warn` = `"low-confidence"` and
     `label "Low-confidence structure"` (add that code to `CODES`, weight 0, scope node,
     severity None: it is derived, never appended). Keep `needs`/`warn` for compatibility:
     `needs` = the error fact's code when that code is in `("alt-missing", "label-missing",
     "ocr-missing", "title-suspect", "extract-forbidden")` mapped back to the old short
     names (`alt`, `label`, `ocr`, `title`, `extract`); `warn` = the warning code. Add
     `label` and `reasons`. The language items that `html.review_items` produced from
     `resolve_language` move here unchanged in shape: `review.items` calls
     `resolve_language(doc)` and emits a doc item with `warn = choice.issue` (import from
     `render.language`; no cycle, `render.language` imports only the model).
  5. `summary(review)`: `{"errors", "warnings", "pages"}`.
- **Tests:** `test_confidence.py`: prior recorded once; additive clamp; page facts lower
  nodes; unknown code raises; `legacy_facts` on a dict of representative attrs (one case per
  bullet above). `test_review.py`: a doc with a figure without alt (error, `needs == "alt"`),
  a table with `table-collapsed` (warning), a paragraph on a page with
  `order-disagreement` (page item + the paragraph only if below threshold), the language
  item; order of items; `summary`. `tests/test_render_html.py` must pass unchanged.
- **Accept:** fast suite passes; `grep -n REVIEW_THRESHOLD src/` finds nothing;
  `review.json` of `reflow convert samples/fw9.pdf -o /tmp/fw9` has the same `needs` items as
  before plus `label` on every item (compare counts against a conversion from the base
  branch).

### U4 — Tag tree and bookmarks extractor

- **Model:** sonnet. **Closes:** the read side of #43 (headings, alt, scope); `fuse` (U20)
  consumes it.
- **Owns:** `src/reflow/extract/tags.py`, `tests/test_tags.py`, a tagged fixture builder in
  `tests/conftest.py` (`make_tagged_pdf`: additive, do not change `make_pdf`).
- **Scaffold:** `extract/tags.py` (`TagElement`, `TagPage`, `Bookmark`, `read_tags`,
  `read_bookmarks`, `TagWitness`, `BookmarkWitness`, `ROLE_OF_TAG`, `TRUSTED_SHARE`).
- **Do:**
  1. `read_tags`: with pikepdf, resolve `/RoleMap` once; walk `/StructTreeRoot /K` depth
     first carrying the inherited `/Pg`; leaves are ints (MCIDs on the inherited page),
     `/MCR` dicts (`/Pg`, `/MCID`) or `/OBJR` (skip). Collect per element the MCIDs by page.
     With pdfplumber (open the same path once, `pdf.pages[n-1].chars`), group chars by
     `mcid` → text (chars in content order, a space where `x0` jumps more than a third of the
     size) and box (union). An element's text and box are the join of its MCIDs on that page;
     an element whose MCIDs fall on two pages yields two `TagElement`s with the same tag.
     `tagged_share` = chars under standard roles (keys of `ROLE_OF_TAG` except `/Div`,
     `/Span`, `/NonStruct`, `/Artifact`, `/Document`, `/Part`, `/Sect`, `/Art`) ÷ page chars.
     `/Alt`, `/ActualText`, `/A /Scope` (also `/Scope` on `/TH` attribute objects) read when
     present. Keep every value a plain `str`/`float` (no pikepdf objects escape).
  2. `read_bookmarks`: `/Outlines /First … /Next` recursively with level; `/Dest` or
     `/A /S /GoTo` with `/D`; a name or string resolves through `pdf.Root.Names.Dests` (name
     tree) or `pdf.Root.Dests`; the page is the index of the destination's page object
     (`objgen` identity); `top` from `/XYZ left top zoom` or `/FitH top`, converted to the
     top-left origin with the page's mediabox height.
  3. `TagWitness.open`: `None` when `read_tags` returns `{}`. `claims(page)`: elements
     flattened depth first; `Claim(bbox, ROLE_OF_TAG.get(tag), text[:40] + "…" + text[-20:],
     attrs)` with `level` for `/H1`–`/H6` (and for `/H` by nesting depth under `/Sect`),
     `alt`, `actual_text`, `scope`; `trusted = tagged_share >= TRUSTED_SHARE`.
  4. `BookmarkWitness.claims`: a bookmark on `page` whose title (whitespace-collapsed,
     case-folded) equals or is a prefix of a line of `page_texts[page]` yields
     `Claim(bbox=None?)` — no: claims need a box. Give the claim the full page width and the
     band `[top - 2, top + 14]` when `top` is known, else skip the bookmark. Trusted per the
     class docstring.
- **Tests:** build a tagged PDF with pikepdf (`/StructTreeRoot`, a `/P`, an `/H1` and a
  `/Figure` with `/Alt`, marked content `BDC … EMC` with MCIDs in the content stream, two
  pages, an outline with two bookmarks). Assert texts, boxes within 1 pt, roles, `alt`,
  `tagged_share == 1.0`, bookmark pages and levels. Against `samples/fw9.pdf`: page 1 yields
  `/H2`–`/H4` elements and `/TH` cells (counts from the probe in the design: 6 `/H2`, 12
  `/H3`, 8 `/TH` across the document); against `samples/p17.pdf`: 122 bookmarks, 90% with a
  page. Mark the sample tests `@pytest.mark.skipif(not path.exists())`.
- **Accept:** `pytest -o pythonpath=src -q tests/test_tags.py`; the fast suite passes;
  `read_tags(samples/p17.pdf)` on 142 pages runs in under 20 s (print the time in the report).

### U5 — Link annotations extractor

- **Model:** haiku. **Closes:** the read side of #43's links.
- **Owns:** `src/reflow/extract/links.py`, `tests/test_links.py`.
- **Scaffold:** `extract/links.py` (`Link`, `read_links`, `LinkWitness`, `offsets_of`,
  `ANCHOR_TOLERANCE`).
- **Do:** `read_links` per the module docstring; rectangles converted to top-left origin and
  the page's rotation (reuse `reflow.extract.objects.to_top_left` if its signature fits a
  pikepdf page; otherwise compute from the mediabox/cropbox and `/Rotate`). Words from
  pdfplumber `extract_words(keep_blank_chars=False)`; a word belongs to a link when its
  centre lies in the rectangle. Named destinations resolve as in U4 (copy the small helper;
  U40 merges the two). `offsets_of`: find the words as a run in `text` ignoring whitespace,
  soft hyphens (U+00AD) and case; return the char offsets in `text`.
- **Tests:** a pikepdf fixture with one `/URI` link and one `/GoTo` link over known words
  (`tests/conftest.py: make_pdf` gives a page; add annotations in the test). Assert targets,
  kinds, words and `offsets_of` on a text with a soft hyphen. On `samples/p17.pdf` page 3:
  8 links, all `/URI` (from the probe); skip if the sample is missing.
- **Accept:** `pytest -o pythonpath=src -q tests/test_links.py`; fast suite passes.

### U6 — OCR stage

- **Model:** sonnet. **Closes:** #41 (both halves; the wiring is U18).
- **Owns:** `src/reflow/ingest/ocr.py`, `tests/test_ocr.py`.
- **Scaffold:** `ingest/ocr.py`.
- **Do:**
  1. `needs_ocr(doc)`: SCANNED pages; MIXED pages only when `MIN_LETTER_SHARE` is not met.
     The letter share needs text: compute it with pypdfium2 (`page.get_textpage().
     get_text_range()`) inside `needs_ocr`, so the function needs only the `Document` and the
     working path (change the signature to `needs_ocr(doc, working: Path)`; update the
     docstring).
  2. `ocr_pages`: write to `working.with_suffix(".ocr.tmp")`, then `os.replace`. With
     `runner is None` return an `OcrResult(attempted=pages)` and nothing written.
     `OcrUnavailable` from the runner → same, `runner = "unavailable"`. Per-page failures are
     not available from OCRmyPDF; treat the run as all-or-nothing and put the error in
     `failed[0]`.
  3. `OcrmypdfRunner.run`: try `import ocrmypdf` and `ocrmypdf.ocr(src, dst, pages=…,
     skip_text=True, output_type="pdf", language="+".join(langs), progress_bar=False)`; else
     the binary via `subprocess.run([... "--pages", "1,3-5", "--skip-text", ...], check=True)`;
     neither → `OcrUnavailable`.
  4. `record(doc, result, scanned)`: for `n in result.done`: `PageInfo.facts += Fact("ocr-page",
     Source.OCR, f"text recognized by {result.runner}")`; for scanned pages not done:
     `Fact("ocr-missing", Source.HEURISTIC, "image-only page, no text layer")`; if any
     missing: `doc.root.facts += Fact("ocr-doc", …, f"{k} image-only pages without text")`.
  5. `make_runner("auto" | "none" | "ocrmypdf")`.
- **Tests:** a `FakeRunner` that copies `src` to `dst` after stamping a text object onto the
  requested pages with pikepdf (reuse `make_pdf`'s font setup), so the pipeline is tested
  without Tesseract; `needs_ocr` on `make_pdf(["text", "scan", "scan+text"])` → `[2]` (the
  `scan+text` page has a good layer) ; `record` writes the facts; `ocr_pages` with runner
  `None` writes nothing and leaves the file byte-identical; `OcrmypdfRunner` with neither
  module nor binary raises `OcrUnavailable` (monkeypatch `shutil.which` and
  `importlib.import_module`).
- **Accept:** `pytest -o pythonpath=src -q tests/test_ocr.py`; fast suite passes.
- **Asks (for U18):** `convert(..., ocr: str = "auto")` and `--ocr` on the CLI; the CLI
  summary prints `N image-only pages without text` in red when `ocr-missing` items exist.

### U7 — Title choice from evidence

- **Model:** haiku. **Closes:** the choice half of #49 (rendering on page 1 is U25).
- **Owns:** `src/reflow/analyze/title.py`, `tests/test_title.py`.
- **Scaffold:** `analyze/title.py`.
- **Do:** `candidates`: meta title, bookmark title, the largest-font heading among the
  nodes of the first page that has headings (the logic of `layout.choose_title`,
  `layout.py:2080-2092`; copy it, do not import it), Docling's `font_size == 1000.0` H2 when
  present, the filename stem. `score`: letter share = letters ÷ non-space chars; reject
  under `MIN_LETTER_SHARE`; reject any `unicode_errors > 0` (`Node.attrs.get("unicode_errors")`
  when present); word count outside `[MIN_WORDS, MAX_WORDS]` halves the score; agreement
  (same word set, case-folded) with another candidate adds 0.3; origin priors: meta 0.6,
  bookmark 0.6, heading 0.5, docling 0.5, filename 0.2. `choose_title`: best score; ties by
  candidate order; `facts`: `Fact("title-suspect", Source.HEURISTIC, reason)` when the winner
  is the filename or scores under `SUSPECT_SCORE`; `rejected` lists the losers with reasons.
- **Tests:** `"6'17 #i 5"` (the naca case) loses to the filename and is suspect; a meta title
  agreeing with the top heading wins with no fact; a meta title "untitled" (add
  `GENERIC = {"untitled", "document", "microsoft word", "pdf"}` prefixes to reject) loses to
  the heading; the Docling H2 wins over a smaller heading.
- **Accept:** `pytest -o pythonpath=src -q tests/test_title.py`; fast suite passes.

### U8 — Row headers and header bands post-pass

- **Model:** haiku. **Closes:** the model side of #51 (rendering is U36).
- **Owns:** `src/reflow/analyze/row_headers.py`, `tests/test_row_headers.py`.
- **Scaffold:** `analyze/row_headers.py`.
- **Do:** `mark_row_headers` per the module docstring, using `table_evidence.is_number` and
  `tokens`. A cell counts as numeric when all its tokens are numbers or it is a dash
  placeholder (`-`, `–`, `—`). Header rows: `attrs.get("header_rows", 0)` leading rows, or
  rows whose cells are all TH. Needs at least `MIN_DATA_ROWS` data rows and column 0 text in
  at least 60% of data rows. Skip tables where any cell already has `scope == "row"`
  (Docling). `link_header_bands`: when the header has two or more rows and any header cell
  has `colspan > 1`: id `f"{table.attrs.get('anchor', table.id)}-h{r}-{c}"` on every header
  cell; for each data cell, `headers` = the ids of the header cells whose column span covers
  its column, top row first. `apply(root)`: walk all TABLE nodes.
- **Tests:** a 4×3 label-plus-numbers table gains `scope="row"` on column 0 data cells and
  keeps `TH scope col` in the header; a words-only table is untouched; a Docling table with
  `scope="row"` is untouched; a two-row header band with a spanning cell yields `headers`
  lists of two ids on the data cells.
- **Accept:** `pytest -o pythonpath=src -q tests/test_row_headers.py`; fast suite passes.

### U9 — Original kept, working copy internal, public/internal names

- **Model:** haiku. **Closes:** #44; the names half of #63.
- **Owns:** `src/reflow/output.py`, `src/reflow/ingest/load.py` (`normalize` only),
  `tests/test_output.py` (new), `tests/test_ingest.py` (additions).
- **Do:**
  1. `output.py`: split `OUTPUT_NAMES` into `PUBLIC_NAMES = frozenset({"original.pdf",
     "index.html", "manifest.json", "toc.json", "review.json", "chunks", "pages", "figures",
     "assets"})` and `INTERNAL_NAMES = frozenset({"working.pdf", "document.json",
     "alt-text-cache.json", "trace.json", "trace", "layout"})`; `OUTPUT_NAMES = PUBLIC_NAMES |
     INTERNAL_NAMES` (keep the name; `check_replaceable` and the tests use it). Add
     `def is_public(name: str) -> bool`.
  2. `load.py`: `normalize(src, dst, password)` unchanged in behaviour; add
     `def publish_original(src: Path, dst: Path) -> None` that copies the input byte for
     byte (`shutil.copyfile`), and `def extraction_allowed(pdf) -> bool` returning
     `pdf.allow.extract` (already read in `read_meta`; expose it so U18 can refuse).
  3. Asks for U18: `_convert` writes `working = stage / "working.pdf"` via `normalize`,
     `publish_original(pdf, stage / "original.pdf")`, and refuses with
     `PermissionError("…forbids text extraction; pass --allow-restricted…")` when
     `meta["allows_extract"]` is False and the flag is off (open question 1 in the design;
     implement refuse-by-default unless told otherwise). With the flag on, append
     `Fact("extract-forbidden", Source.HEURISTIC, …)` to `doc.root.facts`.
- **Tests:** `test_output.py`: `is_public`, the two sets are disjoint, `check_replaceable`
  still accepts a folder holding only output names. `test_ingest.py`: with an owner-locked
  fixture (`make_pdf(..., password=None)` cannot do owner-only; extend `make_pdf` with an
  `owner_only=True` option that passes `pikepdf.Encryption(user="", owner="x", allow=
  pikepdf.Permissions(extract=False, modify_other=False))`), `publish_original` output is
  byte-identical to the input and `pikepdf.open(dst).is_encrypted` is True with
  `allow.extract` False; `normalize` output is not encrypted (the working copy).
- **Accept:** fast suite passes; `tests/test_convert.py` passes unchanged (it uses
  `OUTPUT_NAMES`).

### U10 — Hybrid paragraphs joined across page breaks

- **Model:** haiku. **Closes:** #40.
- **Owns:** `src/reflow/analyze/hybrid.py` (one new function `join_across_pages(nodes:
  list[Node]) -> list[Node]` and its one call at the end of `analyze_hybrid`, before
  `fix_heading_levels`), `tests/test_hybrid.py` (additions).
- **Do:** for each consecutive pair of top-level nodes where the first is the last `P` of
  page *n* and the second the first `P` of page *n+1*, with no heading, table, figure, list
  or artifact between them in the flow: join when the first does not end a sentence
  (`layout.TERMINAL`, `layout.MODALS` logic as in `_carries_on` / `_paragraph_ends`; import
  `join_wrapped` from `layout` for the hyphen rule, do not copy it) and the second starts in
  lower case or the first ends with a hyphen. The joined node keeps the first node's id and
  page, text `join_wrapped(a.text, b.text)`, `attrs["pages"] = [n, n+1]`, bbox of the first,
  and `attrs["why"] += ["joined with the paragraph that continues on the next page"]`. The
  heuristic engine never splits these, so the join applies only to nodes whose page is in
  `routing.hard` or whose neighbour is.
- **Tests:** two pages, `"infor-"` / `"mation about…"` → one node `"information about…"`;
  a sentence ending with `.` is not joined; a heading between prevents the join; the joined
  node's id is the first node's.
- **Accept:** `pytest -o pythonpath=src -q tests/test_hybrid.py`; fast suite passes.

### U11 — Faster character extraction and chunk sizing

- **Model:** sonnet. **Closes:** the extraction half of #47 (analysis parallelism is U41).
- **Owns:** `src/reflow/extract/__init__.py` (`_chars`, `_font_size`, `_char_angle`,
  `_tracking`, `_FontCache`, `page_lines`), `src/reflow/extract/parallel.py`
  (`chunk_ranges`, `extract_document`, `CHUNK_PAGES`), `src/reflow/extract/tables.py`
  **only** `find_tables` and `candidate_pages` (replace pdfplumber's ruling detection with
  `Drawing.rules` from `page_drawings`; the point-fix workers edit the aligned-table
  functions, not these two), `tests/test_extract.py`, `tests/test_parallel.py`,
  `tests/test_tables.py` (additions only).
- **Do:**
  1. Cache font, angle, size and ink per text object (`run`) instead of per character:
     `_chars` already tracks `run`; compute `_font_size`/`_char_angle`/`_FontCache.lookup`
     once per run and reuse. Read char boxes in bulk with
     `FPDFText_GetLooseCharBox`/`GetCharBox` in one loop with pre-allocated ctypes doubles
     (no Python allocation per call).
  2. `chunk_ranges(page_count, size=None, jobs=None)`: when `size` is None,
     `size = max(1, ceil(page_count / (jobs * 4)))`; `extract_document` passes `jobs`.
  3. `find_tables`: open the PDF once per call (already) and pass `explicit_vertical_lines`
     / `explicit_horizontal_lines` built from `Drawing.rules` boxes in the page's drawings
     (the caller has them: change `candidate_pages` to return `{page: rules}` and
     `find_tables(path, rules_by_page)`); keep the `ruled` table output identical on the
     page checks.
- **Tests:** output equality: `page_lines` on the first 20 pages of `samples/p17.pdf` before
  and after (serialize the `Line`s from the base branch into
  `tests/fixtures/p17-lines-20.json` first, as the baseline); `chunk_ranges` sizing cases;
  `find_tables` equality on resnet pages 5–7 and budget 127 (same `TableData.rows`).
- **Accept:** page checks `-k "resnet or budget-appendix or p17"` unchanged (same pass/xfail
  table from `tests/pages/report.py`); `time reflow convert samples/p17.pdf -o /tmp/p17
  --no-page-images -j 1` extract under 15 s; `-j 8` at least 4.8× faster than `-j 1` for
  the extract stage (report the `seconds` dict).

### U12 — Per-page layout sidecars

- **Model:** haiku. **Closes:** the writer side of #48 (the web reads them in U31).
- **Owns:** `src/reflow/render/sidecars.py`, `tests/test_sidecars.py`.
- **Scaffold:** `render/sidecars.py`.
- **Do:** `page_sidecar` and `write_page_layouts` per the module docstring. Nodes: every
  node with a bbox on the page, in `root.walk()` order, including table cells and list items
  (the inspector draws them) but with `text` cut at `TEXT_LIMIT`. `attrs` filtered to
  `INSPECTOR_ATTRS`. `facts` serialized with `Fact.to_dict`. `sections` is `[]` until U21
  fills it (leave a comment). `review` is the ids of the page's nodes that have a fact with
  a severity (import `CODES` from `confidence`; no dependency on `review.items`). Write with
  `json.dumps(separators=(",", ":"), ensure_ascii=False)`.
- **Tests:** a two-page document writes `layout/0001.json` and `0002.json`; the shape keys;
  text is cut; attrs filtered; a page with no nodes still gets a file with `nodes: []`.
- **Accept:** `pytest -o pythonpath=src -q tests/test_sidecars.py`; fast suite passes.
- **Asks (for U18):** call `write_page_layouts(doc, out_dir)` in `_convert` next to
  `document.json`; `"layout"` is already in `INTERNAL_NAMES` (U9).

### U13 — `reflow audit` and `reflow doctor`

- **Model:** haiku. **Closes:** #64 (the review-page link is U31).
- **Owns:** `src/reflow/checks/source.py`, `src/reflow/checks/doctor.py`,
  `src/reflow/cli.py` (two **new** commands `audit` and `doctor` only; do not touch
  `convert`), `tests/test_checks.py`, `tests/test_cli.py` (additions).
- **Scaffold:** `checks/source.py`, `checks/doctor.py`.
- **Do:** `audit`: META-001 from `meta["tagged"] and meta["has_struct_tree"]`; META-002
  `title and display_doc_title` (title present but flag off → `warn`); META-003 `lang`;
  META-004 `allows_accessibility`; TXT-001 any SCANNED page → `fail` with the pages;
  TXT-002 fonts: walk each page's `/Resources /Font` with pikepdf, `fail` when a font has no
  `/FontDescriptor /FontFile*` (not embedded) or a Type3/symbolic font with no `/ToUnicode`
  (`warn`); FIG-001: `read_tags` (U4) present → `/Figure` elements without `alt` → `fail`,
  untagged → `skip "untagged"`; TBL-001: `/Table` elements without any `/TH` → `fail`, untagged
  → `skip`; FRM-001: `read_widgets` → widgets without `tooltip` → `fail`. If U4 is not merged
  yet, FIG/TBL return `skip "tags reader not available"` behind a `try: import`. `to_dict`
  gives `{"filename", "passed": bool, "findings": [{"id", "title", "wcag", "matterhorn",
  "status", "detail", "pages"}]}`. CLI: a rich table, `--json` prints the dict, exit 1 when
  `failed`. `doctor`: probes per the docstring, rich table, exit 0 always.
- **Tests:** `audit` on `make_pdf(["text"], title=..., lang=..., tagged=True)` passes META
  checks; on `make_pdf(["scan"])` fails TXT-001 with page 1; `--json` round-trips; `doctor`
  lists every probe name and never raises when `importlib.import_module` raises (monkeypatch).
- **Accept:** `pytest -o pythonpath=src -q tests/test_checks.py tests/test_cli.py`;
  `reflow audit samples/scan.pdf` exits 1 and names 6 pages; `reflow doctor` prints a table.

### U14 — Device `auto` and a remote alt-text provider

- **Model:** sonnet. **Closes:** #57.
- **Owns:** `src/reflow/analyze/enrich.py`, `src/reflow/analyze/docling_layout.py`
  (`make_converter` default `device="auto"` only), `tests/test_enrich.py` (additions),
  `docs/handoff/design/alt-text-remote.md` (a short note on timings and redaction).
- **Do:**
  1. `make_provider(name, **kw)`: `"claude"` → `ClaudeProvider` (read the `claude-api` skill
     before writing it: model id, the messages API with an image block, structured output
     through the same `SCHEMA`, `max_tokens`, error types). `name = "claude"`,
     `cache_id = f"claude:{model}"`, `confidence = 0.6`, `workers = 4`. The API key comes from
     `ANTHROPIC_API_KEY`; missing → `ProviderUnavailable` before any work (same contract as
     `LocalProvider`). Images are downscaled to `MAX_IMAGE_SIDE` as the local provider does.
     An optional `redact: bool` kw (default False) blanks the `FigureContext` text fields
     before sending, for documents whose text must not leave the machine.
  2. A `FakeProvider` in the tests only (`describe` returns a fixed `AltResult`), used to
     test `enrich_figures` end to end with `workers > 1` and the cache key including
     `cache_id`.
  3. `convert.DEVICES` already allows `"auto"`; change the CLI default in U18 (asks).
     `make_converter(device="auto")`: Docling resolves it.
  4. Document measured timings for `--engine hybrid --device cpu` on `samples/resnet.pdf`
     (10 hard pages) in the design note; if no GPU-less run is possible here, say so.
- **Tests:** `make_provider("claude")` without the key raises `ProviderUnavailable`;
  `ClaudeProvider.describe` parses a canned API response (monkeypatch the client) into an
  `AltResult`; `redact=True` sends an empty context; the fake-provider pipeline test.
- **Accept:** `pytest -o pythonpath=src -q tests/test_enrich.py`; fast suite passes without
  the `anthropic` package installed (import it lazily inside the provider).
- **Asks (for U18):** `--device` default `"auto"` on both CLI commands; `--alt-text` help
  names `claude`.

### U15a / U15b — Page checks for the samples without one

- **Model:** haiku, two agents. **Closes:** the pages half of #54.
- **Owns:** new files only under `tests/pages/specs/`, plus `tests/pages/corpus.py:
  DOCUMENTS` (append the missing slugs; the same slugs as `web/src/docs.ts`) and
  `tests/pages/README.md` (one line per new check kind, if any).
- **U15a:** `nchs-bar-chart-2`, `census-p60-273-22`, `cdc-firstline-slides-es-3`,
  `irs-w4-2026-1`, `cdc-hepb-arabic-1`, `scotus-mahmoud-v-taylor-5`, `frcp-2025-20`,
  `nasa-se-handbook-47`.
- **U15b:** `epa-ghg-inventory-2024-41`, `cdc-antibiotics-trifold-1`,
  `cdc-antibiotics-korean-1`, `scan-1` (see the OCR note), `arxiv-1`, `fw9` page 2
  (`fw9-2`), `p17-3` (the links page), `budget-appendix-21` (a blank page: `max_headings 0`,
  `min_recall 100`).
- **Do:** for each page: convert the document (`reflow convert <pdf> -o /tmp/<slug>
  --no-page-images`), open the page image or the PDF, and write 4–8 assertions that describe
  the page as it should be: `min_recall` (the actual recall rounded down to 0.5 unless the
  page is a known loss), `contains_in_order` for the main text flow, `heading` for real
  headings, `table`/`figures` counts, `not_heading` for labels. Mark as `xfail` with a reason
  anything the converter gets wrong today after you have checked the image. For `scan-1`:
  `{"min_recall": 60.0, "xfail": "no OCR yet (#41); passes once U6 and U18 land"}`, and
  `{"contains": ["Request for Taxpayer"]}` likewise xfail; the ground truth is fw9 page 1.
  `arxiv` is not in `web/src/docs.ts`; add it to `DOCUMENTS` only (`"arxiv": "samples/arxiv.pdf"`).
- **Tests:** the new specs themselves. Run `pytest -o pythonpath=src -m pages -k <slug>`
  for each; every non-xfail assertion passes and every xfail fails.
- **Accept:** `python tests/pages/report.py` lists the new pages with no FAIL rows;
  `pytest -o pythonpath=src -q tests/pages/test_checks.py` passes.

### U16 — CI workflow, lint and type configuration, README

- **Model:** haiku. **Closes:** the CI and README halves of #55 (perf is U35).
- **Owns:** `.github/workflows/ci.yml`, `.github/workflows/page-checks-nightly.yml`,
  `pyproject.toml` (new `[tool.ruff]`, `[tool.mypy]` tables and a `lint` dependency group
  only), `README.md`.
- **Do:**
  1. `ci.yml` on pull requests and pushes to `main`: a Python job (`uv sync --group dev
  --group lint`, `uv run pytest -q`, `uv run ruff check src tests`, `uv run mypy src/reflow
  --ignore-missing-imports` with `continue-on-error: true` until the baseline is clean), a
  web job (`bun install --frozen-lockfile`, `bun run typecheck`, `bun run lint`, `bun run
  build`), and a docs job that runs `uv run reflow convert samples/resnet.pdf -o
  web/public/docs/resnet --no-page-images` and `fw9` likewise, starts `bun run start` in the
  background, and runs `bun run a11y resnet fw9`. Cache uv and bun. Target under 10 minutes;
  print the timings in the job summary.
  2. `page-checks-nightly.yml`: cron, `uv run pytest -m pages -q`, caching
  `.pytest_cache/reflow-page-checks` keyed on the samples' hashes; upload `tests/pages/report.py`
  output as an artifact.
  3. `pyproject.toml`: `[tool.ruff] line-length = 100`, `target-version = "py312"`, select
  `E, F, I, UP, B` with `ignore = ["E501"]` for now; `[tool.mypy] python_version = "3.12"`,
  `warn_unused_ignores = true`; `[dependency-groups] lint = ["ruff>=0.8", "mypy>=1.13"]`.
  Do not install them here; the workflow does.
  4. `README.md`: what reflow is (two paragraphs), install (`uv sync`, extras), convert, the
  web app (`bun install`, `bun run docs:build`, `bun run dev`), tests (fast, page checks, a11y),
  where the design docs are. Under 150 lines.
- **Tests:** none beyond `uv run --with pyyaml python -c "import yaml, sys; [yaml.safe_load(
  open(p)) for p in sys.argv[1:]]" .github/workflows/*.yml` — if `uv run` is not allowed,
  validate with `python -c "import json"`-free eyeballing and say so.
- **Accept:** both YAML files parse; `README.md` renders; nothing else changed.

### U17 — Security and cache headers; total-transfer budget measured

- **Model:** haiku. **Closes:** the headers half of #63 and the measurement half of #46
  (enforcement and the viewer diet are U32).
- **Owns:** `web/next.config.ts`, `web/scripts/a11y-check.ts`, `web/src/reflow/core.ts`
  (one additive field `version?: string` on `Manifest` and reading `raw.v` as a string in
  `normalizeManifest`), `src/reflow/render/html.py` **only** `make_manifest` (add `"v":
  sha256(document json)[:12]` — compute it from `doc.to_json(indent=None)` passed in; add a
  `version: str` parameter with default `""` so existing calls work).
- **Do:**
  1. `next.config.ts` `headers()`: for `/docs/:slug/(pages|figures|chunks|assets)/:path*` →
     `Cache-Control: public, max-age=31536000, immutable`; for `/docs/:slug/(manifest|toc|
     review).json` → `public, max-age=0, must-revalidate`; for every route the baseline
     security headers: `X-Content-Type-Options: nosniff`, `Referrer-Policy:
     strict-origin-when-cross-origin`, `X-Frame-Options: SAMEORIGIN`, `Permissions-Policy:
     camera=(), microphone=(), geolocation=()`, and a `Content-Security-Policy` of
     `default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline';
     script-src 'self' 'unsafe-inline' 'unsafe-eval'` in dev and without `'unsafe-eval'` in
     production (Next 16 with Turbopack needs inline scripts; keep it a constant with a
     comment). Verify with `curl -I` against `bun run build && bun run start` that the headers
     are present on `/`, `/view/resnet` and `/docs/resnet/pages/0001.webp`.
  2. `a11y-check.ts`: alongside the HTML transfer, collect every response of the `/view/<slug>`
     navigation through `page.on("response")` with `request.sizes()` (`responseBodySize`)
     and sum by type (document, script, stylesheet, fetch/xhr for the manifest and the first
     chunk). Report `totalTransferBytes` per document, and the breakdown. Do **not** fail on
     it yet (U32 flips the switch); print `over budget (reported only)` when it exceeds
     `TRANSFER_BUDGET_BYTES`. Keep the existing HTML-only check failing as today.
- **Tests:** `bun run typecheck && bun run lint`; `tests/test_render_html.py` gains one
  assertion that `manifest.json` carries `v` when `version` is passed.
- **Accept:** `curl -sI http://localhost:3000/docs/resnet/pages/0001.webp | grep -i
  cache-control` shows `immutable`; `bun run a11y resnet` prints the total transfer for
  resnet (it will be over budget; that is expected and reported only).

### U18 — Wire wave 1 into `convert.py` and the CLI

- **Model:** haiku. Runs alone after U3, U6, U7, U8, U9, U12 and U14 have merged.
- **Owns:** `src/reflow/convert.py` (`convert`, `_convert`, `convert_many` options),
  `src/reflow/cli.py` (`convert`, `convert_many_cmd`, `_print_summary` additions),
  `tests/test_convert.py` (additions), `tests/test_cli.py` (additions).
- **Do**, in `_convert`, in this order (see `phase-next.md` Usage):
  1. `working = out_dir / "working.pdf"`; `normalize(pdf, working, password)`;
     `publish_original(pdf, out_dir / "original.pdf")`. `render_html(..., original_pdf=
     "original.pdf")` unchanged. Everything that read `out_dir / "original.pdf"` as the
     working copy now reads `working` (page images, figures, labels, Docling).
  2. After `ingest`: if `not doc.meta["allows_extract"]` and not `allow_restricted`: raise
     `PermissionError(f"{pdf.name} forbids text extraction (allow.extract is false); pass
     --allow-restricted to convert it anyway and flag it")`; with the flag, append the
     `extract-forbidden` fact. CLI maps `PermissionError` to exit 3.
  3. OCR: `scanned = needs_ocr(doc, working)`; `result = ocr_pages(working, scanned,
     make_runner(ocr))`; `record(doc, result, scanned)`; `timed("ocr", t)`. New `convert`
     parameters: `ocr: str = "auto"`, `allow_restricted: bool = False`.
  4. After the engine: `choice = title.choose_title(nodes, doc.meta.get("title"), None,
     pdf.name)` (bookmarks arrive in U20); `title = choice.text`; `doc.root.facts +=
     choice.facts`.
  5. After `normalize_document` and `flag_structure`: `row_headers.apply(doc.root)`.
  6. Replace nothing in `render_html`; it already calls `review_items` → `confidence.apply`
     + `review.items` (U3).
  7. Next to `document.json`: `write_page_layouts(doc, out_dir)`.
  8. Summary: add `"ocr": {"runner", "attempted", "done"}`, `"title_origin": choice.origin`,
     `"review": review.summary(...)` (read `review.json` back or have `render_html` return
     the list; prefer returning it in the summary dict under `"review_items"` and deleting
     the file read).
  9. CLI `convert`: `--ocr auto|none|ocrmypdf` (default auto), `--allow-restricted`,
     `--device` default `auto`, `--alt-text` help lists `claude`. Summary lines: `N image-only
     pages without text` (red) when `ocr-missing` exists; `Title: <text> (from <origin>)`,
     red when `title-suspect` exists; `N errors, M warnings on K pages (review.json)`.
     `convert-many` gets `--ocr` and `--device auto`.
- **Tests:** `test_convert.py`: a conversion of `make_pdf(["text", "scan"])` writes
  `working.pdf` and `original.pdf`, `layout/0001.json`, has one `ocr-missing` page item and
  one `ocr-doc` doc item in `review.json` (runner `none`), and the original is byte-identical
  to the input; an owner-locked input with `extract=False` raises `PermissionError` and
  leaves no output; with `allow_restricted=True` converts and flags. `test_cli.py`: the exit
  code 3 path and the summary lines.
- **Accept:** fast suite passes; `reflow convert samples/scan.pdf -o /tmp/scan` prints a
  red `6 image-only pages without text` and `review.json` holds 7 errors (6 pages + 1 doc);
  page checks `-k "fw9 or resnet"` unchanged except the `review.json`-dependent checks.

---

## Wave 2

Starts when the point-fix workers' branches are in the integration branch. Re-read the
current `analyze/layout.py` and `render/html.py` before editing: the line numbers in these
briefs are from `200c13f`.

### U20 — `fuse`: witnesses recorded as facts, attributes filled

- **Model:** sonnet. **Closes:** #43 (headings, alt, scope, links in the model), #58.
- **Owns:** `src/reflow/analyze/evidence.py`, `src/reflow/analyze/hybrid.py` (`Routing`
  gains `docling_nodes: list[Node]`; `analyze_hybrid` stores them; `_adopt`'s `reject`
  appends `Fact("docling-rejected", Source.DOCLING, reason, {...})` to `targets[0]`),
  `src/reflow/convert.py` (**only** the block between the engine and `row_headers.apply`:
  build the witnesses, call `fuse`, pass the first bookmark title to `choose_title`),
  `tests/test_evidence.py`.
- **Scaffold:** `analyze/evidence.py`.
- **Do:**
  1. `match_claims`: geometry via `analyze.geometry.share` both ways, `MATCH_SHARE`; tie by
     text key similarity (`difflib.SequenceMatcher` ratio on the keys).
  2. `order_agreement`: Kendall tau-b over the matched pairs' ranks.
  3. `fuse` per the docstring. Facts appended with `node.fact(...)` / `page.facts.append`.
     Fill rules (only when `claims.trusted` and the node lacks the attribute): `alt` on a
     FIGURE from a `/Figure` claim's `alt` (also set `attrs["needs"]` to None and remove the
     `alt-missing` legacy fact by filtering `node.facts`); `scope` on a TH from a `/TH` claim;
     `level`: when a heading node matches a bookmark claim and `attrs["style_level"]` is
     absent (Docling) or the document has fewer than `MIN_HEADINGS_FOR_FILTER` heading
     styles, set `attrs["level"]` and record `bookmark-level`; `fix_heading_levels` is **not**
     re-run (reading order and levels stay the engine's); the renderer honours
     `attrs["level"]` only in `toc_entries` (U21 decides). Links: a `LinkWitness` claim with
     `words` → `offsets_of(words, node.text)` → `node.spans.append(Span(start, end, "link",
     target))`; for `"#p{n}"` targets whose `dest_top` lies within `ANCHOR_TOLERANCE` of a
     heading's top on that page, use that heading's anchor (`render.html.anchor(node)`; move
     `anchor` to `model.py` as `Node.anchor()` if importing render from analyze is a cycle;
     it is: do the move).
  4. `DoclingWitness` per the scaffold. `BookmarkWitness` needs `page_texts`: build it in
     `convert` from the heading and paragraph nodes per page (first 80 chars of each).
  5. `FusionReport` goes into the conversion summary under `"evidence"`.
- **Tests:** synthetic nodes and claims: agreement (tau 1.0, no page fact), a swapped pair
  (tau below the threshold → `order-disagreement` page fact with `data.tau`), a role
  disagreement (heuristic P vs tagged H2 → `role-disagreement`), alt filled and
  `alt-missing` removed, scope filled, a link span placed on the right offsets, an
  untrusted witness fills nothing but still records order facts, two witnesses on one page
  both recorded with their own `source`. Against `samples/fw9.pdf` (end to end through
  `convert`): the figure-less form has no `alt` fills, the `/TH` cells gain `scope`, and the
  `review.json` gains no `order-disagreement` on page 1 (the heuristics read fw9 in order).
- **Accept:** fast suite passes; `reflow convert samples/p17.pdf -o /tmp/p17
  --no-page-images` keeps at least 90% of the URI links and resolvable internal links of
  pages 1–20 as spans (count `/Link` annots with `read_links` vs spans in `document.json`,
  print both); page checks `-k p17` unchanged.

### U21 — Sections in the tree, `flow()`, section rendering and chunking

- **Model:** sonnet. **Closes:** the sections part of #59.
- **Owns:** `src/reflow/analyze/sections.py`, `src/reflow/model.py` (`Document.flow`),
  `src/reflow/render/html.py` (`make_chunks`, `_page_html`, `toc_entries`, `page_text_sizes`,
  `_nest`, and the `render` dispatch for `Role.SECTION`), `src/reflow/render/sidecars.py`
  (`sections` field), `src/reflow/analyze/enrich.py` (`figure_contexts`: iterate
  `doc.flow()`), `src/reflow/analyze/table_evidence.py` (`flag_structure` already recurses;
  make `_heading_warnings` see siblings within a SECTION: it does, via `visit(node)`),
  `src/reflow/convert.py` (one line: `doc.root.children = nest_sections(doc.root.children)`
  after `row_headers.apply` and before `render`), `tests/test_sections.py`,
  `tests/test_render_html.py` (additions), `web/src/lib/source-region.ts` and
  `web/src/app/api/source/[slug]/[page]/route.ts` (serve `sections` from the sidecar; keep
  the client arithmetic as the fallback for old output).
- **Do:**
  1. `nest_sections` per the docstring; `flow()` yields content in reading order.
  2. Every consumer that iterated `doc.root.children` switches to `doc.flow()`:
     `make_chunks`, `toc_entries`, `page_text_sizes`, `figure_contexts`, `hybrid.merge`
     (runs before nesting; leave it), `review.items` (walks; leave it), `choose_title`
     (receives `nodes` before nesting; leave it). `grep -n "root.children" src/` must show
     only `convert.py` assignments and `sections.py` afterwards.
  3. Chunking: a new chunk may start at a page that opens a level-2 section (the first node
     of the page is a SECTION with `level == 2`, or the heading of one), replacing the
     `nodes[0].role == Role.H2` test.
  4. Rendering: `_page_html` renders the page's nodes with section fragments: walking the
     page's flow, open `<section aria-labelledby="{heading anchor}">` when the heading is on
     this page, `<section aria-label="{heading text} (continued)">` when the section started
     on an earlier page, nested as in the model; close at page end. `toc.json` and the
     manifest TOC are unchanged in shape (built from `flow()`).
  5. Sidecar `sections`: `[{"id": heading id, "level", "bbox": section_region(section, page)}]`.
  6. `/api/source` returns `sections` when the sidecar has them; `source-region.ts`
     `sectionRegion` uses them when present.
- **Tests:** `nest_sections` on H2/H3/P sequences (nesting, a section crossing a page, text
  before the first heading, H1 ignored); `flow()` order equals the input order; render: a
  section crossing two pages yields `aria-labelledby` on page 1 and `aria-label="… (continued)"`
  on page 2, and `bun run a11y` passes axe's `landmark-unique` / `region` rules on resnet;
  chunk split still happens at a level-2 section; `toc.json` unchanged for the existing
  render tests.
- **Accept:** fast suite passes; page-check suite for `resnet`, `p17`, `fw9` unchanged (sections
  add no text); `bun run a11y resnet p17` zero violations; `web/src/lib/source-region.ts`
  tests (if any) pass; `bun run typecheck`.

### U22 — Footnotes as NOTE and noteref

- **Model:** sonnet. **Closes:** the notes part of #59 and #18.
- **Owns:** `src/reflow/analyze/notes.py`, `src/reflow/render/html.py` (the `Role.NOTE`
  branch of `render`, and a `_note` method), `src/reflow/convert.py` (one line before
  `nest_sections`: `notes.attach_footnotes(doc.root.children, pages, body)`; `body` from
  `layout.body_size(pages)` when `pages` is not None), `tests/test_notes.py`,
  `tests/pages/specs/resnet-*.json` (the page with the footnote: add a `contains` on the
  note text and a new check kind if needed; see below), `tests/pages/checks.py` (a new
  `footnotes` check: `{"footnotes": N}` counts `[role="doc-footnote"]`; and `noterefs`).
- **Do:** per the module docstring. Superscripts: a `Line` whose `size <= 0.75 × body` and
  whose `bottom` sits above the neighbouring line's baseline by more than 0.2 × size, and
  whose text is a marker; `find_references` returns the body line and the char offset of the
  marker within the *node's* text (join the block's lines as `Block.text` does: find the
  marker in `node.text` after the preceding word). Rendering: the reference
  `<a role="doc-noteref" href="#n-{note.id}" id="r-{note.id}">{marker}</a>` as a span (the
  renderer applies `node.spans` generically, U23; this unit adds the `noteref` kind to it),
  the note `<aside role="doc-footnote" id="n-{id}"><a href="#r-{id}">{marker}</a> {text}</aside>`
  at the page's end. Docling NOTE nodes (no marker) render as today.
- **Tests:** synthetic page with a body line holding a superscript `1` and a foot paragraph
  `1 Footnote text`: one NOTE with marker `1` at the page end, the span on the body node at
  the right offsets, HTML with the two roles and matching ids; no reference → no change;
  two notes on one page keep their order.
- **Accept:** resnet's footnote (page 1, the arXiv/affiliation note, verify on the image)
  renders as a noteref/footnote pair; page checks `-k resnet` passes with the new assertion;
  `bun run a11y resnet` zero violations.

### U23 — Inline span rendering and the page checks `links` check

- **Model:** haiku. **Closes:** the output half of #43's links, #59's links.
- **Owns:** `src/reflow/render/html.py` (a new module function `inline(node: Node) -> Markup`
  used wherever `escape(node.text)` or `linkify(node.text)` is applied to a block's text:
  headings, paragraphs, list items, cells, captions, notes; `linkify` runs only on the
  stretches not covered by spans), `tests/test_render_html.py` (additions),
  `tests/pages/checks.py` (`links` check: `{"links": [{"text": "see chapter 10", "href":
  "#p…" | "https://…" | {"prefix": "#p"}}]}` asserting an `<a>` whose text contains `text`
  and whose href equals or starts with the given value), `tests/pages/README.md` (the row),
  `tests/pages/specs/p17-3.json` (two `links` assertions for the URI links on that page;
  U15b created the file; add only).
- **Do:** `inline`: escape the text, then wrap each span's range in order; overlapping spans
  → keep the first; `link` → `<a href="{target}">`, with `rel="noopener"` for `http(s)`;
  `noteref` → `<a role="doc-noteref" href="#n-{target}" id="r-{target}">`; internal `#p12`
  targets go through the existing page-link placeholder mechanism (`PAGE_LINK` /
  `resolve_links`) so they point at the right chunk file.
- **Tests:** a paragraph with one link span and one noteref span renders both and escapes
  `<` outside and inside; a span across a `linkify` URL does not double-wrap; the `links`
  page check passes and fails on the right inputs (`tests/pages/test_checks.py`).
- **Accept:** fast suite passes; page checks `-k p17-3` passes its `links` assertions after U20
  is merged (until then they are `xfail` with reason "U20 not merged").

### U24 — Calibration test and weight tuning

- **Model:** sonnet. **Closes:** the done-when of #42 and #58.
- **Owns:** `tests/pages/test_calibration.py` (new), `src/reflow/analyze/confidence.py`
  (`CODES` weights and `ROLE_THRESHOLD` values only), `src/reflow/analyze/evidence.py`
  (`ORDER_TAU_MIN`, `ORDER_MIN_REGIONS` only), `docs/handoff/design/calibration.md`.
- **Do:** the test converts every document with page-check specs (reuse `tests/pages/corpus.py`),
  joins each spec's `xfail` assertions with the document's `review.json`, and asserts:
  (a) at least 80% of the pages with an xfail carry at least one review item on that page;
  (b) every page with an xfail `contains_in_order` carries an `order-disagreement` item
  **when the document is tagged or the page is a hybrid hard page** (otherwise there is no
  witness; list those pages in the report, do not fail on them); (c) the item counts for
  `budget-appendix`, `p17` and `maricopa-directory` are at least 20 each; (d) no document's
  item count exceeds 5% of its node count (the queue must stay usable). Tune the weights and
  thresholds until it passes; record every change and the before/after table in
  `calibration.md`. Mark the test `pages` and `slow`.
- **Accept:** `pytest -o pythonpath=src -m pages tests/pages/test_calibration.py` passes;
  the fast suite's `test_code_registry_is_well_formed` still passes.

### U25 — Per-block `lang`, logical CSS, title kept on page 1

- **Model:** haiku. **Closes:** #53 and the render half of #49.
- **Owns:** `src/reflow/render/language.py` (new `block_language(text: str, doc_lang: str,
  ltr_lang: str | None) -> str | None`), `src/reflow/render/html.py` (`NodeRenderer._dir` →
  `_lang_dir(text)` returning both attributes; the `Role.H1` branch of `render`),
  `src/reflow/viewer/viewer.css`, `tests/test_language.py`, `tests/test_render_html.py`
  (additions), `tests/pages/specs/cdc-hepb-arabic-1.json` (add a `contains` on an English
  block; U15a created the file).
- **Do:** `block_language`: `detect_latin_language([text])` with `MIN_STOPWORDS` scaled to
  the block (at least 4 for blocks under 40 words) returning a tag only when it differs from
  `doc_lang`'s primary subtag; for RTL documents the existing `ltr_lang` pooling wins for
  LTR blocks (keep that behaviour). `_lang_dir` emits `lang` whenever `block_language`
  returns one, `dir` as today. H1: render `<p class="title" data-node=…>{text}</p>` on its
  page instead of `""` (the shell `<h1>` stays the document's one h1). `viewer.css`: replace
  `text-align: left` with `text-align: start`, `padding-left` with `padding-inline-start`,
  `margin-left/right` with the logical pair, `border-left` with `border-inline-start`.
- **Tests:** an English paragraph in a Spanish document gets `lang="en"`; a short Spanish
  heading in a Spanish document gets nothing; the Arabic leaflet's English blocks keep
  `dir="ltr" lang="en"`; the H1 renders as `<p class="title">` and `index.html` still has one
  `<h1>`; the page checks `resnet-1` "paper title is not in the output" xfail (if the point-fix
  worker for #34 left it) is removed. A screenshot of `samples/corpus/cdc-hepb-arabic.pdf`'s
  standalone `index.html` with headless Chromium (`/usr/bin/chromium --headless=new
  --screenshot`) shows the tables right-aligned; attach the path in the report.
- **Accept:** fast suite passes; page checks `-k "cdc-hepb-arabic or resnet-1"` passes.

### U27 — Form control names and groups

- **Model:** sonnet. **Closes:** #45.
- **Owns:** `src/reflow/analyze/forms.py`, `tests/test_forms_layout.py`, `tests/test_forms.py`,
  `tests/pages/specs/fw9-1.json`, `uscis-i9-1.json`, `irs-w4-2026-1.json` (`fields`
  assertions; the check exists per the README: verify, else add it in `checks.py`).
- **Do:** in `_Planner` (around `forms.py:295-310`): the accessible-name order is tooltip
  (`w.tooltip`, when it is not an internal-looking name: no digits-only tokens, has a space
  or is a dictionary-looking word), the claimed printed label, the table cell's row label or
  column header (the planner knows the cell: `_cell_at`, `forms.py:73-88`; take the header
  cell of that column, else the first text cell of the row), else **no** `aria` and
  `node.fact("label-missing", Source.HEURISTIC, "no tooltip, printed label or cell header")`
  with `attrs["label"] = "none"`. Delete the `_tidy(w.name)` fallback. Groups: adjacent
  checkboxes or radios on one row or one column whose labels are short options, with a
  question line above or left (the planner already finds legends for radios: extend
  `groups()` to checkboxes that share a stem in `w.name` or a row), into a `GROUP` whose text
  is the question. For fw9's tax-classification boxes the legend is "Check appropriate box
  for federal tax classification".
- **Tests:** unit: a widget with name `f1_03`, no tooltip, no label, in a cell under header
  "City" gets `aria == "City"`; with nothing → no aria and a `label-missing` fact; the fw9
  group. Page checks: `fields` assertions for the first few controls of each form, by accessible
  name.
- **Accept:** `reflow convert samples/fw9.pdf -o /tmp/fw9` output has no `aria-label` that
  matches `^[a-z]\d? \d+$`; every `FIELD` with `attrs.label == "none"` has a matching
  `label-missing` review item; page checks `-k "fw9 or uscis-i9 or irs-w4"` passes; `bun run
  a11y fw9 uscis-i9 irs-w4-2026` zero violations.

### U28 — Remaining ResNet tables

- **Model:** sonnet. **Closes:** #17.
- **Owns:** `src/reflow/extract/tables.py` (the aligned-table functions: `_columns`,
  `_assign`, `_table`, `_heading_rows`, `_split_merged`), `src/reflow/analyze/layout.py`
  (`_attach_tables` only if placement is the problem), `tests/test_tables.py`,
  `tests/pages/specs/resnet-5.json`, `resnet-7.json`, `resnet-11.json`, `resnet-12.json`
  (remove the xfails you fix; keep the assertions).
- **Do:** one table at a time, in this order (easiest first): Table 13 (p12: a two-line
  header band and a split VGG row), Table 6 (p7: rows and columns interleaved: the lines
  need splitting at the column stage, see TODO.md), Table 1 (p5), Table 9 (p11), Tables 10
  and 11 (p11: 4×24 grids whose per-class columns come out as paragraphs). For each: dump the
  page's lines (`reflow convert --engine heuristic` writes `trace/0005.json`), find where the
  grid is lost, fix with a rule that is general (describe it in the function docstring),
  then run the whole page-check suite: no regression anywhere is the bar. Stop and report if a
  table needs more than a day; partial progress with removed xfails is a success.
- **Accept:** page-check suite: no FAIL, the fixed checks' `xfail` keys removed; `report.py`
  before/after table in the report; fast suite passes; `conserve.py`
  (`docs/handoff/tools/conserve.py`) on resnet shows no new losses.

### U29 — Arabic wrapped lines in logical order

- **Model:** sonnet. **Closes:** #37.
- **Owns:** `src/reflow/analyze/layout.py` (`join_lines`, `join_wrapped`, `Block.text`),
  `src/reflow/render/language.py` (if a per-line bidi helper is needed),
  `tests/test_layout.py`, `tests/test_language.py`, `tests/pages/specs/cdc-hepb-arabic-1.json`.
- **Do:** the per-line text is already in logical order (`_logical_joined_arabic`); the
  defect is that `Block.text` joins the lines in an order that is right for LTR but the RTL
  block's lines were ordered or joined so that the second line's text precedes the first.
  Find the exact point with the trace of page 1 (compare line order in `trace/0001.json`
  with the block's text), fix it so lines join top to bottom for every script, and make sure
  `join_wrapped`'s hyphen handling is skipped for RTL text. English blocks in the same
  document must not change (assert on the page's English `contains_in_order`).
- **Accept:** the transcript contains "هل أنت معرض للخطر؟" as one run; page checks
  `-k cdc-hepb-arabic` passes; fast suite passes; page-check suite no regressions.

### U30 — FRCP chained legal labels

- **Model:** sonnet. **Closes:** #39.
- **Owns:** `src/reflow/analyze/layout.py` (`marker_of`, `_resolve_romans`, `_list_items`,
  `_join_legal_wraps`, `_nest_items`), `tests/test_layout.py`, `tests/pages/specs/frcp-2025-20.json`
  (U15a) and one more FRCP page with chained labels (new file).
- **Do:** `marker_of` recognizes a chain `(a)(1)`, `(A)(i)` as a list of markers; the item
  for a chain opens the outer level with an empty-text item holding the inner item (a nested
  LIST under the `(a)` item whose first child is `(1) …`); roman vs letter by context (the
  previous sibling marker at the same level: `(h)` → `(i)` is a letter; under `(A)` → roman);
  printed labels stay visible (`attrs["marker"]`, already rendered). Count the remaining
  `^\((?:[a-z]+|\d+|[A-Z]+|[ivx]+)\)` paragraphs before and after on `frcp-2025` and put both
  numbers in the report.
- **Accept:** the count drops from about 50 to under 10; page checks `-k frcp` passes with the
  new assertions; page-check suite no regressions (W-4 and p17 lists especially).

### U31 — Web data layer on sidecars; internal files out of `public/`; labels from `review.json`

- **Model:** sonnet. **Closes:** #48 (server memory, deep links), #63 (files), the review
  link of #64.
- **Owns:** `web/src/lib/docs-data.ts`, `web/src/lib/review.ts` (`issueType` reads
  `item.label` when present; delete `WARNING_LABELS`), `web/src/lib/inspect.ts` (types:
  `facts`, `sections`), `web/scripts/build-docs.ts`, `web/src/app/api/source/[slug]/[page]/
  route.ts`, `web/src/app/(workspace)/inspect/[slug]/page.tsx` (`pageLayout` reads the
  sidecar), `web/src/app/(site)/review/page.tsx` ("not converted" rows link to `/docs/<slug>`
  with an audit section; the audit JSON is produced by `build-docs.ts` running `reflow audit
  --json` into `<DATA_ROOT>/<slug>/audit.json`), `web/src/reflow/react/useReflowDocument.ts`
  and `web/src/reflow/core.ts` (deep links: resolve a heading anchor through
  `manifest.chunks` + a per-chunk `toc` slice: `toc.json` is split into `toc/0001.json` per
  chunk by `render_html`; **ask** U21's owner or do it yourself in `render/html.py:
  render_html` only if U21 has merged; else list it as a follow-up), `.gitignore`.
- **Do:**
  1. `build-docs.ts`: convert into `web/.reflow/<slug>` (`DATA_ROOT`, gitignored), then copy
     only `PUBLIC_NAMES` into `public/docs/<slug>` (read the list by running
     `python -c "from reflow.output import PUBLIC_NAMES; print(*sorted(PUBLIC_NAMES))"`
     through `uv run`, so there is one list). Run `reflow audit <pdf> --json >
     <DATA_ROOT>/<slug>/audit.json` for every sample, converted or not.
  2. `docs-data.ts`: delete `documentIndex` and the in-memory map; `pageLayout(slug, n)`
     reads `<DATA_ROOT>/<slug>/layout/NNNN.json` (`"use cache"`); `reviewItems` no longer
     falls back to `document.json` (old output without boxes: items stay without a box);
     `auditReport(slug)`.
  3. `/api/source`: from the sidecar; `sections` passed through.
  4. Inspector: nodes and trace from the sidecar and `trace/` under `DATA_ROOT`; show
     `facts` in the Details panel (code label and detail; labels come in the sidecar's facts
     through `CODES`? No: the sidecar has codes only. Add `"labels": {code: label}` to the
     sidecar in `render/sidecars.py` — one additive line, you own it for this unit).
- **Tests:** `bun run typecheck && bun run lint && bun run build`; `curl -I
  http://localhost:3000/docs/resnet/document.json` → 404; `/api/source/resnet/3` returns
  nodes and (after U21) sections; RSS of `next start` after opening `/inspect/<slug>?page=1`
  for all 19 documents under 300 MB (`ps -o rss`); a maricopa heading deep link transfers
  under 50 KB beyond its chunk (DevTools or `a11y-check`'s response log).
- **Accept:** the three measurements above, in the report, plus `bun run a11y` zero
  violations.

### U32 — Viewer first load under 200 KB

- **Model:** sonnet. **Closes:** #46.
- **Owns:** `web/src/reflow/react/DocumentViewer.tsx` (imports, the keydown effect, lazy
  boundaries; **not** `PageCard`'s `<img>`, which U33 owns), `web/src/reflow/react/
  FindBar.tsx`, `ShortcutsDialog.tsx`, `web/src/components/ViewerWithInspect.tsx`,
  `web/src/components/documents-table*.tsx` (whatever the home table file is), `web/src/app/
  (site)/page.tsx` (server-side sort), `web/scripts/a11y-check.ts` (flip the total budget to
  failing), `web/package.json` (remove `@tanstack/react-table` if unused afterwards).
- **Do:** `next/dynamic` for `FindBar`, `Sheet`, `ShortcutsDialog`, the dialog viewer and
  `react-resizable-panels`; the keydown effect gets its dependency array; sort the documents
  table on the server and drop `@tanstack/react-table`; measure with `bun run build && bun
  run start` and `bun run a11y resnet` until the total transfer of `/view/resnet` (HTML, JS,
  CSS, manifest, first chunk) is at most 200 KB compressed; then make `a11y-check` fail
  over budget. If 200 KB is not reachable without replacing the viewer, stop at the best
  number, make the budget a documented constant with the measured value, and say so.
- **Accept:** `bun run a11y` passes with the total budget enforced; `bun run typecheck &&
  bun run lint && bun run build`; the verify-reflow-web skill's flow for find, view modes and
  shortcuts still works (screenshots in the report).

### U33 — Page images at two widths with `srcset`

- **Model:** haiku. **Closes:** #62.
- **Owns:** `src/reflow/render/pages.py`, `src/reflow/render/html.py` (`make_manifest`'s
  `images` field only: `{"widths": [800, 1600]}` or `false`), `src/reflow/convert.py`
  (`page_widths: tuple[int, ...] = (800,)` parameter passed to `render_pages`; the CLI flag
  `--page-widths`), `web/scripts/build-docs.ts` (pass `--page-widths 800,1600`),
  `web/src/reflow/core.ts` (`ManifestPage.images: {width, src}[]`), `web/src/reflow/react/
  DocumentViewer.tsx` (**only** the `<img>` in `PageCard`: `srcSet` and `sizes="(min-width:
  64rem) 64rem, 100vw"`), `tests/test_render_pages.py`, `tests/test_render_html.py`.
- **Do:** `render_pages(..., widths=(800,))` writes `0001.webp` for the first width and
  `0001@{w}.webp` for the others, encoded once per width from one render at the largest
  width (downscale with PIL `LANCZOS`); the viewer and the standalone `viewer.js` use
  `srcset` when `images.widths` has more than one entry; old manifests (`images: true`)
  keep working through `normalizeManifest`.
- **Accept:** Lighthouse's "Properly size images" audit passes on `/view/resnet` in original
  mode at DPR 2 (Chromium headless `--emulate` or the verify-reflow-web skill); fast suite
  and `bun run typecheck` pass; report the storage delta for resnet.

### U34 — Home page opens `/view/<slug>`

- **Model:** haiku. **Closes:** #60.
- **Owns:** `web/src/app/(site)/page.tsx`, the documents table component, `web/src/reflow/
  react/ReflowLinks.tsx`.
- **Do:** titles link to `/view/<slug>`; the `ReflowLinks` dialog stays only on `/about` as
  the embed demo, and mirrors `?page=` into the hash (`#reflow=<pdf>&page=N`) and restores it.
- **Accept:** reloading `/view/p17?page=40` reached from the home page returns to page 40;
  `bun run typecheck && bun run lint`; `bun run a11y` zero violations on `/`.

### U35 — Corpus scorecard and the §6 performance test

- **Model:** sonnet. **Closes:** the scorecard of #54 and the perf half of #55.
- **Owns:** `tests/pages/score.py` (new), `tests/pages/README.md`, `web/scripts/
  perf-check.ts` (new), `web/package.json` (`perf` script), `.github/workflows/
  page-checks-nightly.yml` (upload the scorecard; U16 created it), `docs/scorecard/README.md`.
- **Do:** `score.py`: per document: word recall over every page (pypdfium2 text vs
  transcript, `checks.recall`); heading precision/recall against the bookmarks where the
  document has them (`extract.tags.read_bookmarks`; match by normalized text on the same
  page); table-cell F1 against the page checks `table` specs with `exact: true` (cells present ÷
  expected); reading-order agreement against the tag tree's order (`evidence.order_agreement`
  on tagged documents); review items per 100 pages. Output a Markdown table and `--json`.
  `perf-check.ts`: Playwright on `/view/maricopa-directory`: time to first readable content
  (first `[data-transcript]` with text), main-thread long tasks per chunk append (PerformanceObserver
  `longtask`), JS heap after scrolling the whole document (`page.metrics()` /
  `performance.memory`), a TOC jump to the last entry under 1 s; prints a table against the
  §6 budgets and exits non-zero over budget.
- **Accept:** `python tests/pages/score.py` prints the table for all documents with page checks
  pages (commit the first scorecard under `docs/scorecard/2026-MM-DD.md`); `bun run perf`
  prints the four numbers for maricopa (whether or not they pass; report them).

### U36 — Table header ids, row-header rendering, focus only on overflow

- **Model:** haiku. **Closes:** the render half of #51.
- **Owns:** `src/reflow/render/html.py` (`_table` only), `src/reflow/viewer/viewer.js`
  (about 10 lines), `web/src/reflow/react/transcript-style.ts` or the React page card's
  mount effect (one `ResizeObserver` that sets `tabindex` on `.table-wrap` only when
  `scrollWidth > clientWidth`), `tests/test_render_html.py`, `tests/pages/checks.py`
  (`table` spec gains `"row_headers": true`: every data row's first cell is a `th
  scope="row"`), `tests/pages/specs/resnet-5.json`, `resnet-3.json` (add `row_headers`).
- **Do:** `_table`: `scope` from `attrs["scope"]` (`row` or `col`), `id` and `headers` from
  the attrs U8 sets; the wrapper no longer carries `tabindex="0"` statically; the script
  adds it on overflow (and removes it on resize).
- **Accept:** resnet Tables 1 and 3 pass `row_headers`; `bun run a11y resnet
  budget-appendix` zero violations; the budget's 3,688 tables have no static tab stop
  (`grep -c 'tabindex="0"' chunks/*.html` is 0).

---

## Wave 3

### U40 — Split `analyze/layout.py`; retire `legacy_facts`

- **Model:** sonnet. **Closes:** #56.
- **Owns:** `src/reflow/analyze/layout.py` → `geometry.py` (callers), `artifacts.py`,
  `columns.py`, `blocks.py`, `lists.py`, `headings.py`, `figures.py`, `layout.py` (orchestration
  only), `src/reflow/analyze/hybrid.py` (imports), `src/reflow/analyze/confidence.py`
  (`legacy_facts` deleted), `src/reflow/extract/tables.py` (`_area`, `_overlap`,
  `_inside_box` → `geometry`), tests moved alongside.
- **Do:** mechanically, one module per commit, no behaviour change: move functions with
  their constants; a `PageContext` dataclass replaces the 7-tuple in `analyze`; `analyze()`
  under 60 lines; `_caption_for` and `_text` become public (`caption_for`, `node_text`) and
  `hybrid` imports those; every place that set `attrs["needs"]`/`attrs["warn"]` or the
  `why` markers that `legacy_facts` parsed now appends the Fact directly (`node.fact(...)`),
  then delete `legacy_facts`. After every commit: fast suite, then page checks for the documents
  whose pages the moved code touches; at the end the full page-check suite must be identical
  (`report.py` diff empty).
- **Accept:** `wc -l` under 1,000 for every module; `grep -rn "def _area" src/` finds one;
  `analyze()` under 60 lines; page-check suite identical; fast suite passes.

### U41 — Parallel per-page analysis

- **Model:** sonnet. **Closes:** the analysis half of #47.
- **Owns:** `src/reflow/analyze/layout.py` (`analyze`), `src/reflow/extract/parallel.py`
  (a second pool stage), `tests/test_parallel.py`.
- **Do:** after U40 the per-page half of `analyze` (`PageContext` building) is a pure function
  of the page and the document-wide inputs (`body`, `artifacts`, `legend`, `document_offsets`);
  run it on the pool for `jobs > 1` with byte-identical output to `jobs=1`.
- **Accept:** `-j 8` conversion of p17 is at least 0.6 × 8 faster than `-j 1` for `layout`;
  outputs byte-identical (compare `document.json`).

### U42 — Docs

- **Model:** haiku.
- **Owns:** `SPEC.md` (§3 pipeline, §5 model: facts, spans, sections; §6 widths), `TODO.md`
  (close what landed), `docs/handoff/HANDOFF.md` (a new status section), `README.md`
  (commands added this phase), `docs/scorecard/`.
- **Accept:** every command in the README runs; the HANDOFF status lists the merged units and
  the open questions that were decided.
