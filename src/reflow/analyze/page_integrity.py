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


def flag_scan_noisy(doc: Document, contents: list[PageContent] | None) -> None:
    """Flag the pages whose image is too grainy for the page scan to find pictures in (status
    "noisy"): their pictures may be missing from the transcript, so a reviewer checks."""
    if contents is None:
        return
    noisy = {p.number for p in contents if p.scan.status == "noisy"}
    for info in doc.pages:
        if info.number in noisy and not any(f.code == "scan-noisy" for f in info.facts):
            info.facts.append(Fact("scan-noisy", Source.HEURISTIC,
                                   "Grain covers most of the page image, so no picture was "
                                   "looked for in it; check for missing figures"))


def flag_scanned_ink(doc: Document, contents: list[PageContent] | None) -> None:
    """Flag possible pen strokes in scanned pages that their text layer did not explain: the pen
    regions of each page's scan (extract.scan), which has already set rules, pictures and
    reliable OCR text apart. A noisy page has none."""
    from reflow.model import PageKind

    if contents is None:
        return
    by_page = {p.number: p for p in contents}
    for info in doc.pages:
        if info.number not in by_page or not (
                info.kind in (PageKind.SCANNED, PageKind.MIXED)
                or any(f.code == "ocr-page" for f in info.facts)):
            continue
        regions = [r.bbox for r in by_page[info.number].scan.pen]
        if regions and not any(f.code == "handwriting-like-ink" for f in info.facts):
            info.facts.append(Fact("handwriting-like-ink", Source.HEURISTIC,
                                   "Substantial ink outside reliable OCR text boxes; "
                                   "check for missing handwriting or signatures",
                                   {"region_count": len(regions),
                                    "region_boxes": [value for box in regions for value in box]}))
