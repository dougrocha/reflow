"""Ingest: open a PDF, read document facts, classify each page → an empty Document.

`prepare` is the source pass of a conversion: it publishes the original, writes the working
copy and builds the Run that every later pass reads."""

from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

import pypdfium2 as pdfium

from reflow.ingest.classify import page_info
from reflow.ingest.load import normalize, open_pdf, publish_original, read_meta, sha256_file
from reflow.ingest.ocr import OcrResult
from reflow.model import Document, Node, Role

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
    """Open the source and return the Run: original published, working copy written, the
    Document with page info and the file's page labels.
    Order, each step reading only the previous one's output:
      1. publish_original(pdf, stage/ORIGINAL_PDF)                 byte for byte (#44)
      2. normalize(pdf, working, options.password)                 qpdf repair, decrypt, linearize
      3. with workers.pdfium: doc = ingest(working, options.password, original=pdf)
    TODO(U18b): the restriction check (RestrictedPdf / extract-forbidden) and OCR of the
    working copy go here, between 3 and the return; `run.ocr` then describes what ran.
    Invariant: after prepare returns, nothing writes `working` again."""
    from reflow.output import ORIGINAL_PDF, WORKING_PDF
    from reflow.run import Run

    report: Progress = progress or (lambda *_: None)
    start = time.monotonic()
    publish_original(pdf, stage / ORIGINAL_PDF)
    working = stage / WORKING_PDF
    normalize(pdf, working, options.password)
    with workers.pdfium:
        doc = ingest(working, options.password, original=pdf,
                     on_page=lambda d, n: report("Reading pages", d, n))
    return Run(pdf=pdf, stage=stage, options=options, workers=workers, progress=report,
               doc=doc, working=working, ocr=OcrResult(),
               seconds={"ingest": round(time.monotonic() - start, 2)})
