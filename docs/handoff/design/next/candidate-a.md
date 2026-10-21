# Candidate A: straight-line `_convert`, three deep stages

Runner A. Base: `feat/table-evidence` at `5c8826d`. Scope: U18 (#65), U13 (#64), then wave 2
(U20–U36, #72). Grounded in `convert.py`, `cli.py`, every wave-1 module's public surface, and
the plan's U18/U20–U36 briefs; line references are to this commit.

The one idea: `_convert` stays an ordinary top-to-bottom function, but it calls **three
stage functions whose interfaces are one call wide each**: `prepare` (everything before the
engine), `run_engine` (the three engines behind one result type) and `finish` (everything
that reads the tree, not the lines). Wave 2 lands inside `finish` and `open_witnesses`;
`convert.py` is edited by exactly two wave-2 units, one line each.

## Problem

Wave 1 built eleven modules that `_convert` never calls (`#65`). Wiring them one call per
unit would take `_convert` from ~120 lines to ~200 and leave it as the place every later
unit (U20 fuse, U21 sections, U22 notes, U33 widths) edits, so parallel worktrees collide on
it. The constraints that shape the answer: `convert(...)` kwargs are called from five test
files, `convert_many` and the page-check corpus and cannot change shape; `convert_many` runs
documents on threads with one shared process pool and `PDFIUM_LOCK` guards pdfium in the
parent (`convert.py:32-35`); `TagWitness.open` starts its own spawn pool for long documents
(`tags.py:287-299`); `render_html` writes `review.json` by calling `confidence.apply` itself
(`html.py:547-550, 613`); `review.items` requires `confidence.apply` to have run; `fuse`,
`nest_sections`, `attach_footnotes` and `Document.flow` are still `NotImplementedError`
scaffolds, so U18 must wire around them without leaving two ways in.

## Usage (caller's view)

### CLI

```
reflow convert in.pdf -o out/ [--ocr auto|none|ocrmypdf] [--allow-restricted]
                              [--engine heuristic|docling|hybrid] [--device auto|cuda|cpu|mps]
                              [--alt-text none|local] [-j N] [--no-page-images]
reflow convert-many a.pdf out/a b.pdf out/b [-j N] [--max-docs 2] [--ocr ...] [--device ...]
reflow audit in.pdf [--json] [--password ...]      # SRC-* table; exit 1 on any fail
reflow doctor                                      # tesseract, ocrmypdf, docling, cuda, qpdf, chromium
```

Exit codes: 0 ok · 1 unreadable PDF or a failed document in `convert-many` · 2 bad option,
provider unavailable, password needed · 3 restricted PDF without `--allow-restricted`.

`reflow convert samples/scan.pdf -o /tmp/scan` prints:

```
scan: 6 pages → /tmp/scan/index.html (engine: heuristic)
Title: scan (from filename)                                   ← red: title-suspect
6 image-only pages without text (no OCR engine; see reflow doctor)   ← red
2 chunks, 0 headings, 0 figures, 0 tables; index.html 12 KB, largest chunk 9 KB
7 errors, 0 warnings on 6 pages (review.json)
Time: ingest 0.3s, ocr 0.0s, extract 0.4s, layout 0.1s, figures 0.0s, html 0.2s
```

### Call site 1: `convert._convert` after U18 (the whole function, ~55 lines)

```python
def _convert(pdf, out_dir, opts: Options, *, jobs, chunk_pages, executor, on_progress) -> Summary:
    progress = on_progress or (lambda *_: None)
    clock = Stopwatch()                                  # clock.times -> {"ingest": 0.31, ...}
    with clock("ingest"):
        prep = prepare(pdf, out_dir, opts.password, ocr=opts.ocr,
                       allow_restricted=opts.allow_restricted, on_progress=progress)
    doc, working = prep.doc, prep.working                # original.pdf published, working.pdf OCR'd
    run = run_engine(opts.engine, working, doc, device=opts.device, jobs=jobs,
                     chunk_pages=chunk_pages, executor=executor, progress=progress, clock=clock)
    doc.root.children = run.nodes
    with clock("layout"):
        done = finish(doc, pages=run.pages, filename=pdf.stem)     # U20 adds witnesses=...
    with clock("figures"):
        figures = crop_figures(doc, working, out_dir)            # under PDFIUM_LOCK inside
    with clock("alt_text"):
        alt = enrich_figures(doc, figures.paths, opts.provider, cache_path=..., on_progress=...)
    with clock("images"):
        if opts.page_images:
            render_pages(working, out_dir / "pages", len(doc.pages), executor=executor,
                         workers=jobs if executor is None and jobs > 1 else None, on_done=...)
    with clock("html"):
        with PDFIUM_LOCK:
            labels = labels_for(working, run.pages)              # moved to analyze.page_numbers
        model = doc.to_json(indent=None)                         # serialized once
        html = render_html(doc, done.title.text, out_dir, figures=figures.by_node, labels=labels,
                           has_page_images=opts.page_images, review=done.review,
                           version=sha256(model.encode()).hexdigest()[:12])
        (out_dir / "document.json").write_text(model, encoding="utf-8")
        write_page_layouts(doc, out_dir)
        write_trace(run.trace, out_dir)
    return Summary.build(doc, done, prep, run, figures, alt, html, opts, clock.times)
```

### Call site 2: the CLI prints one `Summary`, for both commands

```python
summary = run_convert(pdf, output, **opts, jobs=jobs, on_progress=update)   # Summary
report(summary, output, console, err)            # the lines shown above; also used by convert-many
```

### Call site 3: U21 lands in `finish`, not in `convert`

```python
# analyze/finish.py, U21's whole change outside sections.py / html.py / model.py:
    row_headers.apply(doc.root)
    notes_made = attach_footnotes(doc.root.children, pages, body_size(pages)) if pages else 0   # U22
    doc.root.children = nest_sections(doc.root.children)                                        # U21
    confidence.apply(doc)
```

### Call site 4: `reflow audit` from the web build (U31) and a test

```python
report = audit(Path("samples/scan.pdf"))     # AuditReport; never raises on a bad PDF
assert report.failed and report.by_id["SRC-TXT-001"].pages == [1, 2, 3, 4, 5, 6]
```

## Shape

### Data structures

```python
# reflow/convert.py
@dataclass(frozen=True)
class Options:
    """Every per-document choice, validated once in `convert` (boundary), trusted after.
    `jobs`, `executor`, `on_progress` are *not* options: they are the run, not the document."""
    password: str = ""
    page_images: bool = True
    engine: str = "heuristic"          # ENGINES
    device: str = "auto"               # DEVICES; default flips from "cuda" (U14 ask)
    alt_text: str = "none"             # make_provider validates; "claude" only once U14 lands
    ocr: str = "auto"                  # ocr.make_runner validates: auto | none | ocrmypdf
    allow_restricted: bool = False
    chunk_pages: int | None = CHUNK_PAGES
    page_widths: tuple[int, ...] = (800,)   # U33 adds the CLI flag; the field exists from U18

    def check(self) -> Provider:
        """Raise ValueError / ProviderUnavailable before any work; return the provider."""
        raise NotImplementedError

@dataclass(frozen=True)
class Summary:
    """What one conversion produced. Replaces the loose dict; `convert_many` keeps DocResult."""
    title: str
    title_origin: str                  # meta | bookmark | heading | docling | filename
    title_suspect: bool
    pages: int
    figures: int
    tables: int
    headings: int
    chunks: int
    index_bytes: int
    largest_chunk_bytes: int
    engine: str
    docling_pages: dict[int, list[str]]
    ocr: OcrResult                     # runner, attempted, done, failed
    ocr_missing: int                   # pages left image-only (from the ledger, not re-derived)
    review: dict[str, int]             # review.summary: errors, warnings, pages
    alt_text: dict[str, int | str]     # provider + counts, errors stripped
    alt_text_errors: list[str]
    unicode: dict[str, int]
    structure: dict[str, int]
    evidence: FusionReport | None      # U20
    seconds: dict[str, float]

    @classmethod
    def build(cls, doc, done, prep, run, figures, alt, html, opts, seconds) -> Summary:
        raise NotImplementedError      # TODO(U18d): one place that knows every field's origin

# reflow/ingest/__init__.py  (new entry point next to `ingest`)
PDFIUM_LOCK = threading.RLock()        # moves here; convert re-exports it unchanged

class RestrictedPdf(PermissionError):
    """The owner forbids text extraction and --allow-restricted is off. CLI → exit 3."""

@dataclass(frozen=True)
class Prepared:
    doc: Document                      # pages classified, meta from the original
    working: Path                      # out_dir/working.pdf, decrypted, repaired, OCR'd
    original: Path                     # out_dir/original.pdf, byte-identical to the input
    ocr: OcrResult
    restricted: str                    # "proceed" | "flag"  (never "refuse": that raised)

def prepare(pdf: Path, out_dir: Path, password: str = "", *, ocr: str = "auto",
            allow_restricted: bool = False, langs: tuple[str, ...] = LANGS_DEFAULT,
            on_progress: Progress | None = None) -> Prepared:
    """Everything that must happen before any engine reads the working copy.

    Order (each step reads only the previous one's output; the file is replaced atomically
    by `ocr_pages`, so a crash leaves either the pre-OCR or the post-OCR copy, never a mix):
      1. publish_original(pdf, out_dir/original.pdf)            # byte for byte
      2. normalize(pdf, working, password)                      # qpdf repair, decrypt, linearize
      3. with PDFIUM_LOCK: doc = ingest(working, password, original=pdf)
      4. action = restricted_action(doc.meta["allows_extract"], allow_restricted)
         "refuse" → raise RestrictedPdf(...)  (nothing else written beyond the two copies;
         `staged()` discards the stage) ; "flag" → doc.root.fact("extract-forbidden", ...)
      5. runner = make_runner(ocr)            # ValueError on a bad name, OcrUnavailable on ocrmypdf
         with PDFIUM_LOCK: scanned = needs_ocr(doc, working)
         result = ocr_pages(working, scanned, runner, langs)     # no lock: subprocess + os.replace
         record(doc, result, scanned)                            # ocr-page / ocr-missing / ocr-doc
    Invariant: after `prepare` returns, nothing writes `working` again."""
    raise NotImplementedError

# reflow/analyze/engines.py  (new; owns "which engine, what it yields")
@dataclass
class EngineRun:
    nodes: list[Node]
    pages: list[PageContent] | None    # None for --engine docling (no pdfium lines)
    tables: dict[int, list[TableData]]
    routed: dict[int, list[str]]       # hybrid's hard pages → reasons; {} otherwise
    docling_nodes: list[Node]          # hybrid/docling: what Docling said (U20 witness); []
    trace: dict                        # heuristic's per-page trace; {}

def run_engine(engine: str, working: Path, doc: Document, *, device: str, jobs: int,
               chunk_pages: int | None, executor: Executor | None, progress: Progress,
               clock: Stopwatch) -> EngineRun:
    """The `if engine == ...` ladder from `_convert` (convert.py:172-197), lazy imports and
    the extract_document progress callback included. `clock` is passed so "extract" and
    "layout"/"docling" keep their separate timings. Pure dispatch + bookkeeping; the engines
    are unchanged."""
    raise NotImplementedError

# reflow/analyze/finish.py  (new; the tree post-passes, in dependency order)
@dataclass
class Finished:
    title: TitleChoice
    review: list[ReviewItem]
    unicode: dict[str, int]            # normalize_document
    structure: dict[str, int]          # flag_structure
    row_headers: dict[str, int]
    below_threshold: dict[str, int]    # confidence.apply
    evidence: FusionReport | None      # U20
    notes: int                         # U22

def finish(doc: Document, *, pages: list[PageContent] | None, filename: str,
           witnesses: Witnesses | None = None) -> Finished:
    """Every pass that reads the tree, not the lines, in the one order the data allows.
    Pure over the model (no files, no pdfium): safe to call from any thread.

      unicode   = normalize_document(doc); doc.ensure_unique_ids()
      structure = flag_structure(doc.root)
      title     = choose_title(doc.root.children, doc.meta.get("title"),
                               witnesses.bookmark_title if witnesses else None, filename)
      doc.root.facts += title.facts
      evidence  = fuse(doc, witnesses.active()) if witnesses else None    # U20: facts + fills
      rows      = row_headers.apply(doc.root)       # after fuse: /TH scope fills win, as U20 says
      notes     = attach_footnotes(doc.root.children, pages, body_size(pages)) if pages else 0  # U22
      doc.root.children = nest_sections(doc.root.children)                                    # U21
      below     = confidence.apply(doc)             # the one writer of node.confidence
      review    = review.items(doc)                 # the one reader
    Runs once per conversion; a second call would append the title facts again (asserted:
    raises if doc.root already carries a title-* fact)."""
    raise NotImplementedError

# reflow/analyze/evidence.py  (U20 adds the opener next to `fuse`)
@dataclass
class Witnesses:
    tags: TagWitness | None
    links: LinkWitness | None
    bookmarks: list[Bookmark]
    docling: DoclingWitness | None
    def active(self) -> list[Witness]: ...
    @property
    def bookmark_title(self) -> str | None:
        """The first bookmark's title when it points at page 1, else None (U18 brief)."""

def open_witnesses(working: Path, doc: Document, *, docling_nodes: Sequence[Node] = (),
                   jobs: int = 1, executor: Executor | None = None) -> Witnesses:
    """Open every witness the PDF offers. I/O only; no facts are written here.
    `read_tags(working, jobs=jobs, executor=executor)`: on the shared pool under convert_many,
    on its own pool when executor is None and jobs > 1, serial otherwise. `page_texts` for
    the BookmarkWitness: first 80 chars of each heading/paragraph node per page."""
    raise NotImplementedError

# reflow/extract/tags.py (U20 edit, 6 lines): read_tags(..., jobs=None, executor=None);
# _read_contents uses executor.map when given instead of making a pool.

# reflow/analyze/review.py
def queue(doc: Document) -> list[ReviewItem]:
    """confidence.apply(doc) then items(doc): the one way to get the review queue from a bare
    document (tests, the inspector). Replaces render.html.review_items. `finish` calls the
    two separately only because `apply`'s return value goes into Finished."""
    raise NotImplementedError

# reflow/render/html.py (two parameters; review_items deleted)
def render_html(doc, title, out_dir, *, figures=None, labels=None, has_page_images=True,
                original_pdf="original.pdf", review: list[ReviewItem], version: str = "") -> dict:
    """Writes review.json from `review` (required: the renderer no longer scores anything)
    and passes `version` to make_manifest. The returned dict loses errors/warnings."""

# reflow/analyze/page_numbers.py
def labels_for(pdf: Path, pages: list[PageContent] | None) -> dict[int, str]:
    """convert.page_labels_with_inference, moved to the module that owns page-number knowledge.
    Caller holds PDFIUM_LOCK."""

# reflow/checks/source.py — scaffold stands; add
class AuditReport:
    @property
    def by_id(self) -> dict[str, Finding]: ...
# reflow/checks/doctor.py — scaffold stands.
```

### Data flow

`pdf` → `prepare` → (`working`, `doc` with page facts) → `run_engine` → `EngineRun.nodes`
→ `finish` → (`Finished.title`, `Finished.review`, confidence set) → figures/alt/images
(unchanged calls) → `render_html(review=, version=)` + `document.json` + `layout/` → `Summary`.
A reader traces the whole conversion from `_convert` plus three signatures.

### Load-bearing decisions

- **Three stage boundaries, chosen by what they know, not when they run** (per
  temporal-decomposition screen). `prepare` owns "what file do the engines read and what do we
  already know about it" (original vs working, restriction, OCR facts). `run_engine` owns
  "what the engines yield" and is the only place that imports Docling. `finish` owns "what the
  tree implies" and is the only module that calls `confidence.apply`, so the invariant
  "confidence is written once" has one enforcement point. The figures/alt/images/html calls
  stay inline: each is already one deep call.
- **`finish` is pure over the model.** No file, no pdfium, no pool. That is what lets U21,
  U22 and U24 land without touching `convert.py` and makes `finish` trivially testable on a
  hand-built `Document` (per boundary-discipline: the shell handles files, the core is pure).
- **Witness opening is separate from fusion.** `open_witnesses` is I/O with pool semantics;
  `fuse` (inside `finish`) is pure. U18 ships `finish(..., witnesses=None)` and U20 adds the
  opener call: one new line in `convert.py`, and the `NotImplementedError` scaffolds are never
  reachable in between (no half-wired path, no `if fuse_available` switch).
- **`Options` is validated at the boundary, then trusted.** `convert(**kwargs)` keeps its
  public shape (tests, `convert_many`, page-check corpus unchanged); it builds `Options` and calls
  `opts.check()` before `staged()`, so a bad `--ocr` name still leaves the previous output
  untouched (`test_bad_options_leave_the_previous_output_alone`). `jobs`/`executor`/
  `on_progress` stay separate arguments because they describe the run, not the document, and
  `convert_many` overrides them per call.
- **`Summary` is a dataclass, built in one classmethod.** Today the dict is assembled in
  `_convert` from six partial dicts and `render_html`'s return; the CLI then re-derives
  "ocr-missing" by scanning items. `Summary.build` is the single place that knows each
  field's origin; `ocr_missing` is counted from the ledger facts, not from printed strings.
- **One serialization of the model.** `convert` calls `doc.to_json(indent=None)` once, hashes
  it for the manifest `v` and writes it as `document.json`. `render_html` never serializes
  (budget-appendix's model is 109 MB; the U17 ask would have serialized it twice).
- **`PDFIUM_LOCK` moves down to `reflow.ingest`**, the lowest module that needs it; `convert`
  re-exports the same object so `convert.PDFIUM_LOCK` still works. Lock discipline is unchanged:
  every pdfium use in the parent (ingest, `needs_ocr`, figure crops, labels) is under it;
  tags and links (pikepdf + pdfplumber) need no lock; OCR runs a subprocess and `os.replace`s
  a file only this thread reads.
- **Shared-pool rule, stated once:** every stage that can fan out takes `(jobs, executor)`
  with `extract_document`'s semantics — use `executor` when given, else make a pool when
  `jobs > 1`, else run serially. `read_tags` gains that pair (U20). Under `convert_many`,
  `executor` is the one `_PoolHolder` pool for every document, so the process count stays
  ≈ `jobs` and `TagWitness` never spawns its own. `BrokenProcessPool` from a tag worker
  propagates like one from extraction and `holder.replace` handles it.
- **CLI options declared once.** `convert` and `convert-many` currently repeat five typer
  option declarations (hand-synced list). The CLI defines each as one `Annotated` alias
  (`EngineOpt = Annotated[str, typer.Option(...)]`) and both commands use the aliases; adding
  `--ocr` is one alias plus one parameter per command. Printing is one `report(summary, ...)`
  used by both.
- **Deliberately not done:** no plugin registry of "stages", no `Pipeline` object, no
  per-stage enable flags. The three stage functions are called by name in a function a reader
  can see whole.

### Interface depth

`prepare`: one call hides seven operations, two locks, one atomic file replacement and the
exit-3 policy; its result has four fields. `finish`: one call hides nine passes (eleven after
wave 2) whose order is a data dependency only this module needs to know; the caller sees a
title, a queue and counters. `run_engine`: hides three engines, their lazy imports, and the
progress/timing bookkeeping behind one result. `open_witnesses`: hides three readers, their
pool policy and the bookmark-title rule. What remains exposed to `_convert` is exactly the
set of things it must sequence or hand to another stage.

## Red-flag screen

- Shallow module: `Prepared`, `EngineRun`, `Finished` carry only what a later stage reads;
  no stage exposes an "enable X" option. Pass.
- Information leakage: the review item shape stays inside `review.py`; `Summary.ocr_missing`
  reads facts, not strings; `Options.check()` delegates to `make_provider`/`make_runner`
  rather than copying their name lists. Pass.
- Temporal decomposition: the risk in this shape. Defended above: each stage owns a question,
  and the inline tail (figures, alt, images, html) is not wrapped into a fourth stage just for
  symmetry. Watch item for the arena.
- Pass-through: `review.queue` is two calls, not one, and is the primitive `finish` composes;
  `labels_for` is a move, not a wrapper. `crop_figures` (new, 8 lines) takes the lock and
  the naming scheme out of `_convert`: it hides policy. Pass.
- Split ownership: `node.confidence` written only in `confidence.apply`, called only from
  `finish` and `review.queue`; `working.pdf` written only inside `prepare`; `review.json`
  written only by `render_html` from a list it did not compute. Pass.
- Two ways: `html.review_items` is deleted (five test files switch to `review.queue`);
  `layout.choose_title` keeps its two `test_layout.py` callers until U40 (the plan's call);
  `page_labels_with_inference` is moved, not copied. Pass.
- Importable internals: `_convert` stays private; `Stopwatch` is private to `convert`.
  `hybrid`'s imports of `layout._caption_for` remain until U40 (known). Pass with the known
  carry-over.
- Hand-synced list: the typer aliases fix the only one in scope. `Summary.build` is the one
  place listing summary fields; `report()` reads the dataclass, so a missing field is an
  AttributeError, not a silent blank. Pass.

## Rationale

### Tradeoffs accepted

- We accept a `convert.py` that still imports eleven modules in exchange for a `_convert`
  that reads top to bottom with no indirection; a `Pipeline` abstraction would hide the order
  that is the whole point of reading it.
- We accept `render_html(review=...)` as a required parameter breaking nine call sites (eight
  tests, one in `convert`) in exchange for deleting the only path that scored confidence
  outside `finish`.
- We accept that `PageInfo.kind` stays `SCANNED` after OCR succeeds (the facts say
  `ocr-page`), so `inspect` and the sidecars show the pre-OCR classification. Re-ingesting
  after OCR would double the pdfium pass for a label nobody reads.
- We accept a `Summary` dataclass instead of the dict in exchange for one typed origin per
  field; `DocResult.summary` changes type, and `convert_many`'s TSV output is unchanged.
- We accept that `finish` runs sequentially on the document thread (no pool) in exchange for
  purity; U41's per-page parallelism is about the engine, not the post-passes.
- We accept `Options.page_widths` existing from U18 with no CLI flag until U33, so U33 adds a
  flag and a `render_pages` argument without re-threading a parameter through `_convert`.

### Alternatives considered

- **One call per wave-1 unit inline in `_convert`** (the brief's literal reading). Shallowest:
  every unit edits the same 40 lines, `convert.py` becomes the merge hot spot for U20, U21,
  U22, U33, and the "confidence written once" rule is enforced by code review, not structure.
  Hides nothing from the caller. Lost on interface depth and on merge geometry.
- **`finish` opens its own witnesses** (`finish(doc, working, ...)`) so U20 touches
  `convert.py` zero times. Deeper by one line, but it puts pdfplumber I/O and pool policy in
  the one stage that is otherwise pure, and makes `finish` untestable without a PDF. One line
  in `convert.py` is the cheaper price. Lost on purity.
- **A `Stage` protocol with a list of stages run in a loop.** Symmetric and pluggable; also a
  registry nobody asked for, a second place where order lives (the list), and progress/timing
  plumbing per stage. Exposes more than it hides. Lost on shallow-module grounds.

### Open questions and risks

Dependence on the seven questions in #72:
1. Restricted PDFs: `prepare` reads `restricted_action`, so flipping `REFUSE_RESTRICTED` is one
   constant; the exit-3 path and `RestrictedPdf` stay either way.
2. OCR tools: with `--ocr auto` and no engine, `prepare` returns `runner="none"`, the CLI prints
   the red line with "no OCR engine; see reflow doctor". If the answer is "install", nothing
   in this shape changes; the page checks `scan-1` xfail is removed then.
3. Docling OCR: would be another `Runner` behind `make_runner("docling")`; `prepare` is
   unchanged.
4. Remote alt text: `Options.alt_text` is validated by `make_provider`, so `claude` becomes
   legal the day U14 merges; `--alt-text` help lists it in that unit, not U18.
5. srcset storage: `Options.page_widths` is the hook; the policy ("limit by page count") would
   live in U33's `render_pages`, not in `convert`.
6. One corpus list: not touched by this design.
7. OCR ground truth: U18's acceptance uses `samples/scan.pdf` as the plan states.

Questions for the human:
- Should `convert()` return `Summary` (this design) or keep returning a dict with
  `Summary.as_dict()` for one phase? Only `cli.py` reads it today.
- Should OCR under `convert_many` be throttled? `ocrmypdf` starts its own worker processes;
  two documents at once means two of those. Add `jobs=max(1, jobs // max_docs)` to the runner
  in U18, or leave it until it hurts?
- Is a required `review=` on `render_html` acceptable, or would you rather the eight tests be
  left alone and `render_html` call `review.queue` when `review is None`? (That is the
  two-ways red flag; I recommend required.)

Risks: `finish` asserts it runs once; a future caller that wants to re-score must call
`confidence.apply` directly, which is fine (idempotent). Moving `PDFIUM_LOCK` must keep one
object: `convert` re-exports, it does not create a second lock (a test asserts identity).

### Next implementation step

Write `reflow/ingest/__init__.py:prepare` with its test on `make_pdf(["text", "scan"])` and
an owner-locked PDF, since every other unit of U18 can be built against a `Prepared`.

## Module map

| Module | Status | Public surface after this phase |
|---|---|---|
| `convert.py` | shrinks to ~220 lines | `convert`, `convert_many`, `Options`, `Summary`, `DocResult`, `default_jobs`, `PDFIUM_LOCK` (re-export), `ENGINES`, `DEVICES` |
| `cli.py` | +2 commands, option aliases, `report` | `app` |
| `ingest/__init__.py` | +`prepare`, +`PDFIUM_LOCK`, +`RestrictedPdf`, +`Prepared` | `ingest`, `prepare` |
| `analyze/engines.py` | new | `run_engine`, `EngineRun` |
| `analyze/finish.py` | new | `finish`, `Finished` |
| `analyze/evidence.py` | U20 | `fuse`, `open_witnesses`, `Witnesses`, witnesses as today |
| `analyze/review.py` | +`queue` | `items`, `queue`, `summary` |
| `analyze/page_numbers.py` | +`labels_for` (moved) | `infer_printed_labels`, `labels_for` |
| `render/html.py` | `render_html(review=, version=)`; `review_items` deleted | as today minus one |
| `render/pages.py` | +`crop_figures(doc, pdf, out_dir) -> Figures` (names + lock + sizes) | `render_pages`, `render_figures`, `crop_figures` |
| `extract/tags.py` | U20: `read_tags(..., executor=)` | as today |
| `checks/source.py`, `checks/doctor.py` | U13 implements the scaffolds | `audit`, `AuditReport`, `probes` |

## Ordered unit list

Each unit works in its own worktree off the integration branch. Only U18d and U13 edit
`cli.py`; only U18d and (later) U20 and U33 edit `convert.py`. U18a–c and U13 run in parallel
and do not touch `convert.py`.

### U18a — `prepare` and the lock move
- **Files:** `src/reflow/ingest/__init__.py`, `src/reflow/convert.py` (one line:
  `from reflow.ingest import PDFIUM_LOCK` replacing the definition; nothing else),
  `tests/test_prepare.py` (new), `tests/conftest.py` (`owner_only=True` option on `make_pdf`
  if U9 did not add it).
- **Done when:** `prepare(make_pdf(["text","scan"]), stage, ocr="none")` yields
  `original.pdf` byte-identical to the input, a decrypted `working.pdf`, `ocr.runner == "none"`,
  one `ocr-missing` page fact and one `ocr-doc` root fact; an owner-locked PDF raises
  `RestrictedPdf` with nothing but the two copies in `stage`; with `allow_restricted=True` it
  returns `restricted == "flag"` and the `extract-forbidden` root fact; a `FakeRunner` (from
  `test_ocr.py`) produces `ocr-page` facts; `convert.PDFIUM_LOCK is ingest.PDFIUM_LOCK`.
  Fast suite passes.
- **Model:** sonnet (lock order and the atomic-replace reasoning). **Depends on:** nothing.

### U18b — `finish`, `review.queue`, `render_html(review=, version=)`
- **Files:** `src/reflow/analyze/finish.py` (new), `src/reflow/analyze/review.py` (`queue`),
  `src/reflow/render/html.py` (`render_html` signature; delete `review_items`; drop
  `errors`/`warnings` from its return), `tests/test_finish.py` (new), `tests/test_render_html.py`,
  `tests/test_review.py`, `tests/test_trace.py`, `tests/test_enrich.py`, `tests/test_language.py`
  (switch `review_items` → `review.queue`; pass `review=` to `render_html`).
- **Done when:** `finish` on a hand-built document returns a `TitleChoice`, a queue identical
  to `review.queue(doc)`, and every node has one `prior` fact; the title facts are on the root;
  calling `finish` twice raises; `grep -rn review_items src tests` is empty; `manifest.json`
  carries `v` when `version` is passed; fast suite passes.
- **Model:** sonnet. **Depends on:** nothing (U3, U7, U8 are merged).

### U18c — `run_engine`, `labels_for`, `crop_figures`
- **Files:** `src/reflow/analyze/engines.py` (new), `src/reflow/analyze/page_numbers.py`
  (`labels_for`, copied from `convert.page_labels_with_inference` + `page_labels` +
  `_has_real_labels`), `src/reflow/render/pages.py` (`crop_figures`, `Figures`),
  `tests/test_engines.py` (new), `tests/test_page_numbers.py`, `tests/test_render_pages.py`.
  Does **not** delete from `convert.py` (U18d does, so the two never conflict).
- **Done when:** `run_engine("heuristic", ...)` on `make_pdf(["text"])` returns nodes, pages,
  tables and a trace equal to what `analyze` gives directly; `run_engine("docling", ...)` is
  tested only for the lazy import (monkeypatch `analyze_docling`); `labels_for` equals the old
  function on a PDF with real labels and on one without; `crop_figures` returns the same
  `{node_id: (name, w, h)}` as the inline code; fast suite passes.
- **Model:** haiku. **Depends on:** nothing.

### U13 — `reflow audit`, `reflow doctor`
- **Files:** `src/reflow/checks/source.py`, `src/reflow/checks/doctor.py`, `src/reflow/cli.py`
  (two new commands **appended at the end of the file**, plus their imports), `tests/test_checks.py`
  (new), `tests/test_cli.py` (additions at the end).
- **Done when:** per the plan's U13 brief: `reflow audit samples/scan.pdf` exits 1 naming six
  pages; `--json` round-trips `to_dict()`; `audit` on an unreadable file returns a report, not
  an exception; `doctor` lists every probe and survives a raising `importlib.import_module`;
  `read_tags(..., jobs=1)` is used (no pool from a CLI check).
- **Model:** haiku. **Depends on:** nothing. Merge before U18d (append-only, no overlap).

### U18d — rewrite `_convert`, `Options`, `Summary`, the CLI
- **Files:** `src/reflow/convert.py` (`convert`, `_convert`, `Options`, `Summary`, `Stopwatch`;
  delete `page_labels*`, `_has_real_labels`), `src/reflow/cli.py` (`convert`,
  `convert_many_cmd`, option aliases, `report`), `tests/test_convert.py`, `tests/test_cli.py`,
  `tests/test_parallel.py` (if it reads the summary).
- **Done when:** the plan's U18 acceptance: a conversion of `make_pdf(["text","scan"])` writes
  `working.pdf`, `original.pdf`, `layout/0001.json`, a `review.json` with one `ocr-missing`
  page item and one `ocr-doc` item; the owner-locked input exits 3 and leaves no output;
  `--allow-restricted` converts and flags; `reflow convert samples/scan.pdf` prints the red
  `6 image-only pages without text` and `review.json` holds 7 errors; `convert_many` of two
  PDFs on one pool gives output byte-identical to `convert(jobs=1)` (except `original.pdf`,
  now byte-identical to the input, and `working.pdf`'s /ID); page checks `-k "fw9 or resnet or scan"`
  has no new failures and the `scan-1` xfails that now pass are removed (or kept if OCR tools
  are absent, open question 2); `wc -l src/reflow/convert.py` under 240.
- **Model:** sonnet. **Depends on:** U18a, U18b, U18c, U13 merged. Runs alone.

### Wave 2, in this shape

| Unit | Model | Files beyond the plan's list | Touches `convert.py`? | Depends on |
|---|---|---|---|---|
| U20 fuse | sonnet | `evidence.py` (`fuse`, `open_witnesses`, `Witnesses`), `tags.py` (`executor=`), `finish.py` (2 lines: pass witnesses, store report), `hybrid.py` (`Routing.docling_nodes`), `engines.py` (expose it) | **one line** (`witnesses = open_witnesses(...)`) | U18d |
| U21 sections | sonnet | `finish.py` (one line), `model.flow`, `html.py`, `sidecars.py`, web source-region | no | U18d |
| U22 notes | sonnet | `finish.py` (one line), `html.py` NOTE branch, page check | no | U21, U23 |
| U23 spans | haiku | `html.py` `inline()`, page checks `links` check | no | U18d |
| U24 calibration | sonnet | weights only + `tests/pages/test_calibration.py` | no | U20, U22 |
| U25 lang/CSS/title | haiku | `language.py`, `html.py`, `viewer.css` | no | U23 |
| U27 forms | sonnet | `forms.py` | no | U18d |
| U28–U30 | sonnet | `tables.py`, `layout.py` | no | — (serial merges) |
| U31 web data | sonnet | web + `sidecars.py` (`labels` line) + `build-docs.ts` runs `reflow audit --json` | no | U13, U18d |
| U32 viewer diet | sonnet | web | no | U17 |
| U33 srcset | haiku | `pages.py`, `html.py` manifest, `Options.page_widths` → CLI alias `PageWidthsOpt`, `build-docs.ts` | **one argument** (`widths=opts.page_widths` to `render_pages`) | U32 |
| U34 home | haiku | web | no | — |
| U35 scorecard/perf | sonnet | `tests/pages/score.py`, `perf-check.ts` | no | U15, U16 |
| U36 table headers | haiku | `html.py` `_table`, `viewer.js` | no | U8 |

Wave 3 (U40 split, U41 parallel analysis, U42 docs) is unchanged by this design; `finish`
and `run_engine` give U40 two fewer things to move out of `convert.py`, and U41's per-page
pool stage slots into `run_engine` without a `convert.py` edit.
