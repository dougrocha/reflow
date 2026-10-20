"""Flag rendered content that has no text in the finished transcript."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import pypdfium2 as pdfium

from reflow.model import Document, Fact, Role, Source

if TYPE_CHECKING:
    from reflow.extract import PageContent


def flag_empty(doc: Document, working: Path) -> None:
    """Check every textless page, including figure-only and apparently empty source pages."""
    with_text = {n.page for n in doc.root.walk()
                 if n.role not in (Role.ARTIFACT, Role.TR) and n.text and n.text.strip()}
    empty = [p for p in doc.pages if p.number not in with_text]
    if not empty:
        return
    pdf = pdfium.PdfDocument(working)
    try:
        for info in empty:
            page = pdf[info.number - 1]
            try:
                bitmap = page.render(scale=1)
                try:
                    histogram = bitmap.to_pil().convert("L").histogram()
                finally:
                    bitmap.close()
            finally:
                page.close()
            # Ignore isolated scan dust, but count even a short missing heading.
            ink = sum(histogram[:230])
            if ink >= 24 and not any(f.code == "empty-transcript" for f in info.facts):
                info.facts.append(Fact("empty-transcript", Source.HEURISTIC,
                                       "Rendered page has content but its transcript is empty",
                                       {"ink_pixels": ink}))
    finally:
        pdf.close()


def flag_scanned_ink(doc: Document, working: Path, contents: list[PageContent] | None) -> None:
    """Flag possible pen strokes in scanned pages that their text layer did not explain."""
    from reflow.extract.raster import residual_ink, unexplained_ink
    from reflow.model import PageKind

    if contents is None:
        return
    by_page = {p.number: p for p in contents}
    scanned = [p for p in doc.pages if p.number in by_page
               and (p.kind in (PageKind.SCANNED, PageKind.MIXED)
                    or any(f.code == "ocr-page" for f in p.facts))]
    if not scanned:
        return
    pdf = pdfium.PdfDocument(working)
    try:
        for info in scanned:
            page = pdf[info.number - 1]
            try:
                bitmap = page.render(scale=1)
                try:
                    # Low-quality OCR strings do not explain the underlying ink reliably.
                    boxes = [line.bbox for line in by_page[info.number].lines
                             if sum(c.isalnum() for c in line.text)
                             >= 0.5 * sum(not c.isspace() for c in line.text)]
                    regions = unexplained_ink(residual_ink(bitmap.to_pil(), boxes))
                finally:
                    bitmap.close()
            finally:
                page.close()
            if regions and not any(f.code == "handwriting-like-ink" for f in info.facts):
                info.facts.append(Fact("handwriting-like-ink", Source.HEURISTIC,
                                       "Substantial ink outside reliable OCR text boxes; "
                                       "check for missing handwriting or signatures",
                                       {"region_count": len(regions),
                                        "region_boxes": [value for box in regions for value in box]}))
    finally:
        pdf.close()
