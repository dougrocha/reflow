"""The conversion pipeline: PDF → accessible HTML output directory. `convert` checks the
options, builds a frozen Run (reflow.run) and hands it to the passes, each named for what it
owns; the Document and its fact ledger are all they change, and `Summary` is derived at the end."""

from __future__ import annotations

import multiprocessing
import os
import pickle
import threading
from collections import Counter
from collections.abc import Callable, Sequence
from concurrent.futures import FIRST_COMPLETED, Executor, ThreadPoolExecutor, as_completed, wait
from concurrent.futures.process import BrokenProcessPool, ProcessPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from reflow import budget, output
from reflow.analyze import (
    assist,
    engine,
    enrich,
    evidence,
    label_assist,
    order_evidence,
    page_integrity,
    page_vision,
    prefetch,
    review,
    structure,
    structure_assist,
    text_evidence,
)
from reflow.analyze.enrich import Described, make_provider
from reflow.extract.parallel import make_pool
from reflow.ingest.ocr import OcrResult
from reflow.ingest.prepare import prepare
from reflow.model import Role
from reflow.run import DEVICES, ENGINES, PDFIUM_LOCK, Options, Progress, Run, workers_for

__all__ = ["DEVICES", "ENGINES", "PDFIUM_LOCK", "DocResult", "Summary", "convert",
           "convert_many", "default_jobs"]


def default_jobs() -> int:
    """Worker processes when the caller doesn't say: CPU count minus 2, at least 1."""
    return max(1, (os.cpu_count() or 1) - 2)


def convert(pdf: Path, out_dir: Path, *, jobs: int = 1, executor: Executor | None = None,
            on_progress: Progress | None = None,
            label_provider: label_assist.LabelProvider | None = None,
            page_vision_provider: page_vision.PageProvider | None = None, **options) -> Summary:
    """Convert `pdf` into `out_dir`; returns what was produced.

    `options` are the fields of reflow.run.Options. `jobs` > 1 runs the page work (text,
    tables, page images) in that many worker processes, with the same output as jobs=1; with
    `executor` (a process pool, see convert_many) that pool is used and `jobs` is its size.
    The output is built beside `out_dir` and replaces it only once the conversion succeeds
    (reflow.output.staged). Raises ValueError (bad option, foreign files in out_dir),
    ProviderUnavailable, pikepdf.PasswordError / PdfError. Nothing is written before the checks.
    `label_provider` replaces the provider (`assist_provider`) of `assist_labels`, `assist_structure` and `assist_scan_fields` (tests).
    `page_vision_provider` replaces the local Ollama model of `assist_page_vision` (tests)."""
    opts = Options(**options)                       # ValueError before any work
    # Two jobs, two providers: transcription (assist, local only) and figure description
    # (alt_text). When both are local they are one LocalProvider, one copy of the model.
    transcriber = make_provider("local", device=opts.device) if opts.assist == "local" else None
    model = {"model": opts.alt_text_model} if opts.alt_text_model else {}
    if opts.alt_text == "local" and transcriber is not None and not model:
        alt_provider = transcriber
    elif opts.alt_text == "local":
        alt_provider = make_provider("local", device=opts.device, **model)
    else:
        alt_provider = make_provider(opts.alt_text, **model)
    output.check_replaceable(out_dir)

    def ask_provider():
        return label_provider or label_assist.make_provider(opts.assist_provider,
                                                            opts.assist_model_id)

    with output.staged(out_dir) as stage, workers_for(executor, jobs) as workers:
        run = prepare(pdf, stage, opts, workers, progress=on_progress)
        try:
            # root.children; lines, tables, trace, routing. The scan-field pass asks the model.
            backbone = engine.build(run, ask_provider() if opts.assist_scan_fields else None)
            # Every pass below runs in a timed step, so the stage seconds add up to the run (#183).
            with run.step("ocr_marks"):     # OCR word grades onto the tree, before the title (#83)
                text_evidence.flag_ocr_marks(
                    run.doc, text_evidence.ocr_evidence(run, backbone.pages))
            with run.step("prefetch"):
                output.start_page_images(run)       # on the pool, while the serial passes run
                prefetch.finish(run)                # the pages the evidence reads, parsed on the pool
            with run.step("evidence"):
                evidence.witness(run, backbone)     # the title (U20: witnesses → facts and fills)
            with run.step("order"):                 # tag-tree or Docling order disagrees (#58)
                order_evidence.apply(
                    run, docling=backbone.routing.docling if backbone.routing else ())
            with run.step("structure"):
                structure.finish(run, backbone)     # structure facts, row headers, labels, ids
            if opts.assist_structure:                   # opt-in, remote: heading, label or value
                structure_assist.run_pass(run, ask_provider())
            detected = bool(run.doc.meta.get("scan_fields", {}).get("injected"))
            if opts.assist_labels or (opts.assist_scan_fields and detected):
                # opt-in, remote: which caption labels a field; for --assist-scan-fields alone,
                # only the fields it found on scanned pages
                label_assist.run_pass(run, ask_provider(), only_detected=not opts.assist_labels)
            if opts.assist_page_vision:                 # opt-in, local: proposals; applies only the accepted
                run.cache["page_vision"] = page_vision.run_pass(
                    run, page_vision_provider or page_vision.make_provider(
                        opts.assist_page_vision_model))
            with run.step("scan_noisy"):
                page_integrity.flag_scan_noisy(run.doc, backbone.pages)   # assist sends these whole
            if transcriber is not None:
                assist.transcribe(run, transcriber)
                if transcriber is not alt_provider:   # its model and GPU lease go before alt text
                    _close(transcriber)
            figures = enrich.describe(run, alt_provider)   # figure crops + alt text
            _close(alt_provider)
            with run.step("empty_pages"), run.workers.pdfium:
                page_integrity.flag_empty(run.doc, run.working)
            with run.step("review"):
                items = review.queue(run.doc)       # confidence.apply, then the review items
            site = output.publish(run, backbone, figures.files, items)   # every derived file
        finally:                                        # a failed run leaves nothing writing into the stage
            _close(transcriber)
            _close(alt_provider)
            if (images := run.cache.pop("page_images", None)) is not None:
                images.cancel()
            prefetch.abandon(run)
    return Summary.of(run, backbone, figures, items, site)


