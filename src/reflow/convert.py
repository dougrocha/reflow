"""The conversion pipeline: PDF → accessible HTML output directory."""

from __future__ import annotations

import json
import os
import threading
import time
from collections.abc import Callable, Sequence
from concurrent.futures import Executor, ThreadPoolExecutor
from concurrent.futures.process import BrokenProcessPool, ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import pypdfium2 as pdfium

from reflow.analyze.enrich import Provider, enrich_figures, make_provider
from reflow.analyze.layout import analyze, choose_title, collect_page_number_candidates
from reflow.analyze.page_numbers import infer_printed_labels
from reflow.analyze.table_evidence import flag_structure
from reflow.extract.parallel import CHUNK_PAGES, extract_document, make_pool
from reflow.ingest import ingest, normalize
from reflow.leaders import normalize_document
from reflow.model import Role
from reflow.output import check_replaceable, staged
from reflow.render.html import render_html
from reflow.render.pages import render_figures, render_pages

# on_progress(stage, done, total); total is None when unknown.
type Progress = Callable[[str, int, int | None], None]

# pdfium is not thread-safe. convert_many runs several documents' serial steps on threads of
# the parent process, so every direct pdfium use in the parent (reading pages, labels, figure
# crops) takes this lock. Page-chunk work in the pool's worker processes needs no lock.
PDFIUM_LOCK = threading.RLock()

ENGINES = ("heuristic", "docling", "hybrid")
DEVICES = ("cuda", "cpu", "auto", "mps")


def default_jobs() -> int:
    """Worker processes when the caller doesn't say: CPU count minus 2, at least 1."""
    return max(1, (os.cpu_count() or 1) - 2)


def page_labels(pdf: Path) -> dict[int, str]:
    """Printed page labels ("iv", "10") by 1-based page index."""
    doc = pdfium.PdfDocument(pdf)
    try:
        return {i + 1: doc.get_page_label(i) or str(i + 1) for i in range(len(doc))}
    finally:
        doc.close()


def _has_real_labels(labels: dict[int, str], page_count: int) -> bool:
    """Check if a PDF has real page labels (not just default 1, 2, 3, ...)."""
    if not labels:
        return False
    # Check if any label differs from the default page number string.
    for i in range(1, page_count + 1):
        label = labels.get(i, str(i))
        if label != str(i):
            return True
    return False


def page_labels_with_inference(pdf: Path, pages: list | None = None) -> dict[int, str]:
    """Get page labels, inferring from printed page numbers if needed.

    Args:
        pdf: Path to the PDF file.
        pages: List of extracted PageContent objects (optional). If provided and the PDF
               has no real labels, these are used to infer labels from printed page numbers.

    Returns:
        Dictionary mapping 1-based page number to label string.
    """
    labels = page_labels(pdf)
    doc = pdfium.PdfDocument(pdf)
    try:
        page_count = len(doc)
    finally:
        doc.close()

    if _has_real_labels(labels, page_count):
        return labels

    # Try to infer labels from printed page numbers.
    if pages is None:
        return labels

    candidates = collect_page_number_candidates(pages)
    if not candidates:
        return labels

    inferred = infer_printed_labels(candidates, page_count)
    if not inferred:
        return labels

    # Merge inferred labels with original labels (prefer inferred).
    result = labels.copy()
    result.update(inferred)
    return result


