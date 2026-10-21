"""Read the working copy's document facts and per-page info into a Document (no content yet).

Kept apart from `reflow.ingest.prepare` so that the stage cache (reflow.stagecache) can key the
result on this reading code alone."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pypdfium2 as pdfium

from reflow.ingest.classify import page_info
from reflow.ingest.load import open_pdf, read_meta, sha256_file
from reflow.model import Document, Node, Role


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
