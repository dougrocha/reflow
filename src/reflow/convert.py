"""The conversion pipeline: PDF → accessible HTML output directory."""

from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path

import pypdfium2 as pdfium

from reflow.analyze.layout import analyze, choose_title
from reflow.extract import extract_pages
from reflow.extract.tables import candidate_pages, find_tables
from reflow.ingest import ingest, normalize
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


def convert(pdf: Path, out_dir: Path, *, password: str = "", page_images: bool = True,
            engine: str = "heuristic", device: str = "cuda",
            on_progress: Progress | None = None) -> dict:
    """Convert `pdf` into `out_dir`. Returns a summary of what was produced.

    `engine` is "heuristic" (pypdfium2 + pdfplumber tables) or "docling" (ML models,
    needs the docling extra; `device` is "cuda", "cpu" or "auto")."""
    progress = on_progress or (lambda *_: None)
    timings: dict[str, float] = {}

    def timed(name: str, start: float) -> None:
        timings[name] = round(time.perf_counter() - start, 2)

    out_dir.mkdir(parents=True, exist_ok=True)
    working = out_dir / "original.pdf"

    t = time.perf_counter()
    normalize(pdf, working, password)  # every later stage reads this copy
    doc = ingest(pdf, password, on_page=lambda d, n: progress("Reading pages", d, n))
    doc.meta["filename"] = pdf.name
    timed("ingest", t)

    if engine == "docling":
        from reflow.analyze.docling_layout import analyze_docling
        t = time.perf_counter()
        progress(f"Docling ({device})", 0, None)
        nodes = analyze_docling(working, device=device)
        timed("docling", t)
        t = time.perf_counter()
    elif engine == "heuristic":
        t = time.perf_counter()
        pages = []
        for page in extract_pages(working):
            pages.append(page)
            progress("Extracting text", page.number, len(doc.pages))
        timed("extract", t)

        t = time.perf_counter()
        progress("Finding tables", 0, None)
        tables = find_tables(working, candidate_pages({p.number: p.drawings for p in pages}))
        timed("tables", t)

        t = time.perf_counter()
        progress("Analyzing layout", 0, None)
        nodes = analyze(pages, tables)
    else:
        raise ValueError(f"unknown engine: {engine!r}")
    title = choose_title(nodes, doc.meta.get("title")) or pdf.stem
    doc.root.children = nodes
    doc.ensure_unique_ids()
    timed("layout", t)

    t = time.perf_counter()
    figure_nodes = [n for n in doc.root.walk() if n.role == Role.FIGURE and n.bbox]
    names = [(n.page, n.bbox, f"p{n.page:04d}-{i}.webp") for i, n in enumerate(figure_nodes)]
    sizes = render_figures(working, names, out_dir / "figures") if names else {}
    figures = {n.id: (name, *sizes[name]) for n, (_, _, name) in zip(figure_nodes, names)}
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
    summary = render_html(doc, title, out_dir, figures=figures, labels=page_labels(working),
                          has_page_images=page_images)
    (out_dir / "document.json").write_text(doc.to_json(indent=None), encoding="utf-8")
    timed("html", t)

    return {"title": title, "pages": len(doc.pages), "figures": len(figure_nodes),
            "engine": engine,
            "tables": sum(1 for n in doc.root.walk() if n.role == Role.TABLE),
            **summary, "seconds": timings}
