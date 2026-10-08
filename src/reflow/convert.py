"""The conversion pipeline: PDF → accessible HTML output directory."""

from __future__ import annotations

import json
import shutil
import time
from collections.abc import Callable
from pathlib import Path

import pypdfium2 as pdfium

from reflow.analyze.enrich import enrich_figures, make_provider
from reflow.analyze.layout import analyze, choose_title, collect_page_number_candidates
from reflow.analyze.page_numbers import infer_printed_labels
from reflow.extract.parallel import CHUNK_PAGES, extract_document
from reflow.ingest import ingest, normalize
from reflow.leaders import normalize_document
from reflow.model import Role
from reflow.render.html import render_html
from reflow.render.pages import render_figures, render_pages

# on_progress(stage, done, total); total is None when unknown.
type Progress = Callable[[str, int, int | None], None]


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
            chunk_pages: int = CHUNK_PAGES,
            on_progress: Progress | None = None) -> dict:
    """Convert `pdf` into `out_dir`. Returns a summary of what was produced.

    `engine` is "heuristic" (pypdfium2 + pdfplumber tables) or "docling" (ML models,
    needs the docling extra; `device` is "cuda", "cpu" or "auto").
    `alt_text` is "none" (default: figures without alt text are listed in review.json)
    or "local" (draft suggestions with an on-device model, for a person to check; see
    reflow.analyze.enrich). Raises ProviderUnavailable before doing any work if the
    provider can't run.

    `jobs` > 1 extracts text and finds ruled tables on chunks of pages in that many worker
    processes (same output as jobs=1); the cross-page steps stay in this process."""
    provider = make_provider(alt_text)
    progress = on_progress or (lambda *_: None)
    routed: dict[int, list[str]] = {}
    timings: dict[str, float] = {}
    pages = None  # Will be set for heuristic and hybrid engines.

    def timed(name: str, start: float) -> None:
        timings[name] = round(time.perf_counter() - start, 2)

    out_dir.mkdir(parents=True, exist_ok=True)
    working = out_dir / "original.pdf"

    t = time.perf_counter()
    normalize(pdf, working, password)  # every later stage reads this copy
    doc = ingest(pdf, password, on_page=lambda d, n: progress("Reading pages", d, n))
    doc.meta["filename"] = pdf.name
    timed("ingest", t)

    def extract_all():
        # Text, drawings and ruled tables, page by page; "extract" covers both stages.
        done = 0

        def pages_done(k: int) -> None:
            nonlocal done
            done += k
            progress("Extracting text and tables", done, len(doc.pages))

        return extract_document(working, len(doc.pages), jobs=jobs, chunk_pages=chunk_pages,
                                 on_pages=pages_done)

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
    elif engine == "heuristic":
        t = time.perf_counter()
        pages, tables = extract_all()
        timed("extract", t)

        t = time.perf_counter()
        progress("Analyzing layout", 0, None)
        nodes = analyze(pages, tables, trace=trace)
    else:
        raise ValueError(f"unknown engine: {engine!r}")
    title = choose_title(nodes, doc.meta.get("title")) or pdf.stem
    doc.root.children = nodes
    # One cleanup for every engine: no U+FFFD reaches the output text (see reflow.leaders).
    unicode_stats = normalize_document(doc)
    doc.ensure_unique_ids()
    timed("layout", t)

    t = time.perf_counter()
    figure_nodes = [n for n in doc.root.walk() if n.role == Role.FIGURE and n.bbox]
    names = [(n.page, n.bbox, f"p{n.page:04d}-{i}.webp") for i, n in enumerate(figure_nodes)]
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

        render_pages(working, out_dir / "pages", len(doc.pages), on_done=page_done)
    timed("images", t)

    t = time.perf_counter()
    progress("Writing HTML", 0, None)
    summary = render_html(doc, title, out_dir, figures=figures,
                          labels=page_labels_with_inference(working, pages),
                          has_page_images=page_images)
    (out_dir / "document.json").write_text(doc.to_json(indent=None), encoding="utf-8")
    # Drop the trace of an earlier conversion first: a re-run with fewer pages, or with an
    # engine that writes no trace, must not leave stale files behind.
    (out_dir / "trace.json").unlink(missing_ok=True)
    shutil.rmtree(out_dir / "trace", ignore_errors=True)
    if trace:
        (out_dir / "trace").mkdir(exist_ok=True)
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
            "docling_pages": routed,
            "tables": sum(1 for n in doc.root.walk() if n.role == Role.TABLE),
            **summary, "seconds": timings}