def convert(pdf: Path, out_dir: Path, *, password: str = "", page_images: bool = True,
            engine: str = "heuristic", device: str = "cuda", alt_text: str = "none", jobs: int = 1,
            chunk_pages: int = CHUNK_PAGES, executor: Executor | None = None,
            on_progress: Progress | None = None) -> dict:
    """Convert `pdf` into `out_dir`. Returns a summary of what was produced.

    `engine` is "heuristic" (pypdfium2 + pdfplumber tables) or "docling" (ML models,
    needs the docling extra; `device` is "cuda", "cpu" or "auto").
    `alt_text` is "none" (default: figures without alt text are listed in review.json)
    or "local" (draft suggestions with an on-device model, for a person to check; see
    reflow.analyze.enrich). Raises ProviderUnavailable before doing any work if the
    provider can't run.

    `jobs` > 1 extracts text and finds ruled tables on chunks of pages in that many worker
    processes (same output as jobs=1); the cross-page steps stay in this process.
    With `executor` (a process pool, see convert_many) the page chunks and page images go to
    that pool instead of one made for this call, and `jobs` is not used.

    The output is built beside `out_dir` and replaces it only once the conversion succeeds
    (see reflow.output): a failure leaves the previous output as it was. Bad options, or an
    `out_dir` holding files a conversion didn't write, raise ValueError before any work."""
    if engine not in ENGINES:
        raise ValueError(f"unknown engine: {engine!r} (use {', '.join(ENGINES)})")
    if device not in DEVICES:
        raise ValueError(f"unknown device: {device!r} (use {', '.join(DEVICES)})")
    provider = make_provider(alt_text)
    check_replaceable(out_dir)
    with staged(out_dir) as stage:
        return _convert(pdf, stage, provider, password=password, page_images=page_images,
                        engine=engine, device=device, jobs=jobs, chunk_pages=chunk_pages,
                        executor=executor, on_progress=on_progress)


def _convert(pdf: Path, out_dir: Path, provider: Provider, *, password: str, page_images: bool,
             engine: str, device: str, jobs: int, chunk_pages: int, executor: Executor | None,
             on_progress: Progress | None) -> dict:
    """`convert` into the empty staging folder `out_dir`, once the options are checked."""
    progress = on_progress or (lambda *_: None)
    routed: dict[int, list[str]] = {}
    timings: dict[str, float] = {}
    pages = None  # Will be set for heuristic and hybrid engines.

    def timed(name: str, start: float) -> None:
        timings[name] = round(time.perf_counter() - start, 2)

    working = out_dir / "original.pdf"

    t = time.perf_counter()
    normalize(pdf, working, password)  # every later stage reads this copy
    with PDFIUM_LOCK:
        doc = ingest(working, password, on_page=lambda d, n: progress("Reading pages", d, n),
                     original=pdf)
    timed("ingest", t)

    def extract_all():
        # Text, drawings and ruled tables, page by page; "extract" covers both stages.
        done = 0

        def pages_done(k: int) -> None:
            nonlocal done
            done += k
            progress("Extracting text and tables", done, len(doc.pages))

        return extract_document(working, len(doc.pages), jobs=jobs, chunk_pages=chunk_pages,
                                 executor=executor, on_pages=pages_done)

    trace: dict = {}  # what the heuristic layout saw, line by line (one file per page)
    if engine == "docling":
        from reflow.analyze.docling_layout import analyze_docling
        t = time.perf_counter()
        progress(f"Docling ({device})", 0, None)
        nodes = analyze_docling(working, device=device)
        timed("docling", t)
        t = time.perf_counter()
    elif engine == "hybrid":
        from reflow.analyze.hybrid import analyze_hybrid
        t = time.perf_counter()
        pages, tables = extract_all()
        timed("extract", t)
        t = time.perf_counter()
        progress(f"Layout + Docling on hard pages ({device})", 0, None)
        nodes, routing = analyze_hybrid(working, pages, tables, doc.pages, device=device)
        routed = routing.hard
        timed("layout", t)
    else:  # heuristic
        t = time.perf_counter()
        pages, tables = extract_all()
        timed("extract", t)

        t = time.perf_counter()
        progress("Analyzing layout", 0, None)
        nodes = analyze(pages, tables, trace=trace)
    title = choose_title(nodes, doc.meta.get("title")) or pdf.stem
    doc.root.children = nodes
    # One cleanup for every engine: no U+FFFD reaches the output text (see reflow.leaders).
    unicode_stats = normalize_document(doc)
    doc.ensure_unique_ids()
    structure_stats = flag_structure(doc.root)
    timed("layout", t)

    t = time.perf_counter()
    figure_nodes = [n for n in doc.root.walk() if n.role == Role.FIGURE and n.bbox]
    names = [(n.page, n.bbox, f"p{n.page:04d}-{i}.webp") for i, n in enumerate(figure_nodes)]
    with PDFIUM_LOCK:
        sizes = render_figures(working, names, out_dir / "figures") if names else {}
    figures = {n.id: (name, *sizes[name]) for n, (_, _, name) in zip(figure_nodes, names)}
    timed("figures", t)

    t = time.perf_counter()
    alt_stats = enrich_figures(
        doc, {node_id: out_dir / "figures" / f[0] for node_id, f in figures.items()},
        provider, cache_path=out_dir / "alt-text-cache.json",
        on_progress=lambda d, n: progress(f"Describing figures ({provider.name})", d, n))
    timed("alt_text", t)
    t = time.perf_counter()
    if page_images:
        done = 0

        def page_done(k: int) -> None:
            nonlocal done
            done += k
            progress("Rendering page images", done, len(doc.pages))

        render_pages(working, out_dir / "pages", len(doc.pages), on_done=page_done,
                     executor=executor, workers=jobs if executor is None and jobs > 1 else None)
    timed("images", t)

    t = time.perf_counter()
    progress("Writing HTML", 0, None)
    with PDFIUM_LOCK:
        labels = page_labels_with_inference(working, pages)
    summary = render_html(doc, title, out_dir, figures=figures, labels=labels,
                          has_page_images=page_images)
    (out_dir / "document.json").write_text(doc.to_json(indent=None), encoding="utf-8")
    if trace:
        (out_dir / "trace").mkdir()
        for number, page_trace in trace.get("pages", {}).items():
            (out_dir / "trace" / f"{number:04d}.json").write_text(
                json.dumps(page_trace, ensure_ascii=False, indent=None), encoding="utf-8")
    timed("html", t)

    return {"title": title, "pages": len(doc.pages), "figures": len(figure_nodes),
            "alt_text": {"provider": provider.name,
                         **{k: v for k, v in alt_stats.items() if k != "errors"}},
            "alt_text_errors": alt_stats["errors"],
            "engine": engine,
            "unicode": unicode_stats,
            "structure": dict(structure_stats),
            "docling_pages": routed,
            "tables": sum(1 for n in doc.root.walk() if n.role == Role.TABLE),
            **summary, "seconds": timings}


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
    summary: dict | None = None
    error: BaseException | None = None

    @property
    def ok(self) -> bool:
        return self.error is None


