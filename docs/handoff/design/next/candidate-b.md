# Candidate B: a `Run` that owns the resources, passes that enrich one `Document`, one publisher

Date: 2026-10-15. Base: `feat/table-evidence` at `5c8826d`. Scope: U18 (#65), U13 (#64), then
wave 2 (U20–U36, #72). Companion to `phase-next.md` (the ledger design, unchanged here) and
`phase-next-plan.md` (the unit briefs, re-cut at the end of this document).

Shape in one sentence: `convert.py` becomes a nine-line sequence over a `Run` (options,
workers, pdfium lock, stage dir, progress, timings, the `Document`), each pass is the module
that owns that knowledge, the `Document` plus its fact ledger is the only thing passes hand
each other, and `output.publish` is the one function that turns the finished `Document` into
files. The CLI prints a `Summary` that is computed from the `Document`, never assembled by hand.

## Usage (caller's view)

### CLI

```
reflow convert in.pdf -o out/ [--ocr auto|none|ocrmypdf] [--allow-restricted]
                              [--device auto|cuda|cpu|mps] [--alt-text none|local|claude]
                              [--engine heuristic|docling|hybrid] [-j N] [--no-page-images]
reflow convert-many a.pdf out/a b.pdf out/b [-j N] [--max-docs 2] [--ocr …] [--device …]
reflow audit in.pdf [--json] [--password …]      # SRC-* table; exit 1 on a failing check
reflow doctor                                     # pdfium, qpdf, tesseract, ocrmypdf, docling, cuda, chromium
```

Exit codes of `convert`: 0 ok; 1 unreadable PDF; 2 bad option or provider unavailable;
3 the PDF forbids text extraction and `--allow-restricted` was not given.

Summary printed by `convert` (every line is read off `Summary`, see below):

```
Form W-9: 6 pages → out/index.html (engine: heuristic)
Title: Form W-9 (from meta)                         # red + "(suspect)" when title-suspect
14 chunks, 31 headings, 2 figures, 9 tables; index.html 61 KB, largest chunk 48 KB
6 image-only pages without text                     # red, only when ocr-missing exists
3 errors, 12 warnings on 5 pages (see out/review.json)
Time: ingest 0.4s, ocr 0.0s, extract 1.9s, layout 2.2s, figures 0.1s, alt_text 0.0s, publish 0.8s
```

### Call site 1: `reflow convert` (cli.py)

```python
from reflow.convert import convert
from reflow.run import Options

summary = convert(pdf, output, on_progress=update,
                  password=password, page_images=page_images, engine=engine, device=device,
                  alt_text=alt_text, ocr=ocr, allow_restricted=allow_restricted, jobs=jobs)
console.print(f"[bold]{summary.title}[/bold]: {summary.pages} pages → {output}/index.html")
if summary.ocr_missing:
    console.print(f"[red]{summary.ocr_missing} image-only pages without text[/red]")
r = summary.review
console.print(f"{r['errors']} errors, {r['warnings']} warnings on {r['pages']} pages")
```

`convert` raises `ValueError` (bad option), `ProviderUnavailable`, `PermissionError`
(restricted), `pikepdf.PasswordError` / `pikepdf.PdfError` before or during work; the CLI maps
them to exit codes and nothing else. No option is validated in the CLI.

### Call site 2: the page-check corpus and `convert-many` (unchanged shape)

```python
results = convert_many([(pdf, out) for ...], jobs=default_jobs(), max_docs=2, page_images=False)
ok = [r for r in results if r.ok]          # r.summary is a Summary, r.error the exception
```

### Call site 3: a wave-2 unit adds its behaviour without opening `convert.py`

U22 (footnotes) touches `analyze/notes.py` (its algorithm), `render/html.py` (its markup)
and adds one line to the pass that owns tree post-processing:

```python
# src/reflow/analyze/structure.py
def finish(run: Run, backbone: Backbone) -> None:
    flag_structure(run.doc.root)
    row_headers.apply(run.doc.root)
    if backbone.pages is not None:                                          # U22 adds
        notes.attach_footnotes(run.doc.root.children, backbone.pages, body_size(backbone.pages))
    run.doc.root.children = nest_sections(run.doc.root.children)            # U21 adds
    ...
```

U20 (fuse) touches `analyze/evidence.py` only: `witness()` already opens the bookmarks and
chooses the title; U20 adds the witnesses and the `fuse` call under it. U24 touches
`confidence.py` weights. U23 and U25 touch the renderer. The `Summary` and the CLI need no
edit for any of them because the counts they add are facts, and `Summary.facts` counts facts.

`reflow audit` is `checks.source.audit(pdf) -> AuditReport`; `report.failed` sets the exit code.

## Shape

### Data first

```
Options  (frozen)  what the caller asked for; validated once in __post_init__
Workers  (frozen)  the process pool (or None), its size, the process-wide pdfium lock
Run                one conversion: pdf, stage dir, Options, Workers, progress, seconds, and
                   what the source pass established: working.pdf, the Document, the OcrResult
Backbone           what the engine produced besides the tree: pages (lines), tables, trace, routing
Document           the tree + page info + facts; every pass reads it, each writes its own facts
Summary  (frozen)  derived from (Run, Backbone, figures, review items, site stats) at the end
```

The `Document` grows one field: `PageInfo.label` (the printed page label). Today labels are
read by opening pdfium a second time under the lock at render time and passed to `render_html`
as a dict; the sidecar and the manifest both want them. The label is a page fact; the page's
owner (ingest) reads it while it already has the page open, the structure pass infers the
missing ones from printed numbers, and the publisher reads them off the pages. One source,
no dict threaded across five calls.

The published title moves onto the tree: `doc.root.attrs["title"]` is set by the witness pass
from `TitleChoice`, with `title-suspect` already recorded by `title.choose_title`. Ingest
already seeds that attr from the metadata, so the attr's meaning ("the title we publish") is
unchanged and nothing reads it before the witness pass.

### The type sketch

```python
# src/reflow/run.py  (new; imports only model, extract.parallel, analyze.enrich for the names)
from __future__ import annotations
import threading
from concurrent.futures import Executor
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterator, Literal

# on_progress(stage, done, total); total None when unknown.
type Progress = Callable[[str, int, int | None], None]
type Tick = Callable[[int, int | None], None]

# pdfium is not thread-safe and keeps process-wide state. convert_many runs documents on
# threads, so every pdfium call made in this process (ingest, needs_ocr, figure crops, Docling's
# backend) holds this lock. Pool workers are other processes and need no lock. There is one
# lock per process, never one per Run: Workers only carries a reference to it.
PDFIUM_LOCK = threading.RLock()

ENGINES = ("heuristic", "docling", "hybrid")
DEVICES = ("auto", "cuda", "cpu", "mps")
OCR_MODES = ("auto", "none", "ocrmypdf")


@dataclass(frozen=True)
class Options:
    """Everything `convert` accepts as a keyword. Validated here, once; nowhere else."""
    password: str = ""
    page_images: bool = True
    engine: str = "heuristic"
    device: str = "auto"            # plan default; U14 decides what "auto" picks
    alt_text: str = "none"
    ocr: str = "auto"
    allow_restricted: bool = False
    jobs: int = 1
    chunk_pages: int | None = None  # extract.parallel.CHUNK_PAGES
    page_widths: tuple[int, ...] = (800,)   # U33 widens; declared so the field has one home

    def __post_init__(self) -> None:
        # TODO(U18a): engine in ENGINES, device in DEVICES, ocr in OCR_MODES, jobs >= 1,
        # page_widths non-empty ascending; messages as today ("unknown engine: 'x' (use ...)").
        # alt_text is validated by enrich.make_provider in convert() (it also probes the model).
        raise NotImplementedError


@dataclass(frozen=True)
class Workers:
    """The process pool a conversion submits page work to, and the pdfium lock.

    `pool` None means every stage runs in this process. `jobs` is the pool's worker count,
    used to size chunks; with no pool it is 1. One Workers is shared by every Run under
    convert_many; `convert` with jobs > 1 makes a private one for its own Run (one pool for
    extraction, page images and tag reading, instead of one pool per stage as today)."""
    pool: Executor | None
    jobs: int
    pdfium: threading.RLock = PDFIUM_LOCK

    @classmethod
    def serial(cls) -> Workers: ...

    @classmethod
    @contextmanager
    def private(cls, jobs: int) -> Iterator[Workers]:
        """A pool of `jobs` spawn workers for one Run, shut down on exit."""
        # TODO(U18a): make_pool(jobs) when jobs > 1 else serial(); shutdown(wait=True) in finally.
        raise NotImplementedError


@dataclass
class Run:
    """One conversion in flight. Built by ingest.prepare once the source is open; read by
    every pass; never shared between documents.

    Invariants: `working` is written only by ingest.prepare (normalize, then OCR in place) and
    is immutable once prepare returns; no pool task may read it before that. Every file a pass
    writes goes under `stage`, with its name from reflow.output. `seconds` is append-only."""
    pdf: Path                     # the file the user gave: copied byte for byte, read for meta
    stage: Path                   # the staging folder from output.staged; becomes out_dir on success
    options: Options
    workers: Workers
    progress: Progress
    doc: Document
    working: Path                 # stage / output.WORKING_PDF
    ocr: OcrResult
    seconds: dict[str, float] = field(default_factory=dict)

    @contextmanager
    def step(self, name: str, label: str | None = None, total: int | None = None) -> Iterator[Tick]:
        """Time a stage into `seconds[name]` and give the body a tick(done, total) that forwards
        to `progress(label, ...)`. Replaces the eight `t = perf_counter()` / `timed()` pairs and
        the `nonlocal done` closures in today's _convert."""
        # TODO(U18a): tick accumulates `done` when callers pass per-chunk counts (extract, pages).
        raise NotImplementedError
```

```python
# src/reflow/convert.py  (after U18; the whole pipeline is visible here)
def default_jobs() -> int: ...

def convert(pdf: Path, out_dir: Path, *, executor: Executor | None = None,
            on_progress: Progress | None = None, **options) -> Summary:
    """Convert `pdf` into `out_dir`. Keyword options are the fields of run.Options.

    Fails before any work on a bad option (ValueError), an unavailable alt-text provider
    (ProviderUnavailable) or an out_dir holding foreign files (ValueError). With `executor`
    the page work goes to that pool (convert_many); else jobs > 1 makes a private one."""
    opts = Options(**options)                       # the one place options are checked
    provider = make_provider(opts.alt_text)         # probes the model now, not after ingest
    check_replaceable(out_dir)
    progress = on_progress or (lambda *_: None)
    with staged(out_dir) as stage, _workers(executor, opts.jobs) as workers:
        run = ingest.prepare(pdf, stage, opts, workers, progress)   # working.pdf, original.pdf, Document, OCR
        backbone = engine.build(run)                                # root.children; pages/tables/trace/routing
        evidence.witness(run, backbone)                             # title; U20: tags, links, bookmarks, Docling → facts
        structure.finish(run, backbone)                             # structure facts, row headers, (notes, sections), labels, ids
        figures = enrich.describe(run, provider)                    # figure crops + alt text
        confidence.apply(run.doc)                                   # the one writer of node.confidence
        items = review.items(run.doc)                               # the one reader for review.json
        site = output.publish(run, backbone, figures, items)        # every document-derived file
    return Summary.of(run, backbone, figures, items, site)


@contextmanager
def _workers(executor: Executor | None, jobs: int) -> Iterator[Workers]:
    """The shared pool as a Workers when given; else a private one for jobs > 1; else serial."""
    raise NotImplementedError


@dataclass(frozen=True)
class Summary:
    """What a conversion produced, for the CLI and DocResult. Every field is computed from the
    Document, its ledger, or the publisher's measurements; nothing is carried by hand."""
    title: str
    title_origin: str               # meta | bookmark | heading | docling | filename
    engine: str
    pages: int
    figures: int                    # FIGURE nodes with a bbox
    tables: int                     # TABLE nodes
    chunks: int
    headings: int
    index_bytes: int
    largest_chunk_bytes: int
    review: dict[str, int]          # review.summary(items): errors, warnings, pages
    facts: dict[str, int]           # code → count over nodes, pages and the root (after apply)
    ocr: dict                       # runner, attempted, done, failed  (from run.ocr)
    ocr_missing: int                # pages carrying an ocr-missing fact (derived from facts)
    docling_pages: dict[int, list[str]]
    alt_text: dict                  # provider + enrich counts
    alt_text_errors: list[str]
    seconds: dict[str, float]

    @classmethod
    def of(cls, run: Run, backbone: Backbone, figures: Figures, items: list[ReviewItem],
           site: SiteStats) -> Summary:
        # TODO(U18a): counts by walking run.doc.root.walk(); facts via Counter over
        # node.facts + page.facts + root.facts; title/origin from root.attrs and the
        # "title" fact; ocr_missing = facts.get("ocr-missing", 0).
        raise NotImplementedError


@dataclass
class DocResult:
    pdf: Path
    out_dir: Path
    summary: Summary | None = None
    error: BaseException | None = None


def convert_many(docs, *, jobs: int, max_docs: int = 2, on_start=None, on_done=None,
                 on_progress=None, **options) -> list[DocResult]:
    """As today: one _PoolHolder, one thread per running document, max_docs forced to 1 for
    docling/hybrid/local alt text (models in the parent). Passes holder.get() as `executor`."""
    raise NotImplementedError
```

```python
# src/reflow/ingest/__init__.py   (+ prepare; the package already owns load, classify, ocr)
WORKING_PDF = "working.pdf"; ORIGINAL_PDF = "original.pdf"   # live in reflow.output; imported

def prepare(pdf: Path, stage: Path, options: Options, workers: Workers, progress: Progress) -> Run:
    """Open the source and return the Run: the working copy written and OCR'd, the original
    published, the Document with page info, labels and the source facts.

    Order (each step's reason): normalize(pdf, working, password) so every later reader sees a
    repaired, decrypted file; publish_original(pdf, stage/original.pdf) byte for byte (#44);
    ingest(working, original=pdf) under workers.pdfium → Document; restricted_action(
    meta allows extract, options.allow_restricted): "refuse" raises PermissionError (exit 3),
    "flag" appends Fact("extract-forbidden") to root; needs_ocr(doc, working) under the lock;
    ocr_pages(working, scanned, make_runner(options.ocr)) with no lock (ocrmypdf is a
    subprocess writing a temp file then os.replace); record(doc, result, scanned); then, under
    the lock, re-read page_info for the pages OCR'd so kind/char_count describe the working
    copy the engine will read (the ocr-page fact keeps the history)."""
    # TODO(U18b): ingest() gains PageInfo.label = pdfium get_page_label(i) or "" in its loop.
    raise NotImplementedError
```

```python
# src/reflow/analyze/engine.py   (new; the if/elif on `engine` leaves convert.py)
@dataclass
class Backbone:
    """What the engine knows besides the tree it put under root.children.
    `pages` is None for --engine docling: the heuristic lines were never extracted, so the
    passes that read lines (notes, label inference) skip."""
    pages: list[PageContent] | None
    tables: dict[int, list[TableData]]
    trace: dict                      # heuristic engine's per-page record; {} otherwise
    routing: Routing | None          # hybrid only: hard pages, decisions, (U20) docling_nodes

def build(run: Run) -> Backbone:
    """Run the engine named in run.options and set run.doc.root.children. Afterwards the
    tree's text holds no U+FFFD (leaders.normalize_document) - the backbone's text invariant,
    owned here because every engine must meet it."""
    # TODO(U18a): heuristic: extract_document(run.working, ..., executor=run.workers.pool,
    # jobs=run.workers.jobs, on_pages=tick) under run.step("extract"), then analyze(pages,
    # tables, trace=trace) under run.step("layout"); docling: analyze_docling(run.working,
    # device) (lazy import; holds no pdfium lock, convert_many forces max_docs=1); hybrid:
    # analyze_hybrid(...) → nodes, routing. Progress labels as today.
    raise NotImplementedError
```

```python
# src/reflow/analyze/evidence.py   (+ witness; U20 fills fuse and the witness list)
def witness(run: Run, backbone: Backbone) -> FusionReport | None:
    """What the PDF's own structure and the other engines say about the tree, recorded as
    facts; and the title, chosen from the same evidence.

    bookmarks = read_bookmarks(run.working) (pikepdf; no pdfium lock);
    first = bookmarks[0].title if bookmarks and bookmarks[0].page == 1 else None;
    choice = title.choose_title(run.doc.root.children, run.doc.meta.get("title"), first, run.pdf.name);
    run.doc.root.attrs["title"] = choice.text; root.facts += choice.facts +
    [Fact("title", HEURISTIC, origin detail, {"origin", "score"})]   # weight 0, no severity: the record
    U20: witnesses = [TagWitness.open(run.working, executor=run.workers.pool, jobs=run.workers.jobs),
    LinkWitness.open(run.working), BookmarkWitness(bookmarks, page_texts(run.doc)),
    DoclingWitness(backbone.routing.docling_nodes) if backbone.routing else None];
    return fuse(run.doc, witnesses)."""
    raise NotImplementedError
```

```python
# src/reflow/extract/tags.py   (one parameter; the only edit to a wave-1 module)
def read_tags(pdf: Path, pages: list[int] | None = None, *, jobs: int | None = None,
              executor: Executor | None = None) -> dict[int, TagPage]:
    """... `executor` given: page contents are read on it (its .map) and no pool is made here,
    so a Run under convert_many never adds processes beyond the shared pool."""
```

```python
# src/reflow/analyze/structure.py   (new, ~40 lines; owns the order of the tree post-passes)
def finish(run: Run, backbone: Backbone) -> None:
    """Make the backbone a finished tree. Order is data dependence, not habit:
    flag_structure (reads tables as the engine built them) → row_headers.apply (after fuse
    filled authoritative /TH scope, so the heuristic only fills gaps) → [U22 notes: needs
    backbone.pages and body size; before sections so NOTE nodes nest] → [U21 nest_sections:
    last, every earlier pass reads the flat list] → page labels: for pages whose label is ""
    infer from printed numbers (collect_page_number_candidates(backbone.pages) when pages is
    not None, infer_printed_labels), else str(number) → ensure_unique_ids (after every node is
    created, including SECTIONs)."""
    raise NotImplementedError
```

```python
# src/reflow/analyze/enrich.py   (+ describe; the module already owns alt text)
type Figures = dict[str, tuple[str, int, int]]    # node id → (file name, width, height)

def describe(run: Run, provider: Provider) -> Figures:
    """Crop every FIGURE with a bbox to stage/figures (pdfium, under run.workers.pdfium),
    then enrich_figures with `provider` and the carried alt-text-cache.json. Returns the
    figure files the renderer needs; the alt facts land on the nodes."""
    raise NotImplementedError
```

```python
# src/reflow/output.py   (+ publish; the module already owns names, staging and the swap)
WORKING_PDF = "working.pdf"; ORIGINAL_PDF = "original.pdf"; DOCUMENT_JSON = "document.json"
REVIEW_JSON = "review.json"; TRACE_DIR = "trace"; PAGES_DIR = "pages"; FIGURES_DIR = "figures"
# PUBLIC_NAMES / INTERNAL_NAMES are built from these constants, so a name exists once.

@dataclass(frozen=True)
class SiteStats:
    chunks: int; headings: int; index_bytes: int; largest_chunk_bytes: int

def publish(run: Run, backbone: Backbone, figures: Figures, items: list[ReviewItem]) -> SiteStats:
    """Write everything derived from the finished Document into run.stage, in one place:
      1. page images: render_pages(run.working, stage/pages, executor=run.workers.pool, ...)
         when options.page_images (U33: widths=options.page_widths);
      2. body = run.doc.to_json(indent=None); digest = sha256(body)[:12]; document.json ← body;
      3. review.json ← items (render.html no longer writes it; html.review_items is deleted);
      4. layout/NNNN.json ← sidecars.write_page_layouts(run.doc, stage);
      5. trace/NNNN.json ← backbone.trace, when present;
      6. render_html(run.doc, run.doc.root.attrs["title"], stage, figures=figures,
         labels={p.number: p.label for p in run.doc.pages}, has_page_images=...,
         version=digest) → SiteStats.
    The swap into out_dir stays in `staged` (the caller's context manager)."""
    raise NotImplementedError
```

```python
# src/reflow/checks/source.py and doctor.py   (U13; bodies per the plan)
def audit(pdf: Path, password: str = "") -> AuditReport: ...   # reads the original, never normalizes
def probes() -> list[Probe]: ...
# cli.py: @app.command() audit(pdf, password, as_json) → rich table | JSON; exit 1 when report.failed
#         @app.command() doctor() → rich table; exit 0
```

```python
# src/reflow/model.py   (additive)
@dataclass
class PageInfo:
    ...
    label: str = ""          # printed page label ("iv", "10"); "" until ingest/structure set it
                             # serialized only when set, so old document.json still loads

class Document:
    def flow(self) -> Iterator[Node]:
        """Implemented in U18a (six lines: yield children, descending into SECTION only). It is
        correct before any SECTION exists, and every pass written from now on iterates it."""
```

### How data flows

`prepare` is the only pass that writes `working.pdf` and the only one that opens the *original*.
From `build` on, every reader opens `run.working`, which no longer changes, and each pass adds
to the `Document` only what the module map's "writes" column says. A reader traces input to
output through `convert.py` and the six pass signatures without opening a seventh file.

Invariants, each with one owner:

- Options are valid: `Options.__post_init__` (ValueError before any file is touched).
- The working copy is immutable after `prepare` returns: `prepare` (prose + the fact that
  no other pass takes a writable handle).
- The backbone's text has no U+FFFD and every engine meets it: `engine.build`.
- `node.confidence` is written only by `confidence.apply`: unchanged from the ledger design.
- Output names exist once: `output.py` constants; `PUBLIC_NAMES`/`INTERNAL_NAMES` derive.
- The manifest `v` digest and `document.json` come from the same serialized string: `publish`.
- pdfium in the parent is serialized: `Workers.pdfium`, held by `prepare`, `describe`, and
  (Docling engines) by `max_docs = 1` in `convert_many`, as today.
- A Run never adds processes beyond its `Workers`: `extract_document`, `render_pages` and
  `read_tags` all take `executor=run.workers.pool`.

Validation at the boundary, trust inside (per boundary-discipline): `Options`, `make_provider`,
`check_replaceable` in `convert()`; passes take typed `Run`/`Backbone` and assert nothing.

Interface depth: `convert(pdf, out_dir, **options) -> Summary` hides staging, pools, locks,
OCR, three engines, witnesses, alt text and nine output files behind one call with twelve
keyword options, all of them user-meaningful (none names an internal stage). Internally, each
pass is one function taking the `Run`; the cost is that every pass can see every field of
`Run` (the rationale accepts this below).

What the design deliberately does not do: no pass registry, no `reads`/`writes` declarations
checked at runtime, no dependency solver. The order is six lines in `convert.py` and the
reasons for it are docstrings in `structure.finish` and `prepare`.

### Concurrency

- `PDFIUM_LOCK` moves to `run.py` as a process global and is reachable as `run.workers.pdfium`.
  Holders: `prepare` (ingest's page loop, `needs_ocr`, the post-OCR re-read), `describe`
  (`render_figures`). Page labels no longer need a separate pdfium open. `page_labels()` and
  `page_labels_with_inference()` are deleted from `convert.py`.
- The pool: `convert_many` keeps `_PoolHolder` (replace on `BrokenProcessPool`) and hands
  `holder.get()` as `executor`; `_workers()` wraps it in a `Workers` with `jobs`. `convert`
  alone with `jobs > 1` gets `Workers.private(jobs)`: one spawn for the whole run instead of
  one per stage (extraction, page images, tags each spawned today or would in U4's reader).
  Chunk sizing semantics are unchanged (`extract_document(executor=pool, jobs=jobs)`), which
  is the path the byte-identity test already covers.
- `TagWitness.open(working, executor=run.workers.pool, jobs=run.workers.jobs)`: with a pool,
  `_read_contents` maps on it; without one, `jobs` is 1 under `Workers.serial()` and the
  reader runs in process. It never spawns under `convert_many`.
- OCR runs with no lock held (a subprocess on a temp file; `os.replace` at the end) and before
  any pool task has been submitted for this Run, so no worker can hold the old file open.
- Threads under `convert_many` share nothing mutable but the holder and the lock; each `Run`
  is per thread; `Summary` is frozen.

### Idempotence and failure

`staged` already makes a crash leave the previous output untouched and carries
`alt-text-cache.json`. With `publish_original` the rerun of a document is byte-identical for
`original.pdf` as well (today qpdf rewrote its `/ID`); only the internal `working.pdf` differs.
OCR writes through a temp file and `os.replace`, so a failed runner leaves the normalized copy
and the pages get `ocr-missing`. `confidence.apply` is idempotent (`prior` recorded once).

## Module map

| Module | Knows | Reads from Run | Writes |
|---|---|---|---|
| `run.py` (new) | the option set, the worker/lock contract, timing and progress | – | – |
| `convert.py` | the order of the passes; `Summary`; `convert_many`'s pool sharing | all, by composition | `Summary` |
| `ingest/__init__.py` `prepare` | the source file: repair, decrypt, publish, restriction, OCR, page info and labels | pdf, stage, options, workers | the `Run` itself: `working`, `doc`, `ocr`, source facts |
| `analyze/engine.py` (new) `build` | what each engine needs and yields; the no-U+FFFD invariant | options, working, workers, doc | `root.children`, `Backbone` |
| `analyze/evidence.py` `witness` | what the PDF's structure and other engines say; the title | working, workers, doc, backbone.routing | title attr, title/witness facts, filled attrs and spans |
| `analyze/structure.py` (new) `finish` | the order of the tree post-passes and why | doc, backbone.pages | structure facts, scope/ids, labels, (notes, sections) |
| `analyze/enrich.py` `describe` | figure files and alt text | doc, working, workers, stage | `figures/`, alt facts |
| `analyze/confidence.py`, `review.py` | worth of facts; the queue | doc | `node.confidence`; items |
| `output.py` `publish` | names, digest, what is public, the order files are written | doc, backbone.trace, working, workers, stage, options | every document-derived file |
| `checks/source.py`, `doctor.py` | SRC-* checks; machine probes | – | reports |
| `cli.py` | exit codes and presentation | – | stdout |

Files deleted from `convert.py`: `page_labels`, `_has_real_labels`, `page_labels_with_inference`,
`ENGINES`/`DEVICES` (to `run.py`), `PDFIUM_LOCK` (to `run.py`), `_convert`. Deleted from
`render/html.py`: `review_items` and the `review.json` write; `render_html` keeps writing the
site (index, chunks, toc, manifest, assets) because chunking is the renderer's knowledge.

## Rationale

### Problem

`_convert` is 150 straight lines that own eight unrelated decisions (which file is the working
copy, when to lock pdfium, which engine, where the title comes from, how figures are named,
which files are written, how the summary dict is shaped) and nine wave-1 modules need to be
threaded into it in the right places, after which six wave-2 units each want another line in
it. Constraints: `convert(pdf, out, **kw)` and `convert_many` are called by the CLI, the page checks
corpus and five test files with keyword options; outputs must stay byte-identical for
`jobs=1` vs a shared pool; pdfium must stay under one process-wide lock; `convert_many` must
not grow processes beyond its pool; `render_html`, `layout.py` and `html.py` are in the
point-fix workers' set until wave 2, so wave 1 wiring touches them in one place each.

### Usage and shape

Both above. Load-bearing decisions: (1) the `Run` owns resources and the `Document`, and passes take
the `Run`, so no pass signature grows when a later pass needs the pool or the lock
(per minimize-reader-load: one context object, not eight parameters); (2) the by-products that
are *not* the document (`Backbone`, `Figures`, review items) are threaded explicitly so the
reader sees who needs the engine's lines; (3) the `Document` carries labels and the title, so
the publisher and sidecars derive instead of being handed dicts (per single-source-of-truth);
(4) `publish` is one function, not an `Output` class with a method per file, because a method
per file would be nine pass-throughs to `write_text`; (5) `Summary.facts` is a `Counter` over
the ledger, which is why wave-2 units add no summary code.

### Tradeoffs accepted

- We accept that every pass can read every `Run` field in exchange for stable pass signatures;
  the module map's "reads" column is the contract, enforced by review, not by types.
- We accept `figures/` and `pages/` being written by their producing passes (crops must exist
  before alt text; page images need the pool), not by `publish`, in exchange for `publish`
  staying the single owner of everything *derived from the Document*.
- We accept one `PageInfo.label` field on the model (and a `label` key in `document.json`
  when set) in exchange for deleting two pdfium opens and a labels dict threaded through
  five calls.
- We accept that U21 and U22 each add one line to `structure.finish` (two files, not one)
  because the order of the post-passes is knowledge that must live somewhere, and the
  alternative, a dependency-declaring registry, is the hand-synced-list red flag in a hat.
- We accept that a `Summary` returned as a dataclass changes `DocResult.summary`'s type; the
  only readers are `cli.py` and one test (`results[1].summary["pages"]` → `.pages`).
- We accept re-reading `page_info` for OCR'd pages (a few ms per page under the lock) so the
  hybrid router and `audit` see the working copy's truth, with the history in facts.

### Alternatives considered

- **Keep `_convert` and insert the wave-1 calls in place** (the plan's U18 as written). Exposes
  nothing new to callers but leaves the order, the lock discipline, the file names and the
  summary shape in one 200-line function that U20, U21, U22 and U33 then edit concurrently;
  rejected because the brief's merge-conflict cost is the thing being designed away.
- **A pass registry: `PASSES = [prepare, build, …]` with `needs`/`provides` sets and a test
  that the sequence is consistent.** Hides nothing a six-line sequence doesn't, adds a second
  place that lists the passes (the registry and the modules), and invites "add a pass" as the
  answer to every change (temporal decomposition). Rejected.
- **An `Output` class with a method per artifact (`out.document(doc)`, `out.review(items)`…).**
  Larger surface, each method a forwarder to `write_text`/`write_page_layouts`; the depth is
  in `staged` and the names, which `output.py` already has. Rejected for one `publish`.
- **Passes as pure `(Document, …) -> Document` functions, Run threaded as a second argument.**
  Cleaner on paper; in practice every pass needs the working path, the pool and the lock, so
  the signatures converge on `(run, doc, backbone, …)` while `doc` is already per run. Rejected
  for `Run.doc`, with the non-document by-products still threaded explicitly.

### Open questions and risks

- Should `prepare` re-read `page_info` after OCR (this sketch) or should `PageKind.SCANNED`
  stay as the record and hybrid routing learn to read `ocr-page` facts? The former keeps every
  consumer of `kind` honest; the latter keeps ingest cheaper. Sketch assumes the former.
- `Options.device` defaults to `"auto"` per the plan while U14 is on hold: is `"auto"` acceptable
  for `docling_layout.make_converter` today (pass-through to Docling's `AcceleratorDevice.AUTO`),
  or should the default stay `"cuda"` until U14 lands?
- The `title` fact (weight 0, no severity) is new in `confidence.CODES`; fine to add in U18c,
  or should the origin live in `TitleChoice` only and `Summary` carry it from the Run? Sketch
  adds the fact so the inspector and the sidecar can show why the title was chosen.
- Risk: `test_a_failed_conversion_keeps_the_previous_output` monkeypatches
  `reflow.convert.analyze`; after U18a it patches `reflow.analyze.engine.analyze`.
- Risk: page images could run on the pool concurrently with layout once the Run owns the
  pool (submit in `prepare`, join in `publish`); left out of U18 to keep the byte-identity
  story simple. Worth a follow-up issue after U18 merges.
- Depends on open questions in #72: Q1 restricted (`restricted_action` with
  `REFUSE_RESTRICTED`; exit 3), Q2 OCR tools (`make_runner("auto")` returns None when missing
  and `Summary.ocr["runner"] == "unavailable"` is printed; `doctor` probes them), Q3 Docling
  OCR (a `Runner` slot, no code), Q4 remote alt text and device auto (`Options.device` default,
  `alt_text="claude"` accepted only via `make_provider`), Q5 srcset (`Options.page_widths`
  reserved; `publish` passes it), Q7 scan fixture (tests only). Q6 does not touch this design.

### Next implementation step

U18a: create `run.py`, move today's `_convert` body into `prepare`/`build`/`describe`/`publish`
with no behaviour change, make the fast suite and page checks `-k "fw9 or resnet"` pass identically,
then merge so U18b–e and U13 can start in parallel.

## Red-flag screen

- Shallow module: `convert` is one call hiding staging, pools, locks, OCR, engines, witnesses,
  alt text and nine files. `publish` is one function. `Run.step` replaces sixteen lines of
  timer boilerplate. Pass.
- Information leakage: output names in `output.py` only; option validation in `Options` only;
  the digest computed once; labels on the page. The `Run` shape is visible to six passes, which
  is accepted and documented. Pass with one noted exposure.
- Temporal decomposition: the six passes are named for what they own (the source, the engine,
  the witnesses, the tree's structure, the figures, the files), not for when they run; the
  order in `convert.py` falls out of data dependence stated in docstrings. Pass.
- Pass-through: no pass forwards its arguments unchanged; `engine.build` dispatches and adds
  the text invariant; `describe` crops then enriches; `witness` reads bookmarks, chooses, fuses.
  `_workers` adapts an executor to a `Workers`. Pass.
- Split ownership: `working.pdf` written by `prepare` only; `review.json` by `publish` only
  (moved out of `render_html`); confidence by `apply`; labels by ingest then `finish` (two
  writers of one field, in sequence, because inference needs the engine's lines — accepted
  and stated in `finish`'s docstring).
- Two ways to do one task: `convert(**options)` is the one entry; the CLI builds no `Options`
  itself. `render_html` still takes a `labels` dict rather than reading pages, which is one
  shape for one caller (it is on the point-fix set; U21 may switch it). Pass.
- Importable internals: `_convert`, `_PoolHolder`, `_workers` are private; `PDFIUM_LOCK` is
  public in `run.py` because `ocr.needs_ocr`'s caller contract names it. Pass.
- Hand-synced list: `PUBLIC_NAMES`/`INTERNAL_NAMES` derive from the name constants; the summary
  derives from the ledger; the CLI help strings for `--engine`/`--device`/`--ocr` are built
  from `run.ENGINES`/`DEVICES`/`OCR_MODES`. Pass.

## Units for implementation

Branch from `feat/table-evidence`; each unit in its own worktree; merge `--no-ff` in the order
below where dependencies require. Fast suite: `.venv/bin/python -m pytest -o pythonpath=src -q`.

### U18a — the spine: `run.py`, passes by mechanical move, `Summary`

- **Model:** sonnet. **Depends on:** nothing. Runs first and alone.
- **Files:** `src/reflow/run.py` (new), `src/reflow/convert.py` (rewrite), `src/reflow/analyze/
  engine.py` (new), `src/reflow/analyze/structure.py` (new, today's `flag_structure` call +
  label inference + `ensure_unique_ids`), `src/reflow/ingest/__init__.py` (`prepare`, today's
  behaviour: `original.pdf` is still the working copy until U18b), `src/reflow/analyze/
  enrich.py` (`describe`), `src/reflow/output.py` (`publish`, names as constants),
  `src/reflow/render/html.py` (delete `review_items` and the `review.json` write; `render_html`
  returns the four `SiteStats` numbers), `src/reflow/model.py` (`Document.flow`, `PageInfo.label`),
  `src/reflow/cli.py` (read `Summary` attributes; no new flags), `tests/test_convert.py`
  (monkeypatch target; `Summary` type), `tests/test_parallel.py` (`.summary.pages`).
- **Done when:** fast suite passes; page checks `-k "fw9 or resnet or p17"` output identical to
  before except `review.json` ordering if `items` differs from `review_items` (it should not:
  same function); `grep -n "perf_counter" src/reflow/convert.py` finds nothing;
  `wc -l src/reflow/convert.py` under 200.

### U18b — source: original/working split, restriction, OCR, labels at ingest

- **Model:** sonnet (lock discipline). **Depends on:** U18a.
- **Files:** `src/reflow/ingest/__init__.py` (`prepare` body, `ingest` reads labels),
  `src/reflow/run.py` (`Options.ocr`, `allow_restricted` already declared; nothing else),
  `src/reflow/cli.py` (`--ocr`, `--allow-restricted`, `PermissionError` → exit 3, the OCR
  summary line; `convert-many` gets `--ocr`), `tests/test_convert.py`, `tests/test_cli.py`,
  `tests/test_ingest.py`.
- **Done when:** the plan's U18 tests pass (`working.pdf` + byte-identical `original.pdf`,
  `ocr-missing` page item and `ocr-doc` doc item with runner `none`, `PermissionError` leaves
  no output, `allow_restricted=True` flags); `reflow convert samples/scan.pdf -o /tmp/scan`
  prints a red `6 image-only pages without text`; `grep -rn "page_labels" src/` is empty.

### U18c — witness: title from evidence, bookmarks, `read_tags(executor=)`

- **Model:** haiku. **Depends on:** U18a.
- **Files:** `src/reflow/analyze/evidence.py` (`witness`), `src/reflow/extract/tags.py`
  (`executor` parameter in `read_tags`/`_read_contents`, `TagWitness.open(pdf, *, executor,
  jobs)`), `src/reflow/analyze/confidence.py` (one `"title"` code, weight 0), `tests/
  test_title.py` or `tests/test_evidence.py` (the pass: title attr set, facts appended, bookmark
  passed only when on page 1), `tests/test_tags.py` (a `ThreadPoolExecutor` stands in for the
  pool: no process is spawned).
- **Done when:** `reflow convert samples/fw9.pdf` prints `Title: Form W-9 (from meta)`;
  `layout.choose_title` has no caller in `src/` except itself (deleted in U40); fast suite passes.

### U18d — structure: row headers, label inference, ids

- **Model:** haiku. **Depends on:** U18a (U18b for real labels; works with `""` before it).
- **Files:** `src/reflow/analyze/structure.py`, `tests/test_row_headers.py` (an end-to-end
  assertion through `convert`), `tests/test_page_numbers.py` (inference now fills
  `PageInfo.label`).
- **Done when:** fw9's `document.json` pages carry labels; resnet Table 1 first-column cells
  have `attrs.scope == "row"` after a conversion; fast suite passes.

### U18e — publish: sidecars, digest, review from the ledger, `Summary.facts`

- **Model:** haiku. **Depends on:** U18a.
- **Files:** `src/reflow/output.py` (`publish` body: sidecars, digest into `make_manifest(
  version=)`, trace), `src/reflow/convert.py` (`Summary.of` only), `src/reflow/cli.py` (the
  `N errors, M warnings on K pages` and `Title:` lines), `tests/test_output.py`,
  `tests/test_sidecars.py` (end to end), `tests/test_cli.py`.
- **Done when:** `layout/0001.json` exists after a conversion; `manifest.json["v"]` equals
  `sha256(document.json bytes)[:12]`; `review.json` equals `review.items` on the reloaded
  `document.json`; fast suite passes.

### U13 — `reflow audit` and `reflow doctor`

- **Model:** haiku. **Depends on:** nothing (parallel with U18a; touches a different region of
  `cli.py`: two new commands at the end of the file).
- **Files:** `src/reflow/checks/source.py`, `src/reflow/checks/doctor.py`, `src/reflow/cli.py`
  (two commands), `tests/test_checks.py`, `tests/test_cli.py` (additions).
- **Done when:** the plan's U13 acceptance: `reflow audit samples/scan.pdf` exits 1 naming 6
  pages; `reflow doctor` prints every probe and never raises when an import fails.

### Wave 2, re-cut against this shape (owners as in the plan unless noted)

| Unit | Files it touches now | Notes |
|---|---|---|
| U20 fuse | `analyze/evidence.py`, `analyze/hybrid.py`, tests | `convert.py` not touched; `witness` already has bookmarks and the pool |
| U21 sections | `analyze/sections.py`, `model.py` (`flow` already exists: extend only if needed), `render/html.py`, `render/sidecars.py`, `analyze/structure.py` (one line), web files | after U22 in `finish` |
| U22 notes | `analyze/notes.py`, `render/html.py`, `analyze/structure.py` (one line), page checks | needs `backbone.pages`; skipped for `--engine docling` |
| U23 spans | `render/html.py`, page checks | unchanged |
| U24 calibration | `confidence.py`, `evidence.py` constants, page check | unchanged |
| U25 lang | `render/language.py`, `render/html.py`, `viewer.css` | unchanged |
| U27–U30 | as planned | unchanged |
| U31 web | as planned; `audit.json` from `reflow audit --json` | unchanged |
| U33 srcset | `render/pages.py`, `run.py` (`Options.page_widths` already declared: remove the TODO), `output.publish` (pass widths), `cli.py` (`--page-widths`), web | `convert.py` not touched |
| U35 scorecard | as planned; `Summary.facts` gives review items per 100 pages for free | |
| U36 tables | as planned | |

Dependencies between the U18 parts: U18a first; U18b–e and U13 in parallel (disjoint files
except `cli.py`, where each adds its own flags/lines; rebase in merge order b, c, d, e, 13).
Wave 2 starts after all five merge.
