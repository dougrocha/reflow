"""Ingest: open a PDF, read document facts, classify each page → an empty Document."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pypdfium2 as pdfium

from reflow.ingest.classify import page_info
from reflow.ingest.load import normalize, open_pdf, read_meta, sha256_file
from reflow.model import Document, Node, Role

__all__ = ["ingest", "normalize"]


def ingest(
    path: Path,
    password: str = "",
    on_page: Callable[[int, int], None] | None = None,
) -> Document:
    """Build a Document with metadata and per-page info; the content tree is still empty.

    `on_page(done, total)` is called after each page, for progress reporting.
    """
    with open_pdf(path, password) as pdf:
        meta = read_meta(pdf)
    meta["sha256"] = sha256_file(path)
    meta["filename"] = path.name

    pages = []
    doc = pdfium.PdfDocument(path, password=password or None)
    try:
        total = len(doc)
        for i in range(total):
            page = doc[i]
            try:
                pages.append(page_info(page, i + 1))
            finally:
                page.close()
            if on_page:
                on_page(i + 1, total)
    finally:
        doc.close()

    root = Node(Role.DOC, attrs={k: meta[k] for k in ("title", "lang") if meta.get(k)})
    return Document(root=root, pages=pages, meta=meta)