def convert_many(docs: Sequence[tuple[Path, Path]], *, jobs: int, max_docs: int = 2,
                 on_start: Callable[[int], None] | None = None,
                 on_done: Callable[[int, DocResult], None] | None = None,
                 on_progress: Callable[[int, str, int, int | None], None] | None = None,
                 **options) -> list[DocResult]:
    """Convert several (pdf, out_dir) pairs, up to `max_docs` at a time, on ONE process pool.

    The pool has `jobs` worker processes (spawn) and every running document submits its page
    chunks (text, tables) and its page images to it, so the process count stays at about
    `jobs` however many documents run. A document runs in a thread of this process; the thread
    does the serial steps (reading, cross-page layout, HTML) and waits on its chunks, so while
    one document is in a serial step the other keeps the workers busy. Those steps are plain
    Python, so two of them at once share the GIL: fine, since no more CPU is needed than serial
    and the pool is what scales. Threads were chosen over interleaving by hand because each
    document's `convert` stays an ordinary straight-line call; the only shared non-thread-safe
    resource, pdfium in this process, is guarded by PDFIUM_LOCK.

    `options` are the keyword arguments of `convert` (password, page_images, engine, device,
    alt_text, chunk_pages). One document failing never stops the others: it comes back as a
    DocResult with `error`. Results are in input order and each output is byte-identical to
    `convert(..., jobs=1)` (except original.pdf, which qpdf rewrites with a fresh /ID).
    `on_start(i)` / `on_done(i, result)` / `on_progress(i, stage, done, total)` are called from
    the document threads, `i` being the index in `docs`."""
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
