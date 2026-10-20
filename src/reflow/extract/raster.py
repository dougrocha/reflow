"""Distinguish text-bearing scans from pictures using text boxes and rendered ink."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

from PIL import ImageDraw

from reflow.model import BBox

if TYPE_CHECKING:
    import pypdfium2 as pdfium
    from PIL.Image import Image

    from reflow.extract import Line


def residual_ink(image: Image, boxes: Sequence[BBox], padding: float = 2) -> Image:
    """Dark pixels outside recognized text, at one pixel per page point."""
    ink = image.convert("L").point(lambda value: 255 if value < 180 else 0)
    draw = ImageDraw.Draw(ink)
    for x0, top, x1, bottom in boxes:
        draw.rectangle((max(0, x0 - padding), max(0, top - padding),
                        x1 + padding, bottom + padding), fill=0)
    return ink


def has_picture(ink: Image, box: BBox) -> bool:
    """Several dense 24 pt tiles indicate a logo, photograph or diagram beyond text."""
    x0, top, x1, bottom = box
    dense = 0
    for y in range(max(0, int(top)), min(ink.height, int(bottom)), 24):
        for x in range(max(0, int(x0)), min(ink.width, int(x1)), 24):
            tile = ink.crop((x, y, min(x + 24, x1), min(y + 24, bottom)))
            if tile.histogram()[255] >= 24 * 24 * 0.2:
                dense += 1
    return dense >= 4


def text_regions(page: pdfium.PdfPage, lines: Sequence[Line], images: Sequence[BBox]
                 ) -> dict[BBox, bool]:
    """Text-heavy image boxes mapped to whether they also contain a picture.

    The text layer may predate this conversion and use ordinary visible fonts, so this
    checks geometry rather than font names or PDF text rendering modes.
    """
    regions = []
    for box in images:
        inside = [line for line in lines
                  if box[0] - 6 <= line.x0 and line.x1 <= box[2] + 6
                  and box[1] - 6 <= line.top and line.bottom <= box[3] + 6]
        if (sum(len(line.text) for line in inside) >= 150
                and sum(len(line.text.split()) >= 4 for line in inside) >= 3):
            regions.append(box)
    if not regions:
        return {}
    bitmap = page.render(scale=1)
    try:
        ink = residual_ink(bitmap.to_pil(), [line.bbox for line in lines])
        return {box: has_picture(ink, box) for box in regions}
    finally:
        bitmap.close()
