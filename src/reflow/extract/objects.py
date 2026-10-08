"""Walk a page's objects, including those nested in form XObjects, in page coordinates.

pdfium reports the bounds of an object inside a form XObject in the form's own space;
the form object's matrix maps that space onto the page. Ignoring it puts embedded
charts and images in the wrong place (usually the bottom-left corner).
"""

from __future__ import annotations

import math
from collections.abc import Iterator

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c

# (x0, bottom, x1, top) in PDF page space: bottom-left origin, not yet cropped.
type RawBox = tuple[float, float, float, float]


def walk_objects(page: pdfium.PdfPage, types: set[int], max_depth: int = 8,
                 ) -> Iterator[tuple[int, RawBox]]:
    """Yield (object type, page-space bounds) for every object of `types`."""
    for obj, box in iter_objects(page, types, max_depth):
        yield obj.type, box


def iter_objects(page: pdfium.PdfPage, types: set[int], max_depth: int = 8,
                 ) -> Iterator[tuple[pdfium.PdfObject, RawBox]]:
    """Yield (object, page-space bounds) for every object of `types`."""
    for obj, box, _ in iter_placed(page, types, max_depth):
        yield obj, box


def iter_placed(page: pdfium.PdfPage, types: set[int], max_depth: int = 8,
                ) -> Iterator[tuple[pdfium.PdfObject, RawBox, pdfium.PdfMatrix]]:
    """Like iter_objects, and also the matrix that maps the object's own coordinates (its path
    points, say) onto the page: its own matrix, then the forms' matrices."""

    def walk(form, matrix: pdfium.PdfMatrix | None, depth: int):
        for obj in page.get_objects(form=form, max_depth=0):
            if obj.type == pdfium_c.FPDF_PAGEOBJ_FORM:
                if depth < max_depth:
                    m = obj.get_matrix()
                    yield from walk(obj, m if matrix is None else m.multiply(matrix),
                                    depth + 1)
                continue
            if obj.type not in types:
                continue
            x0, y0, x1, y1 = obj.get_bounds()
            if matrix is not None:
                xs, ys = [], []
                for x, y in ((x0, y0), (x0, y1), (x1, y0), (x1, y1)):
                    px, py = matrix.on_point(x, y)
                    xs.append(px)
                    ys.append(py)
                x0, y0, x1, y1 = min(xs), min(ys), max(xs), max(ys)
            own = obj.get_matrix()
            yield obj, (x0, y0, x1, y1), own if matrix is None else own.multiply(matrix)

    yield from walk(None, None, 0)


def displayed(box: tuple[float, float, float, float], width: float, height: float,
              rotation: int) -> tuple[float, float, float, float]:
    """A box (x0, top, x1, bottom) in the crop box's top-left frame, turned to the page as it is
    displayed. /Rotate turns the page clockwise by `rotation` degrees; `width` and `height` are
    the crop box's own, before the turn. A page with /Rotate 90 (a landscape table on a portrait
    sheet) has its text upright on screen, so its boxes must be read in the turned frame."""
    x0, top, x1, bottom = box
    match rotation % 360:
        case 90:
            return (height - bottom, x0, height - top, x1)
        case 180:
            return (width - x1, height - bottom, width - x0, height - top)
        case 270:
            return (top, width - x1, bottom, width - x0)
        case _:
            return box


def displayed_angle(angle: float, rotation: int) -> float:
    """A baseline angle (radians, counter-clockwise) turned to the displayed page."""
    return (angle - math.radians(rotation)) % (2 * math.pi)


def to_top_left(page: pdfium.PdfPage, box: RawBox) -> tuple[float, float, float, float]:
    """Convert to the model's coordinates: top-left origin, relative to the crop box, as the
    page is displayed (see displayed)."""
    left, bottom, right, top_edge = page.get_cropbox()
    x0, y0, x1, y1 = box
    turned = displayed((x0 - left, top_edge - y1, x1 - left, top_edge - y0),
                       right - left, top_edge - bottom, page.get_rotation())
    return tuple(round(v, 2) for v in turned)
