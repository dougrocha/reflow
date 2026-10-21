"""Ingest: open a PDF, read document facts, classify each page → an empty Document.

`prepare` is the source pass of a conversion: it publishes the original, writes the working
copy, refuses or flags a restricted PDF, OCRs the image-only pages and builds the Run that
every later pass reads."""

from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

import pypdfium2 as pdfium

from reflow.ingest.classify import page_info
from reflow.ingest.load import (
    normalize,
    open_pdf,
    publish_original,
    read_meta,
    restricted_action,
    sha256_file,
)
from reflow.ingest.ocr import make_runner, needs_ocr, ocr_pages, record
from reflow.model import Document, Fact, Node, Role, Source

if TYPE_CHECKING:
    from reflow.run import Options, Progress, Run, Workers

__all__ = ["RestrictedPdf", "ingest", "normalize", "prepare"]


class RestrictedPdf(PermissionError):
    """The owner forbids text extraction and allow_restricted is off. CLI → exit 3."""


def ingest(
    path: Path,
    password: str = "",
    on_page: Callable[[int, int], None] | None = None,
    *,
    original: Path | None = None,
) -> Document:
    """Build a Document with metadata and per-page info; the content tree is still empty.

    `path` is the copy whose pages are read (the normalized working copy). The document facts
    (metadata, security, sha256, filename) come from `original`, the file the user gave, when
    it is set, since the working copy is decrypted and rewritten. Each page records the label
    the file declares for it (PageInfo.label; "" when it declares none).
    `on_page(done, total)` is called after each page, for progress reporting.
    """
    source = original or path
    with open_pdf(source, password) as pdf:
        meta = read_meta(pdf)
    meta["sha256"] = sha256_file(source)
    meta["filename"] = source.name

    pages = []
    doc = pdfium.PdfDocument(path, password=password or None)
    try:
        total = len(doc)
        for i in range(total):
            page = doc[i]
            try:
                info = page_info(page, i + 1)
            finally:
                page.close()
            info.label = doc.get_page_label(i) or ""
            pages.append(info)
            if on_page:
                on_page(i + 1, total)
    finally:
        doc.close()

    root = Node(Role.DOC, attrs={k: meta[k] for k in ("title", "lang") if meta.get(k)})
    return Document(root=root, pages=pages, meta=meta)


def prepare(pdf: Path, stage: Path, options: Options, workers: Workers, *,
            progress: Progress | None = None) -> Run:
    """Open the source and return the Run: original published, working copy written and OCR'd,
    the Document with page info, the file's page labels and the source facts.
    Order, each step reading only the previous one's output:
      0. make_runner(options.ocr)                                  OcrUnavailable before any write
      1. publish_original(pdf, stage/ORIGINAL_PDF)                 byte for byte (#44)
      2. normalize(pdf, working, options.password)                 qpdf repair, decrypt, linearize
      3. with workers.pdfium: doc = ingest(working, options.password, original=pdf)
         (ingest records PageInfo.label from the file's page labels)
      4. restricted_action(doc.meta["allows_extract"], options.allow_restricted):
         "refuse" → raise RestrictedPdf (output.staged discards the stage); "flag" → root
         fact extract-forbidden; "proceed" → nothing                              (#44)
      5. with workers.pdfium: scanned = needs_ocr(doc, working)
         result = ocr_pages(working, scanned, runner)   no lock: a subprocess and os.replace,
                 with no pdfium handle on `working` open and no pool task submitted yet
         record(doc, result, scanned)
         with workers.pdfium: re-read page_info for result.done, so kind/char_count describe
                 the copy the engine reads (the ocr-page fact keeps the history)    (#41)
    Invariant: after prepare returns, nothing writes `working` again."""
    from reflow.output import ORIGINAL_PDF, WORKING_PDF
    from reflow.run import Run

    report: Progress = progress or (lambda *_: None)
    runner = make_runner(options.ocr)
    if runner is not None and options.stage_cache is not None:
        from reflow.stagecache import CachedRunner
        runner = CachedRunner(runner, options.stage_cache, pdf)
    start = time.monotonic()
    publish_original(pdf, stage / ORIGINAL_PDF)
    working = stage / WORKING_PDF
    normalize(pdf, working, options.password)
    with workers.pdfium:
        doc = ingest(working, options.password, original=pdf,
                     on_page=lambda d, n: report("Reading pages", d, n))

    action = restricted_action(bool(doc.meta.get("allows_extract", True)),
                               options.allow_restricted)
    if action == "refuse":
        raise RestrictedPdf(
            f"{pdf.name} forbids text extraction (allow.extract is false); pass "
            "--allow-restricted to convert it anyway and flag it")
    if action == "flag":
        doc.root.facts.append(Fact("extract-forbidden", Source.TAGS,
                                   "the PDF's owner forbids text extraction"))
    seconds = {"ingest": round(time.monotonic() - start, 2)}

    start = time.monotonic()
    with workers.pdfium:
        scanned = needs_ocr(doc, working)
    if scanned and runner is not None:
        report("Recognizing text", 0, None)
    result = ocr_pages(working, scanned, runner)
    record(doc, result, scanned)
    if result.done:
        with workers.pdfium:
            _reread_pages(doc, working, result.done)
    seconds["ocr"] = round(time.monotonic() - start, 2)

    return Run(pdf=pdf, stage=stage, options=options, workers=workers, progress=report,
               doc=doc, working=working, ocr=result, seconds=seconds)


def _reread_pages(doc: Document, working: Path, numbers: list[int]) -> None:
    """Refresh kind, char_count and image_coverage of `numbers` from the (now OCR'd) working
    copy; the label and the facts recorded so far stay. Caller holds the pdfium lock."""
    by_number = {p.number: p for p in doc.pages}
    pdf = pdfium.PdfDocument(working)
    try:
        for n in numbers:
            page = by_number.get(n)
            if page is None:
                continue
            raw = pdf[n - 1]
            try:
                fresh = page_info(raw, n)
            finally:
                raw.close()
            page.kind, page.char_count = fresh.kind, fresh.char_count
            page.image_coverage = fresh.image_coverage
    finally:
        pdf.close()
