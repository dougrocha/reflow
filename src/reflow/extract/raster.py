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


def unexplained_ink(ink: Image) -> list[BBox]:
    """Substantial clusters of thin ink outside text boxes, excluding rules and pictures.

    This is a review signal for handwriting-like marks, not handwriting recognition.
    An 8 pt grid connects pen strokes without treating individual scan specks as content.
    """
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
