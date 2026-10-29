"""Ingest: open a PDF, read document facts, classify each page → an empty Document.

`prepare` is the source pass of a conversion: it publishes the original, writes the working
copy, refuses or flags a restricted PDF, OCRs the image-only pages and builds the Run that
every later pass reads."""

from __future__ import annotations

import time
from pathlib import Path
from typing import TYPE_CHECKING

import pypdfium2 as pdfium

from reflow.ingest.classify import page_info
from reflow.ingest.load import normalize, publish_original, restricted_action
from reflow.ingest.ocr import layer_words, lost_reading, make_runner, needs_ocr, ocr_pages, record
from reflow.ingest.pages import ingest
from reflow.model import Document, Fact, Source

if TYPE_CHECKING:
    from reflow.run import Options, Progress, Run, Workers

__all__ = ["RestrictedPdf", "ingest", "normalize", "prepare"]


class RestrictedPdf(PermissionError):
    """The owner forbids text extraction and allow_restricted is off. CLI → exit 3."""


def prepare(pdf: Path, stage: Path, options: Options, workers: Workers, *,
            progress: Progress | None = None) -> Run:
    """Open the source and return the Run: original published, working copy written and OCR'd,
    the Document with page info, the file's page labels and the source facts.
    Order, each step reading only the previous one's output:
      0. make_runner(options.ocr)                                  OcrUnavailable before any write
      1. publish_original(pdf, stage/ORIGINAL_PDF)                 byte for byte (#44)
      2. normalize(pdf, working, options.password)                 qpdf repair, decrypt, linearize
         (with the stage cache on, steps 2 and 3 are one cached read: reflow.stagecache)
      3. with workers.pdfium: doc = ingest(working, options.password, original=pdf)
         (ingest records PageInfo.label from the file's page labels)
      4. restricted_action(doc.meta["allows_extract"], options.allow_restricted):
         "refuse" → raise RestrictedPdf (output.staged discards the stage); "flag" → root
         fact extract-forbidden; "proceed" → nothing                              (#44)
      5. with workers.pdfium: plan = needs_ocr(doc, working)   why and how each page is OCR'd
                 before = layer_words(...)           the foreign layers' words and places
         result = ocr_pages(working, plan, runner)   no lock: a subprocess and os.replace,
                 with no pdfium handle on `working` open and no pool task submitted yet
         with workers.pdfium: lost = lost_reading(before, working)   when OCR ran
         record(doc, result, lost)                   facts from each plan page's reason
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
    # Opt-in (reflow.stagecache): the page-check harness reuses the reading of a PDF it has seen.
    # A password is never part of a key, so a locked PDF is always read.
    root = options.stage_cache if not options.password else None
    doc = None
    if root is not None:
        from reflow import stagecache
        if (doc := stagecache.load_ingest(root, pdf, working)) is not None:
            report("Reading pages", len(doc.pages), len(doc.pages))
    if doc is None:
        normalize(pdf, working, options.password)
        # A long document is read on the pool; otherwise ingest holds pdfium's lock for the read.
        doc = ingest(working, options.password, original=pdf,
                     on_page=lambda d, n: report("Reading pages", d, n),
                     executor=workers.pool, jobs=workers.jobs, lock=workers.pdfium)
        if root is not None:
            stagecache.save_ingest(root, pdf, working, doc)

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
        plan = needs_ocr(doc, working)
        before = layer_words(working, [n for n, p in plan.pages.items()
                                       if p.reason == "foreign-layer"])
    if plan.pages and runner is not None:
        report("Recognizing text", 0, None)
    result = ocr_pages(working, plan, runner)
    lost = {}
    if result.done and before:
        with workers.pdfium:
            lost = lost_reading(before, working)
    record(doc, result, lost)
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