def _close(provider) -> None:
    """Unload a local model and give back its GPU lease (enrich.LocalProvider.close); idempotent."""
    if (close := getattr(provider, "close", None)) is not None:
        close()


def device_report(opts: Options) -> dict:
    if not opts.uses_model:
        return {}
    notes = []
    if opts.device_requested == "auto" and opts.device == "cpu":
        notes.append("no GPU found (auto); ran on the CPU")
    if opts.device == "cpu" and "local" in (opts.alt_text, opts.assist):
        notes.append("the local vision model on the CPU is slow (minutes per figure) and needs "
                     "about 17 GB of memory; use a GPU for long documents")
    return {"device": opts.device, "device_notes": notes}


@dataclass(frozen=True)
class Summary:
    """What a conversion produced, for the CLI and DocResult. Every field is computed from the
    Document, its ledger or the publisher's measurements; nothing is carried by hand."""
    title: str                     # root.attrs["title"]
    title_origin: str; title_suspect: bool   # "meta"/"heading"/"filename" (U18c: the "title" fact); a title-suspect fact
    engine: str; pages: int; figures: int; tables: int   # FIGURE nodes with a bbox; TABLE nodes
    chunks: int; headings: int; index_bytes: int; largest_chunk_bytes: int   # SiteStats
    review: dict[str, int]         # review.summary(items): errors, warnings, pages
    facts: dict[str, int]          # count per fact code over the document, pages and nodes
    ocr: OcrResult                 # runner, attempted, done, failed
    ocr_missing: int               # facts.get("ocr-missing", 0)
    docling_pages: dict[int, list[str]]
    alt_text: dict[str, int | str]  # provider, described, cached, decorative, failed
    alt_text_errors: list[str]
    assist: dict[str, int | str] = field(default_factory=dict)
    label_assist: dict[str, int | str] = field(default_factory=dict)   # meta["label_assist"]
    structure_assist: dict[str, int | str] = field(default_factory=dict)   # meta["structure_assist"]
    scan_fields: dict[str, int | str] = field(default_factory=dict)   # meta["scan_fields"]
    page_vision: dict[str, int] = field(default_factory=dict)   # page_vision.run_pass's counts
    seconds: dict[str, float] = field(default_factory=dict)
    gpu_wait: dict[str, float] = field(default_factory=dict)   # of seconds, waiting for the GPU lease
    device: str = ""               # the device models ran on; "" when no model ran
    device_notes: list[str] = field(default_factory=list)   # fallbacks and slow-on-CPU warnings
    srcset_cutoff: int | None = None   # the page limit that dropped the large page image width, if it did
    base_width: int = 800              # the page image width written when the large one is dropped

    @classmethod
    def of(cls, run: Run, backbone: engine.Backbone, figures: Described,
           items: list[review.ReviewItem], site: output.SiteStats) -> Summary:
        """The one place that knows each field's origin."""
        doc = run.doc
        facts = Counter(f.code for f in doc.root.facts)
        facts.update(f.code for p in doc.pages for f in p.facts)
        facts.update(f.code for n in doc.root.walk() if n is not doc.root for f in n.facts)
        title = doc.root.attrs["title"]
        title_fact = next((f for f in doc.root.facts if f.code == "title"), None)
        if title_fact is not None:
            origin = str(title_fact.data.get("origin", "meta"))
        else:
            origin = ("meta" if title == doc.meta.get("title") else
                      "filename" if title == run.pdf.stem else "heading")
        nodes = [n for n in doc.root.walk() if n is not doc.root]
        return cls(
            title=title, title_origin=origin, title_suspect=facts["title-suspect"] > 0,
            engine=run.options.engine, pages=len(doc.pages),
            figures=sum(1 for n in nodes if n.role == Role.FIGURE and n.bbox),
            tables=sum(1 for n in nodes if n.role == Role.TABLE),
            chunks=site.chunks, headings=site.headings, index_bytes=site.index_bytes,
            largest_chunk_bytes=site.largest_chunk_bytes,
            review=review.summary(items), facts=dict(facts), ocr=run.ocr,
            ocr_missing=facts["ocr-missing"],
            docling_pages=dict(backbone.routing.hard) if backbone.routing else {},
            alt_text={"provider": figures.provider, **figures.stats},
            alt_text_errors=list(figures.errors), assist=dict(doc.meta.get("ai_assist", {})),
            label_assist=dict(doc.meta.get("label_assist", {})),
            structure_assist=dict(doc.meta.get("structure_assist", {})),
            scan_fields=dict(doc.meta.get("scan_fields", {})),
            page_vision=dict(run.cache.get("page_vision", {})),
            seconds=dict(run.seconds), gpu_wait=dict(run.gpu_wait),
            srcset_cutoff=(run.options.srcset_max_pages
                           if run.options.page_images
                           and len(output.page_widths(run, len(doc.pages))) < len(run.options.page_widths)
                           else None),
            base_width=run.options.page_widths[0], **device_report(run.options))


