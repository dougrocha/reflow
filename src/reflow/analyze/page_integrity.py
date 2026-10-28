"""Flag rendered content that has no text in the finished transcript."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import pypdfium2 as pdfium
from PIL import ImageDraw
from PIL.Image import Image

from reflow.model import BBox, Document, Fact, Role, Source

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


def _residual_ink(image: Image, boxes: list[BBox], padding: float = 2) -> Image:
    """Dark pixels outside recognized text, at one pixel per page point."""
    ink = image.convert("L").point(lambda value: 255 if value < 180 else 0)
    draw = ImageDraw.Draw(ink)
    for x0, top, x1, bottom in boxes:
        draw.rectangle((max(0, x0 - padding), max(0, top - padding),
                        x1 + padding, bottom + padding), fill=0)
    return ink


def _unexplained_ink(ink: Image) -> list[BBox]:
    """Substantial clusters of thin ink outside text boxes, excluding rules and pictures."""
    tiles = {}
    for y in range(8, ink.height - 16, 8):
        for x in range(8, ink.width - 16, 8):
            count = ink.crop((x, y, x + 8, y + 8)).histogram()[255]
            if count >= 5:
                tiles[x // 8, y // 8] = count
    regions = []
    while tiles:
        first, count = tiles.popitem()
        pending, group, total = [first], [first], count
        while pending:
            x, y = pending.pop()
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    neighbour = (x + dx, y + dy)
                    if neighbour in tiles:
                        total += tiles.pop(neighbour)
                        group.append(neighbour)
                        pending.append(neighbour)
        x0 = min(x for x, _ in group) * 8
        top = min(y for _, y in group) * 8
        x1 = (max(x for x, _ in group) + 1) * 8
        bottom = (max(y for _, y in group) + 1) * 8
        width, height = x1 - x0, bottom - top
        density = total / (width * height)
        if (total >= 160 and 24 <= width < ink.width * 0.85 and height >= 16
                and 0.015 <= density <= 0.4):
            regions.append((x0, top, x1, bottom))
    return sorted(regions)


def flag_scanned_ink(doc: Document, working: Path, contents: list[PageContent] | None) -> None:
    """Flag possible pen strokes in scanned pages that their text layer did not explain."""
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
                    regions = _unexplained_ink(_residual_ink(bitmap.to_pil(), boxes))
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
