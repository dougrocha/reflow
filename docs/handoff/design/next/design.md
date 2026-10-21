# Phase next, synthesized: a frozen `Run`, six knowledge-owning passes, one publisher

Date: 2026-10-15. Base: `feat/table-evidence` at `5c8826d`. Scope: U18 (#65), U13 (#64), then
wave 2 (U20–U36, #72). Synthesis of `candidate-a.md` and `candidate-b.md`; every claim about
today's code was checked against `src/` at this commit. Units are in `units.md`.

Shape in one sentence: `convert()` builds a frozen `Run` (options, workers, pdfium lock, stage,
progress, clock) and hands it to six passes named for what they own (source, engine, evidence,
structure, figures, output); the `Document` and its fact ledger are the only thing the passes
change; `output.publish` is the one function that writes a document-derived file; the CLI prints
a `Summary` that is derived from the ledger, so a wave-2 unit adds a fact and the CLI needs no edit.

## Problem

`_convert` (`convert.py:142-258`) is 115 straight lines that own eight unrelated decisions:
which file is the working copy, when pdfium is locked, which engine, where the title comes from,
how figures are named, which files are written, and the summary dict's shape. Nine wave-1 modules
(`ocr`, `confidence`/`review`, `load.restricted_action`/`publish_original`, `sidecars`, `title`,
`row_headers`, `make_manifest(version=)`, `TagWitness` pool) must be threaded into it, and six
wave-2 units (U20, U21, U22, U33 and two web asks) each want one more line in it. Constraints
that shape the answer: `convert(pdf, out, **kw)` is called with keyword options from `cli.py`,
`tests/pages/corpus.py`, `test_convert.py`, `test_forms_layout.py` and `test_parallel.py`;
`convert_many` runs documents on threads of one process over one shared process pool, with
`PDFIUM_LOCK` around every pdfium use in the parent; `render_html` writes `review.json` by calling
`confidence.apply` itself (`html.py:547-550, 613`); `review.items` requires `apply` to have run;
`TagWitness.open` makes its own spawn pool for long documents (`tags.py:287-299`); the output
names are literal strings in `convert.py` (`"figures"`, `"pages"`, `"trace"`, `"document.json"`,
`"alt-text-cache.json"`) and again in `output.OUTPUT_NAMES` (a hand-synced list today);
`fuse`, `nest_sections`, `attach_footnotes` and `Document.flow` are still `NotImplementedError`
scaffolds, so U18 must wire around them without leaving a half-wired path.

## Usage (caller's view)

### CLI

```
reflow convert in.pdf -o out/ [--ocr auto|none|ocrmypdf] [--allow-restricted]
                              [--engine heuristic|docling|hybrid] [--device cuda|cpu|auto|mps]
                              [--alt-text none|local] [-j N] [--no-page-images]
reflow convert-many a.pdf out/a b.pdf out/b [-j N] [--max-docs 2] [--ocr …] [--engine …] [--device …]
reflow audit in.pdf [--json] [--password …]      # SRC-* table; exit 1 on a failing check
reflow doctor                                     # qpdf, tesseract, ocrmypdf, docling, cuda, chromium
```

Exit codes of `convert`: 0 ok · 1 unreadable PDF (or a failed document in `convert-many`) ·
2 bad option, provider unavailable, password needed · 3 restricted PDF without `--allow-restricted`.

```
scan: 6 pages → /tmp/scan/index.html (engine: heuristic)
Title: scan (from filename, suspect)                              ← red
6 image-only pages without text (no OCR engine; see reflow doctor) ← red
2 chunks, 0 headings, 0 figures, 0 tables; index.html 12 KB, largest chunk 9 KB
7 errors, 0 warnings on 6 pages (see /tmp/scan/review.json)
Time: ingest 0.3s, ocr 0.0s, extract 0.4s, layout 0.1s, figures 0.0s, alt_text 0.0s, publish 0.2s
```

### Call site 1: `convert.py` after U18 (the whole pipeline, visible in one screen)

```python
def convert(pdf, out_dir, *, jobs=1, executor=None, on_progress=None, **options) -> Summary:
    opts = Options(**options)                       # ValueError before any work
    provider = make_provider(opts.alt_text)         # ProviderUnavailable before any work
    check_replaceable(out_dir)
    with staged(out_dir) as stage, workers_for(executor, jobs) as workers:
        run = ingest.prepare(pdf, stage, opts, workers, progress=on_progress)  # Run: working.pdf, original.pdf, Document, OCR
        backbone = engine.build(run)                # root.children; lines, tables, trace, routing
        evidence.witness(run, backbone)             # title; U20: tags, links, bookmarks, Docling → facts and fills
        structure.finish(run, backbone)             # structure facts, row headers, page labels, (U22 notes, U21 sections), ids
        figures = enrich.describe(run, provider)    # figure crops + alt text
        items = review.queue(run.doc)               # confidence.apply, then the review items (the one scorer call)
        site = output.publish(run, backbone, figures, items)   # every document-derived file
    return Summary.of(run, backbone, figures, items, site)
```

### Call site 2: the CLI prints one `Summary`, for both commands

```python
summary = convert(pdf, output, jobs=jobs, on_progress=update, **options)
report(summary, output, console, err)      # the lines above; convert-many prints one line from the same Summary
```

### Call site 3: a wave-2 unit adds behaviour without opening `convert.py`

```python
# src/reflow/analyze/structure.py  (U22 adds the notes line; U21 the sections line)
def finish(run: Run, backbone: Backbone) -> None:
    flag_structure(run.doc.root)
    row_headers.apply(run.doc.root)
    if backbone.pages is not None:
        attach_footnotes(run.doc.root.children, backbone.pages, body_size(backbone.pages))   # U22
    run.doc.root.children = nest_sections(run.doc.root.children)                            # U21
    fill_labels(run.doc, backbone.pages)
    run.doc.ensure_unique_ids()
```

U20 edits `evidence.py` only (`witness` already opens bookmarks and has the pool). U24 edits
`confidence.py` weights. U23 and U25 edit the renderer. None of them touch `Summary` or the CLI,
because what they add are facts and `Summary.facts` counts facts.

Call site 4, `reflow audit` from a test or the web build (U31): `report = audit(path)` never
raises on a bad PDF; `report.failed` sets the exit code; `report.by_id["SRC-TXT-001"].pages`.

## Shape

### Data first

```
Options   frozen   what the caller asked for about the document; validated once in __post_init__
Workers   frozen   the process pool (or None), its size, the process-wide pdfium lock
Run       frozen   one conversion: pdf, stage, Options, Workers, progress, clock, and what the
                   source pass established: working.pdf, the Document, the OcrResult
Backbone  frozen   what the engine produced besides the tree: lines, tables, trace, routing
Document  mutable  the tree, page info and facts: the one thing passes change (writer per field below)
Summary   frozen   derived from (Run, Backbone, Figures, items, SiteStats) at the end
```

`Run` is frozen: a pass cannot rebind `run.working`, `run.doc` or `run.workers`. The only mutable
object it reaches is `run.doc` (and `run.seconds`, append-only through `run.step`). That is what
keeps the context object from becoming a god object: the module map's "writes" column lists
every field of the `Document` a pass may change, and nothing else is writable.

The model grows one field, `PageInfo.label`. Today labels need a second pdfium open under the
lock at render time (`convert.py:49-55, 251-252`) and are threaded as a dict into `render_html`;
the sidecar and the manifest both want them. Ingest records what the file says while it already
has the page open; `structure.finish` is the only pass that changes it (fills blanks from printed
numbers); `publish` reads it off the pages.

The published title moves onto the tree: `doc.root.attrs["title"]` is set by `evidence.witness`
from `TitleChoice` (ingest already seeds that attr from the metadata, `ingest/__init__.py:51`).

### Type sketch

```python
# src/reflow/run.py  (new; imports only the model and reflow.ingest.ocr for OCR_MODES)
from __future__ import annotations
import threading
from concurrent.futures import Executor
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterator

type Progress = Callable[[str, int, int | None], None]   # on_progress(stage, done, total)
type Tick = Callable[[int, int | None], None]            # tick(done, total) inside a step

# pdfium keeps process-wide state. convert_many runs documents on threads, so every pdfium call
# in this process (ingest, needs_ocr, figure crops) holds this lock. Pool workers are other
# processes and need no lock. One lock per process; Workers carries a reference, never a copy.
PDFIUM_LOCK = threading.RLock()

ENGINES = ("heuristic", "docling", "hybrid")   # analyze.engine asserts its dispatch table matches
DEVICES = ("cuda", "cpu", "auto", "mps")       # docling_layout.make_converter accepts all four


@dataclass(frozen=True)
class Options:
    """Every keyword `convert` accepts about the document. Validated here, once; nowhere else.
    `jobs`, `executor` and `on_progress` are not options: they describe the run (Workers)."""
    password: str = ""
    page_images: bool = True
    engine: str = "heuristic"
    device: str = "cuda"               # flips to "auto" in U14 (open question 4)
    alt_text: str = "none"             # validated by enrich.make_provider in convert() (it probes the model)
    ocr: str = "auto"                  # ingest.ocr.OCR_MODES
    allow_restricted: bool = False
    chunk_pages: int | None = CHUNK_PAGES
    page_widths: tuple[int, ...] = (800,)   # U33 adds the flag; the field has one home from U18

    def __post_init__(self) -> None:
        # TODO(U18a): engine in ENGINES, device in DEVICES, ocr in OCR_MODES, page_widths
        # non-empty ascending; messages as today: f"unknown engine: {x!r} (use {', '.join(ENGINES)})".
        raise NotImplementedError


@dataclass(frozen=True)
class Workers:
    """The process pool a conversion submits page work to, and the pdfium lock.
    `pool` None: every stage runs in this process. `jobs` sizes chunks; 1 when there is no pool.
    Every stage that fans out (extract_document, render_pages, read_tags) takes
    `executor=workers.pool, jobs=workers.jobs`, so a Run never adds processes beyond its pool."""
    pool: Executor | None
    jobs: int
    pdfium: threading.RLock = PDFIUM_LOCK

    @classmethod
    def serial(cls) -> Workers: ...


@contextmanager
def workers_for(executor: Executor | None, jobs: int) -> Iterator[Workers]:
    """The shared pool as Workers when given (convert_many); else one private spawn pool of
    `jobs` workers for the whole run when jobs > 1 (one pool, not one per stage as today);
    else serial. A private pool is shut down on exit."""
    raise NotImplementedError   # TODO(U18a): make_pool(jobs); shutdown(wait=True) in finally


@dataclass(frozen=True)
class Run:
    """One conversion in flight. Built by ingest.prepare; read by every pass; never shared.
    Invariants: `working` is written only inside prepare and is immutable after it returns;
    every file a pass writes goes under `stage` with a name from reflow.output;
    `seconds` is append-only through `step`."""
    pdf: Path                  # the file the user gave: copied byte for byte, read for meta
    stage: Path                # the staging folder from output.staged
    options: Options
    workers: Workers
    progress: Progress
    doc: Document
    working: Path              # stage / output.WORKING_PDF
    ocr: OcrResult
    seconds: dict[str, float] = field(default_factory=dict)

    @contextmanager
    def step(self, name: str, label: str | None = None, total: int | None = None) -> Iterator[Tick]:
        """Time a stage into seconds[name]; the body gets tick(done, total) → progress(label, …).
        Replaces the eight perf_counter pairs and the `nonlocal done` closures in today's _convert."""
        raise NotImplementedError   # TODO(U18a): tick accumulates `done` for per-chunk callers
```

```python
# src/reflow/convert.py  (after U18a: ~150 lines; the pipeline is the nine lines in Usage)
def default_jobs() -> int: ...

def convert(pdf: Path, out_dir: Path, *, jobs: int = 1, executor: Executor | None = None,
            on_progress: Progress | None = None, **options) -> Summary:
    """See Usage. Raises ValueError (bad option, foreign files in out_dir), ProviderUnavailable,
    RestrictedPdf, pikepdf.PasswordError / PdfError. Nothing is written before the checks."""
    raise NotImplementedError


@dataclass(frozen=True)
class Summary:
    """What a conversion produced, for the CLI and DocResult. Every field is computed from the
    Document, its ledger or the publisher's measurements; nothing is carried by hand."""
    title: str; title_origin: str; title_suspect: bool     # root attr, the "title" fact, a title-suspect fact
    engine: str; pages: int; figures: int; tables: int    # FIGURE nodes with a bbox; TABLE nodes
    chunks: int; headings: int; index_bytes: int; largest_chunk_bytes: int   # SiteStats
    review: dict[str, int]         # review.summary(items): errors, warnings, pages
    facts: dict[str, int]          # Counter of fact codes over root, pages and nodes
    ocr: OcrResult                 # runner, attempted, done, failed
    ocr_missing: int               # facts.get("ocr-missing", 0)
    docling_pages: dict[int, list[str]]
    alt_text: dict[str, int | str]; alt_text_errors: list[str]
    seconds: dict[str, float]

    @classmethod
    def of(cls, run: Run, backbone: Backbone, figures: Figures, items: list[ReviewItem],
           site: SiteStats) -> Summary:
        raise NotImplementedError   # TODO(U18a): the one place that knows each field's origin


# DocResult (summary: Summary | None) and convert_many are as today; convert_many passes
# holder.get() as `executor` and `jobs=jobs`.
```

```python
# src/reflow/ingest/__init__.py  (+ prepare, RestrictedPdf; the package owns load, classify, ocr)
class RestrictedPdf(PermissionError):
    """The owner forbids text extraction and allow_restricted is off. CLI → exit 3."""

def prepare(pdf: Path, stage: Path, options: Options, workers: Workers, *,
            progress: Progress | None = None) -> Run:
    """Open the source and return the Run: original published, working copy written and OCR'd,
    the Document with page info, raw labels and the source facts.
    Order, each step reading only the previous one's output:
      1. publish_original(pdf, stage/ORIGINAL_PDF)                 byte for byte (#44)
      2. normalize(pdf, working, options.password)                 qpdf repair, decrypt, linearize
      3. with workers.pdfium: doc = ingest(working, options.password, original=pdf)
         ingest records PageInfo.label = pdfium get_page_label(i) or ""        (U18b)
      4. restricted_action(doc.meta["allows_extract"], options.allow_restricted):
         "refuse" → raise RestrictedPdf (staged() discards the stage); "flag" → root fact
         extract-forbidden; "proceed" → nothing
      5. runner = make_runner(options.ocr)      (OcrUnavailable → ValueError-class exit 2)
         with workers.pdfium: scanned = needs_ocr(doc, working)
         result = ocr_pages(working, scanned, runner, langs)   no lock: subprocess + os.replace,
                 and no pool task has been submitted for this Run yet
         record(doc, result, scanned)
         with workers.pdfium: re-read page_info for result.done, so kind/char_count describe
                 the copy the engine reads (the ocr-page fact keeps the history)
    Invariant: after prepare returns, nothing writes `working` again."""
    raise NotImplementedError

# src/reflow/ingest/ocr.py: OCR_MODES = ("auto", "none", "ocrmypdf") next to make_runner, which
# raises ValueError for a name outside it. Options imports the tuple: one list.
```

```python
# src/reflow/analyze/engine.py  (new; the if/elif on `engine` leaves convert.py)
@dataclass(frozen=True)
class Backbone:
    """What the engine knows besides the tree it put under root.children. `pages` is None for
    --engine docling: no pdfium lines, so passes that read lines (notes, label inference) skip."""
    pages: list[PageContent] | None
    tables: dict[int, list[TableData]]
    trace: dict                         # heuristic per-page record; {} otherwise
    routing: Routing | None             # hybrid only: hard pages, decisions, (U20) docling_nodes

def build(run: Run) -> Backbone:
    """Run the engine named in run.options, set run.doc.root.children, and apply the one
    text invariant every engine must meet: no U+FFFD in the tree (leaders.normalize_document;
    its counts become unicode-errors facts, already in CODES)."""
    raise NotImplementedError
    # TODO(U18a): _BUILDERS = {"heuristic": _heuristic, "docling": _docling, "hybrid": _hybrid}
    # assert set(_BUILDERS) == set(ENGINES) at import (a disagreeing list fails the build).
    # heuristic: extract_document(run.working, n, jobs=run.workers.jobs, chunk_pages=…,
    #   executor=run.workers.pool, on_pages=tick) under run.step("extract"), analyze(pages,
    #   tables, trace=trace) under run.step("layout"). docling: lazy import, run.step("docling").
    #   hybrid: analyze_hybrid(...) → nodes, routing. Progress labels as today.
```

```python
# src/reflow/analyze/evidence.py  (+ witness; U20 fills fuse and the witness list)
def witness(run: Run, backbone: Backbone) -> FusionReport | None:
    """What the PDF's own structure and the other engines say about the tree, as facts; and
    the title, chosen from the same evidence.
    bookmarks = read_bookmarks(run.working)  (pikepdf: no pdfium lock)
    first = bookmarks[0].title if bookmarks and bookmarks[0].page == 1 else None
    choice = title.choose_title(run.doc.root.children, run.doc.meta.get("title"), first, run.pdf.stem)
    run.doc.root.attrs["title"] = choice.text
    run.doc.root.facts += choice.facts + [Fact("title", Source.HEURISTIC, choice.origin,
                                                {"origin": choice.origin})]   # weight 0, no severity
    U20: witnesses = [TagWitness.open(run.working, executor=run.workers.pool, jobs=run.workers.jobs),
         LinkWitness.open(run.working), BookmarkWitness(bookmarks, page_texts(run.doc)),
         DoclingWitness(backbone.routing.docling_nodes) if backbone.routing else None]
         return fuse(run.doc, [w for w in witnesses if w])"""
    raise NotImplementedError

# src/reflow/extract/tags.py  (the only edit to a wave-1 module, U18c)
def read_tags(pdf: Path, pages: list[int] | None = None, *, jobs: int | None = None,
              executor: Executor | None = None) -> dict[int, TagPage]:
    """`executor` given: _read_contents maps on it and makes no pool."""
class TagWitness:
    @classmethod
    def open(cls, pdf: Path, *, jobs: int | None = None, executor: Executor | None = None): ...
```

```python
# src/reflow/analyze/structure.py  (new, ~40 lines; owns the order of the tree post-passes)
def finish(run: Run, backbone: Backbone) -> None:
    """Make the backbone a finished tree. Pure over the model and the engine's lines: no file,
    no pdfium, no pool. The order is data dependence: flag_structure reads tables as the engine
    built them → row_headers.apply after fuse filled authoritative /TH scope (U20) so the
    heuristic only fills gaps → [U22 notes: needs backbone.pages; before sections so NOTE nodes
    nest] → [U21 nest_sections: last, every earlier pass reads the flat list] → fill_labels →
    ensure_unique_ids after every node exists (SECTIONs included)."""
    raise NotImplementedError

# src/reflow/analyze/page_numbers.py  (+ fill_labels: the only writer of PageInfo.label after ingest)
def fill_labels(doc: Document, pages: list[PageContent] | None) -> None:
    """Pages whose label is "" get the printed number inferred from `pages`
    (collect_page_number_candidates + infer_printed_labels; moved from convert.py), else
    str(page.number). With no real labels in the file and no inference, every page gets its
    number, as today."""
    raise NotImplementedError
```

```python
# src/reflow/analyze/enrich.py  (+ describe; the module already owns alt text)
type Figures = dict[str, tuple[str, int, int]]    # node id → (file name, width, height)

def describe(run: Run, provider: Provider) -> Figures:
    """Crop every FIGURE with a bbox to stage/FIGURES_DIR (pdfium, under run.workers.pdfium),
    then enrich_figures with `provider` and the carried alt-text cache. The alt facts land on
    the nodes; the files are returned for the renderer. The one pass besides publish that
    writes files, because the crops must exist before alt text runs."""
    raise NotImplementedError
```

```python
# src/reflow/analyze/review.py  (+ queue)
def queue(doc: Document) -> list[ReviewItem]:
    """confidence.apply(doc), then items(doc). The one call that scores a document: the pipeline,
    the tests and the inspector use it. `items` stays the pure reader for an already scored
    document (U31 checks review.json against items on the reloaded document.json)."""
    raise NotImplementedError
```

```python
# src/reflow/output.py  (+ names as constants, publish; the module owns staging and the swap)
WORKING_PDF = "working.pdf"; ORIGINAL_PDF = "original.pdf"; DOCUMENT_JSON = "document.json"
REVIEW_JSON = "review.json"; ALT_CACHE = "alt-text-cache.json"
TRACE_DIR = "trace"; PAGES_DIR = "pages"; FIGURES_DIR = "figures"; LAYOUT_DIR = "layout"
# PUBLIC_NAMES / INTERNAL_NAMES / CARRIED are built from these constants: a name exists once.

@dataclass(frozen=True)
class SiteStats:
    chunks: int; headings: int; index_bytes: int; largest_chunk_bytes: int

def publish(run: Run, backbone: Backbone, figures: Figures, items: list[ReviewItem]) -> SiteStats:
    """Write every file derived from the finished Document into run.stage, in one place:
      1. page images when options.page_images: render_pages(run.working, stage/PAGES_DIR, n,
         executor=run.workers.pool, workers=run.workers.jobs or None, on_done=tick)
         (U33: widths=options.page_widths)
      2. body = run.doc.to_json(indent=None); digest = sha256(body)[:12]; DOCUMENT_JSON ← body
         (serialized once: budget-appendix's model is 109 MB)
      3. REVIEW_JSON ← items  (render_html no longer writes it)
      4. LAYOUT_DIR/NNNN.json ← sidecars.write_page_layouts(run.doc, stage)
      5. TRACE_DIR/NNNN.json ← backbone.trace, when present
      6. render_html(run.doc, run.doc.root.attrs["title"], stage, figures=figures,
         labels={p.number: p.label for p in run.doc.pages}, has_page_images=…, version=digest)
    The swap into out_dir stays in `staged`."""
    raise NotImplementedError

# src/reflow/render/html.py: render_html(..., version: str = "") passes it to make_manifest;
# review_items and the review.json write are deleted; the returned dict loses errors/warnings
# (SiteStats fields only). The renderer scores nothing.
```

```python
# src/reflow/cli.py  (each option declared once as an Annotated alias; both commands use them)
EngineOpt = Annotated[str, typer.Option(help=f"Layout engine: {', '.join(ENGINES)}. …")]
OcrOpt = Annotated[str, typer.Option(help=f"OCR image-only pages: {', '.join(OCR_MODES)}.")]
# likewise DeviceOpt, AltTextOpt, AllowRestrictedOpt, PageImagesOpt, JobsOpt

def report(summary: Summary, out_dir: Path, console: Console, err: Console) -> None:
    """The lines in Usage. Reads Summary attributes only: a missing field is an AttributeError."""

# Exit codes: RestrictedPdf → 3; ValueError | ProviderUnavailable | OcrUnavailable |
# pikepdf.PasswordError → 2; pikepdf.PdfError → 1. audit and doctor appended per the U13 brief.
```

```python
# src/reflow/model.py  (additive)
@dataclass
class PageInfo:
    ...
    label: str = ""    # printed page label ("iv", "10"); serialized only when set

# src/reflow/checks/source.py: AuditReport.by_id -> dict[str, Finding]  (U13; rest per the plan)
```

### How data flows

`prepare` is the only pass that opens the original and the only one that writes `working.pdf`.
From `build` on, every reader opens `run.working`, which no longer changes, and each pass adds
to the `Document` only what the module map's "writes" column says. A reader traces input to
output through `convert.py` and six pass signatures without opening a seventh file.

Invariants, each with one owner:

- Options are valid: `Options.__post_init__`. `ocr` names come from `ingest.ocr.OCR_MODES`
  (next to `make_runner`); `engine` names from `run.ENGINES`, which `analyze.engine` asserts
  against its dispatch table at import.
- The working copy is immutable after `prepare` returns: `prepare` (no other pass takes a
  writable handle; the `Run` field cannot be rebound).
- The tree's text has no U+FFFD, whatever the engine: `engine.build`.
- `node.confidence` is written only by `confidence.apply`, called only by `review.queue`.
- `PageInfo.label`: ingest records the file's label; `fill_labels` is the only later writer.
- `doc.root.attrs["title"]`: seeded by ingest, decided by `evidence.witness`, read by `publish`.
- Output names exist once: `output.py` constants; `PUBLIC_NAMES`/`INTERNAL_NAMES`/`CARRIED` derive.
- `manifest.v` and `document.json` come from the same serialized string: `publish`.
- pdfium in the parent is serialized: `Workers.pdfium`, held by `prepare` and `describe`;
  Docling engines keep `max_docs = 1` in `convert_many`.
- A Run never adds processes beyond its `Workers`: `extract_document`, `render_pages` and
  `read_tags` take `executor=run.workers.pool`.

Validation at the boundary, trust inside: `Options`, `make_provider`, `check_replaceable` in
`convert()`; passes take typed `Run`/`Backbone` and assert nothing.

Interface depth: `convert(pdf, out_dir, **options) -> Summary` hides staging, pools, locks, OCR,
three engines, witnesses, alt text and nine output files behind one call whose keyword options
are all user-meaningful (none names a stage). `publish` hides six writes and the digest;
`review.queue` hides the apply-before-items rule; `workers_for` hides the pool policy that today
lives in `extract_document`, `render_pages` and `_read_contents` separately. Deliberately absent:
a pass registry, runtime `reads`/`writes` declarations, a `Pipeline` object, per-stage flags.

### Module map

| Module | Knows | Reads from Run | Writes |
|---|---|---|---|
| `run.py` (new) | option set, worker/lock contract, timing and progress | – | – |
| `convert.py` | the order of the passes; `Summary`; `convert_many`'s pool sharing | all, by composition | `Summary` |
| `ingest/__init__.py` `prepare` | the source: repair, decrypt, publish, restriction, OCR, page info, raw labels | pdf, stage, options, workers | the `Run` itself; source facts |
| `analyze/engine.py` `build` | what each engine needs and yields; the no-U+FFFD invariant | options, working, workers, doc | `root.children`, unicode facts; `Backbone` |
| `analyze/evidence.py` `witness` | what the tags, links, bookmarks and Docling say; the title | working, workers, doc, backbone.routing | `attrs["title"]`, title/witness facts, (U20) filled attrs and spans |
| `analyze/structure.py` `finish` | the order of the tree post-passes and why | doc, backbone.pages | structure facts, scope/ids, `PageInfo.label`, (U22 notes, U21 sections), unique ids |
| `analyze/enrich.py` `describe` | figure files and alt text | doc, working, workers, stage | `figures/`, alt facts |
| `analyze/review.py` `queue` | that scoring precedes reading | doc | `node.confidence` (via apply); items |
| `output.py` `publish` | names, digest, what is public, the order files are written | doc, backbone.trace, working, workers, stage, options | every other file |
| `checks/source.py`, `doctor.py` | SRC-* checks; machine probes | – | reports |
| `cli.py` | exit codes and presentation | – | stdout |

Deleted from `convert.py`: `page_labels`, `_has_real_labels`, `page_labels_with_inference`,
`ENGINES`/`DEVICES` and `PDFIUM_LOCK` (to `run.py`; `convert` re-exports `PDFIUM_LOCK` as the
same object), `_convert`. Deleted from `render/html.py`: `review_items`, the `review.json` write.

## Synthesis decision

**Base: candidate B.** Both candidates hide the same complexity behind `convert()`; they differ
in what the next contributor sees from one file. B's shape makes the local edit the right edit
more often: a unit that adds a fact needs no `Summary` change (A's `Finished` → `Summary.build`
with nine arguments → `report` is a hand-assembled chain that every new counter must thread
through); a unit that needs the pool or the lock reads `run.workers` instead of growing a
signature and every caller (A threads `(jobs, executor)` into each stage and each stage repeats
the "executor, else pool, else serial" policy); a unit that adds an output file names it in
`output.py` once (A leaves the names as literals in `convert.py` beside `OUTPUT_NAMES`, the one
hand-synced list the brief told us to look for). B's `publish` also gives `review.json` a writer
that computed nothing, instead of A's `render_html(review=...)`, which keeps the renderer in the
review path.

**Adapted from A:** `Options` excludes `jobs` (it is the run, not the document; `Workers.jobs`
owns it, and `convert_many` passes it per call); the typer `Annotated` aliases and one
`report()` shared by `convert` and `convert-many` (the CLI's hand-synced list); `RestrictedPdf`
as a named `PermissionError` subclass for the exit-3 path; `review.queue` as the single scoring
call; `structure.finish` kept pure (no file, no pdfium, no pool), with witness I/O outside it;
`Summary.ocr` kept as the typed `OcrResult`; the `convert.PDFIUM_LOCK` re-export (a test asserts
identity); the insistence that no `NotImplementedError` scaffold is reachable between units.

**Changed from B:** `Run` is frozen (B's mutable `Run` was the god-object risk: every pass could
rebind `working` or `doc`; now the only mutable reach is the `Document`, with a writer per
field); `OCR_MODES` lives in `ingest/ocr.py` next to `make_runner` instead of a second copy in
`run.py`; `ENGINES` is checked against `engine.py`'s dispatch table at import; page images are
written by `publish` and the rule is stated ("publish writes every file except `figures/`,
which must exist before alt text"); `Document.flow` stays with U21 (its owner) rather than
landing in U18; B's five U18 sub-units are re-cut into three (see `units.md`), because B's U18d
and U18e were two and four lines of pipeline code each once the spine exists.

**Rejected:** A's three stages (`prepare`/`run_engine`/`finish` plus an inline tail): `finish`
is "everything after the engine", a temporal bucket whose `Finished` record carries five
unrelated counters, and the inline tail leaves figures, images, html, document.json, sidecars
and trace as six writers in `convert.py`. A's `labels_for` (a second pdfium open under the lock
to re-read what ingest already saw). A's `Prepared` record returned to a `_convert` that then
builds its own state (one representation twice across a boundary). B's `Options.jobs`. B's
`title` fact is kept, but as the record of origin only (weight 0, no severity).

## Tradeoffs accepted

- We accept that every pass can read every `Run` field in exchange for stable pass signatures;
  the "writes" column is the contract, and the frozen dataclass makes rebinding impossible.
- We accept two sequential writers of `PageInfo.label` (ingest records, `fill_labels` completes)
  in exchange for deleting a pdfium open and a labels dict threaded through five calls.
- We accept `figures/` written by `describe`, not `publish`, because crops must exist before
  alt text runs and the alternative (crop in publish, describe after) reorders the pipeline.
- We accept `convert()` returning a `Summary` dataclass (`DocResult.summary` changes type; one
  test reads `.summary["pages"]`) in exchange for one typed origin per field.
- We accept one pool for a single `convert -j N` run (`workers_for`) instead of one per stage,
  which changes process behaviour slightly (the pool lives through layout) in exchange for
  `TagWitness` never spawning its own.
- We accept re-reading `page_info` for OCR'd pages (a few ms each, under the lock) so the hybrid
  router and `audit` see the working copy's truth; the `ocr-page` fact keeps the history.
- We accepted `Options.page_widths` existing from U18 with no flag until U33, so U33 added a flag
  and one `render_pages` argument without re-threading a parameter.
- We accept U21 and U22 each adding one line to `structure.finish` (two files, not one) because
  the post-pass order is knowledge that must live somewhere, and a dependency-declaring registry
  is the hand-synced-list red flag in a hat.

## Alternatives considered

- **Insert the wave-1 calls into today's `_convert`** (the plan's U18 as written). Exposes
  nothing new, but leaves order, lock discipline, file names and the summary shape in one
  200-line function that U20, U21, U22 and U33 then edit concurrently. Rejected: the merge
  geometry is the thing being designed away.
- **Passes as pure `(Document, …) -> Document` functions with the resources as a second
  argument.** Cleaner on paper; every pass needs the working path, the pool and the lock, so the
  signatures converge on `(run, doc, backbone, …)` while `doc` is per run anyway. Rejected for
  `Run.doc`, with the non-document by-products (`Backbone`, `Figures`, items) still explicit.
- **A `Stage` protocol and a list run in a loop.** Symmetric and pluggable; also a registry
  nobody asked for, a second place where the order lives, and progress/timing plumbing per
  stage. Exposes more than it hides. Rejected.
- **An `Output` class with a method per artifact.** Nine forwarders to `write_text`; the depth is
  in `staged` and the names, which `output.py` already has. Rejected for one `publish`.

## Open questions and risks

For the human (defaults in parentheses apply until answered):

1. Should `convert()` return the `Summary` dataclass (yes; only `cli.py` and one test read it)?
2. Is one private pool per `reflow convert -j N` run acceptable (yes; byte-identity is unaffected
   and the pool-sharing path is the one `test_parallel` already covers)?
3. `PageInfo.label` on the model and in `document.json` when set, without a schema bump (yes;
   additive, `from_dict` tolerates its absence)?
4. The title's origin as a weight-0 `title` fact in `CODES` (yes), or `TitleChoice` only?
5. Re-read `page_info` for OCR'd pages (yes, B) or keep `SCANNED` as the record (A)?
6. Throttle `ocrmypdf` under `convert_many` (`jobs // max_docs`)? (no; until it hurts)

From #72: Q1 restricted PDFs (refuse, exit 3, `REFUSE_RESTRICTED` is the switch); Q2 OCR tools
(skip with a reason; `scan-1` xfail stays until installed); Q3 Docling OCR (no; a `Runner`
slot); Q4 device/remote alt text (`Options.device` stays `"cuda"` until U14 flips it); Q5 srcset
(decided in U33: 800 px plus one 1200 px width, the 1200 px width skipped past 300 pages;
see "Page image widths" below); Q6 one corpus list (not touched); Q7 OCR fixture
(`samples/scan.pdf`).

Risks: `test_a_failed_conversion_keeps_the_previous_output` monkeypatches
`reflow.convert.analyze`; after U18a it patches `reflow.analyze.engine.analyze`. Moving
`PDFIUM_LOCK` must keep one object (`convert.PDFIUM_LOCK is run.PDFIUM_LOCK`; assert it in a
test). `review.py` imports `render.language`, so `review.queue` is reachable from `analyze`
without a cycle only while `render.language` imports the model alone: keep it so.

## Next implementation step

U18a: create `run.py`, move today's `_convert` body into `prepare`/`build`/`witness`/`finish`/
`describe`/`publish` with no behaviour change beyond the four one-line wirings (sidecars, digest,
row headers, review from the ledger), make the fast suite and page checks `-k "fw9 or resnet or p17"`
pass identically, and merge so U18b, U18c and wave 2 can start in their own worktrees.


## Page image widths (U33, issue #62, open question 5 of #72)

Decision: write the default 800 px image (`pages/NNNN.webp`) and one high-DPI width, 1200 px
(`pages/NNNN-1200.webp`), and serve both with `srcset` and `sizes`. The original-page card is
up to 64 rem (1024 px) wide, so at a device pixel ratio of 2 the 800 px image was scaled up
1.28x, and sharper than that only with more pixels. The viewer's `sizes` top out near 1024 CSS
px and these are a secondary "view original" surface, so 1200 px (1x fully covered, visibly
sharper at 2x, 2.25x the pixels of 800 px) was chosen over 1600 px (4x the pixels, 3.7x the
bytes on the test document). Rejected: 1600 px, and three or more widths (the storage grows
with each); AVIF (not measured here; it would add a
third file format to every viewer); rendering on demand (needs a server the static site does not have).

Storage: the estimate in #72 was 2.7x. Measured on `samples/p17.pdf` (142 pages): 17,522,918
bytes at 800 px alone, 49,837,822 with both widths (2.84x; the 1200 px images average 228 KB
against 123 KB). At 1600 px it was 64,307,000 (3.7x). The large width is still bounded by length:

- `LARGE_WIDTH_MAX_PAGES = 300` in `render/pages.py`. A document with more pages gets the first
  width only (`widths_for`), about 68 MB of large images at the limit. The CLI summary says so when it happens:
  `Page images: 800 px only (document over 300 pages; --srcset-max-pages to change)`.
- `reflow convert --srcset-max-pages N` changes the limit (0 = no limit);
  `--page-widths 800,1200` sets the widths themselves (a single width turns srcset off).
- `manifest.json` carries `imageWidths`, the widths actually written, so every viewer builds the
  same `srcset` and a skipped width is never requested. Absent (older output): one image.
- The first width keeps the plain `NNNN.webp` name, so existing links and viewers still work.
  Every candidate URL carries the same `?v=<digest>` as the 800 px one (`pageImageSet` in
  `web/src/reflow/core.ts`).