class _PoolHolder:
    """The one shared process pool, replaced if a worker crash breaks it."""

    def __init__(self, jobs: int) -> None:
        self._jobs = jobs
        self._lock = threading.Lock()
        self._pool: ProcessPoolExecutor | None = make_pool(jobs)
        self._retired: list[ProcessPoolExecutor] = []

    def get(self) -> ProcessPoolExecutor:
        with self._lock:
            if self._pool is None:
                self._pool = make_pool(self._jobs)
            return self._pool

    def replace(self, broken: Executor | None) -> None:
        with self._lock:
            if self._pool is broken:  # another document may have replaced it already
                self._retired.append(self._pool)
                self._pool = None

    def close(self) -> None:
        with self._lock:
            for pool in [self._pool, *self._retired]:
                if pool is not None:
                    pool.shutdown(wait=True, cancel_futures=True)


@dataclass
class DocResult:
    """The outcome of one document in convert_many: `summary` on success, else `error`."""
    pdf: Path
    out_dir: Path
    summary: Summary | None = None
    error: BaseException | None = None

    @property
    def ok(self) -> bool:
        return self.error is None


def _convert_in_process(pdf: Path, out_dir: Path, jobs: int, options: dict) -> DocResult:
    """One document of convert_many(isolate=True), run in its own worker process."""
    try:
        return DocResult(pdf, out_dir, summary=convert(pdf, out_dir, jobs=jobs, **options))
    except Exception as e:  # noqa: BLE001 - reported per document
        try:
            pickle.dumps(e)
        except Exception:  # noqa: BLE001 - an exception that cannot cross the process boundary
            e = RuntimeError(f"{type(e).__name__}: {e}")
        return DocResult(pdf, out_dir, error=e)


