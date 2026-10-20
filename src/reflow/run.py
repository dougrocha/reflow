"""What one conversion runs with: the options, the workers and the lock, the run itself.

`convert` builds a frozen `Run` and hands it to the passes (ingest.prepare, analyze.engine.build,
analyze.evidence.witness, analyze.structure.finish, analyze.enrich.describe, analyze.review.queue,
output.publish). A pass reads any field; the only thing it may change is `run.doc` (each pass's
fields are listed in docs/handoff/design/next/design.md) and `run.seconds`, through `step`.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterator
from concurrent.futures import Executor
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

from reflow.extract.parallel import CHUNK_PAGES, make_pool
from reflow.ingest.ocr import OCR_MODES, OcrResult
from reflow.model import Document
from reflow.render.pages import LARGE_WIDTH_MAX_PAGES, PAGE_WIDTHS

# on_progress(stage, done, total); total is None when unknown.
type Progress = Callable[[str, int, int | None], None]
# tick(k) inside a step: k more units done since the last tick (chunks, pages, figures).
type Tick = Callable[[int], None]

# pdfium keeps process-wide state. convert_many runs documents on threads of one process, so
# every pdfium call in this process (ingest, figure crops, later needs_ocr) holds this lock.
# Pool workers are other processes and need no lock. One lock per process: Workers carries a
# reference to it, never a copy, and reflow.convert re-exports the same object.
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
    alt_text: str = "none"
    assist: str = "none"
    ocr: str = "auto"                  # ingest.ocr.OCR_MODES; prepare acts on it from U18b
    allow_restricted: bool = False     # prepare acts on it from U18b
    chunk_pages: int | None = CHUNK_PAGES
    page_widths: tuple[int, ...] = PAGE_WIDTHS   # srcset candidates; the first keeps the plain name
    srcset_max_pages: int | None = LARGE_WIDTH_MAX_PAGES   # longer documents get the first only; None/0: no limit

    def __post_init__(self) -> None:
        if self.alt_text not in ("none", "local"):
            raise ValueError(f"unknown alt-text provider: {self.alt_text!r} (use none or local)")
        if self.assist not in ("none", "local"):
            raise ValueError(f"unknown assist provider: {self.assist!r} (use none or local)")
        if self.engine not in ENGINES:
            raise ValueError(f"unknown engine: {self.engine!r} (use {', '.join(ENGINES)})")
        if self.device not in DEVICES:
            raise ValueError(f"unknown device: {self.device!r} (use {', '.join(DEVICES)})")
        if self.ocr not in OCR_MODES:
            raise ValueError(f"unknown OCR mode: {self.ocr!r} (use {', '.join(OCR_MODES)})")
        widths = tuple(self.page_widths)
        if not widths or list(widths) != sorted(set(widths)) or min(widths) <= 0:
            raise ValueError(f"page widths must be distinct, ascending and positive: {widths!r}")
        object.__setattr__(self, "page_widths", widths)


@dataclass(frozen=True)
class Workers:
    """The process pool a conversion submits page work to, and the pdfium lock.
    `pool` None: every stage runs in this process. `jobs` sizes chunks; 1 when there is no pool.
    Every stage that fans out (extract_document, render_pages, later read_tags) takes
    `executor=workers.pool, jobs=workers.jobs`, so a Run never adds processes beyond its pool."""
    pool: Executor | None
    jobs: int
    pdfium: threading.RLock = field(default=PDFIUM_LOCK)

    @classmethod
    def serial(cls) -> Workers:
        return cls(pool=None, jobs=1)


@contextmanager
def workers_for(executor: Executor | None, jobs: int) -> Iterator[Workers]:
    """The shared pool as Workers when given (convert_many); else one private spawn pool of
    `jobs` workers for the whole run when jobs > 1 (one pool, not one per stage); else serial.
    A private pool is shut down on exit."""
    if executor is not None:
        yield Workers(pool=executor, jobs=max(1, jobs))
        return
    if jobs <= 1:
        yield Workers.serial()
        return
    pool = make_pool(jobs)
    try:
        yield Workers(pool=pool, jobs=jobs)
    finally:
        pool.shutdown(wait=True, cancel_futures=True)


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
    def step(self, name: str, label: str | None = None, total: int | None = None
             ) -> Iterator[Tick]:
        """Time a stage into seconds[name]. The body gets tick(k), which adds k to the stage's
        done count and reports progress(label, done, total). A labelled stage with no `total`
        (an indeterminate one) is announced at 0 before the body runs; a counted stage speaks
        at its first tick; a stage with no label reports nothing."""
        stage = label or name
        done = 0

        def tick(k: int) -> None:
            nonlocal done
            done += k
            self.progress(stage, done, total)

        if label is not None and total is None:
            self.progress(stage, 0, total)
        start = time.monotonic()
        try:
            yield tick
        finally:
            self.seconds[name] = round(time.monotonic() - start, 2)