def _convert_many_isolated(docs: Sequence[tuple[Path, Path]], *, jobs: int, max_docs: int,
                           big_pages: int, lease: budget.Lease | None, on_start, on_done,
                           options: dict) -> list[DocResult]:
    """convert_many with every document in its own process. The serial steps (layout, review,
    publishing) are plain Python, so documents on threads of one process take turns on the GIL;
    separate processes run them side by side. A document of more than `big_pages` pages also
    gets `jobs` page workers of its own; shorter ones convert serially in their process.

    With a `lease` (reflow.budget), a document starts only with a slot for its process, and its
    page workers only with slots of their own; with none free, a lone document still runs, so the
    run never waits on another's. Its slots go back when it ends. The output is the same."""
    import pikepdf

    def pages(pdf: Path) -> int:
        try:
            with pikepdf.open(pdf) as doc:
                return len(doc.pages)
        except Exception:  # noqa: BLE001 - convert reports the real error
            return 0

    results: list[DocResult | None] = [None] * len(docs)
    waiting = list(range(len(docs)))
    running: dict = {}   # future -> (document, slots it holds)
    with ProcessPoolExecutor(max_workers=max(1, max_docs),
                             mp_context=multiprocessing.get_context("spawn")) as pool:
        while waiting or running:
            while waiting and len(running) < max(1, max_docs):
                slots = lease.take(1) if lease else 1
                if not slots and running:
                    break
                i = waiting.pop(0)
                pdf, out_dir = docs[i]
                page_jobs = 1
                if pages(pdf) > big_pages:
                    page_jobs = lease.pool(jobs) if lease else jobs
                    if lease and page_jobs > 1:
                        slots += page_jobs
                if on_start:
                    on_start(i)
                try:
                    running[pool.submit(_convert_in_process, pdf, out_dir, page_jobs, options)] = \
                        (i, slots)
                except BrokenProcessPool as e:   # a worker crashed: this one fails as it would have
                    if lease:
                        lease.give(slots)
                    results[i] = DocResult(pdf, out_dir, error=e)
                    if on_done:
                        on_done(i, results[i])
            if not running:
                continue
            done, _ = wait(running, timeout=0.25 if waiting else None,
                           return_when=FIRST_COMPLETED)
            for future in done:
                i, slots = running.pop(future)
                if lease:
                    lease.give(slots)
                try:
                    results[i] = future.result()
                except Exception as e:  # noqa: BLE001 - a crashed worker fails the documents on it
                    results[i] = DocResult(docs[i][0], docs[i][1], error=e)
                if on_done:
                    on_done(i, results[i])
    return results  # type: ignore[return-value]


def convert_many(docs: Sequence[tuple[Path, Path]], *, jobs: int, max_docs: int = 2,
                 isolate: bool = False, big_pages: int = 100, lease: budget.Lease | None = None,
                 on_start: Callable[[int], None] | None = None,
                 on_done: Callable[[int, DocResult], None] | None = None,
                 on_progress: Callable[[int, str, int, int | None], None] | None = None,
                 **options) -> list[DocResult]:
    """Convert several (pdf, out_dir) pairs, up to `max_docs` at a time, on ONE process pool.

    The pool has `jobs` worker processes (spawn); every running document submits its page
    chunks and page images to it, so the process count stays at about `jobs` however many
    documents run. Each document runs `convert` in a thread of this process (the serial steps
    are plain Python and share the GIL; the pool is what scales); pdfium in this process is
    guarded by PDFIUM_LOCK. `options` are the keyword options of `convert`. One document
    failing never stops the others: it comes back as a DocResult with `error`. Results are in
    input order and each output is byte-identical to `convert(..., jobs=1)` (except
    working.pdf, which qpdf rewrites with a fresh /ID). `on_start(i)` / `on_done(i, result)` /
    `on_progress(i, stage, done, total)` are called from the document threads.

    `isolate=True` instead gives every document a process of its own, `max_docs` at a time
    (documents over `big_pages` pages also get `jobs` page workers; no shared pool, and
    `on_progress` is not called). Output is the same. With a `lease` (reflow.budget) the
    documents and their page workers start only within it."""
    if isolate and options.get("engine", "heuristic") == "heuristic" \
            and options.get("alt_text", "none") == "none":
        return _convert_many_isolated(docs, jobs=jobs, max_docs=max_docs, big_pages=big_pages,
                                      lease=lease, on_start=on_start, on_done=on_done, options=options)
    results: list[DocResult | None] = [None] * len(docs)
    if options.get("engine", "heuristic") != "heuristic" or options.get("alt_text", "none") != "none":
        max_docs = 1  # models in the parent (GPU memory, pdfium) are not made for two at once
    holder = _PoolHolder(jobs) if jobs > 1 else None

    def run(i: int) -> None:
        pdf, out_dir = docs[i]
        if on_start:
            on_start(i)
        pool = holder.get() if holder else None
        try:
            progress = (lambda *a: on_progress(i, *a)) if on_progress else None
            summary = convert(pdf, out_dir, jobs=jobs, executor=pool, on_progress=progress,
                              **options)
            result = DocResult(pdf, out_dir, summary=summary)
        except Exception as e:  # noqa: BLE001 - reported per document
            if isinstance(e, BrokenProcessPool) and holder:
                # A worker died (crash, out of memory). The pool is unusable for everyone who
                # was on it; the documents that start later get a fresh one.
                holder.replace(pool)
                e = BrokenProcessPool(f"a worker process crashed while converting {pdf.name}: {e}")
            result = DocResult(pdf, out_dir, error=e)
        results[i] = result
        if on_done:
            on_done(i, result)

    if holder is None:
        for i in range(len(docs)):
            run(i)
    else:
        try:
            with ThreadPoolExecutor(max_workers=max(1, max_docs)) as threads:
                for f in [threads.submit(run, i) for i in range(len(docs))]:
                    f.result()
        finally:
            holder.close()
    return results  # type: ignore[return-value]
