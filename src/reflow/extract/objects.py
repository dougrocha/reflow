"""Walk a page's objects, including those nested in form XObjects, in page coordinates.

pdfium reports the bounds of an object inside a form XObject in the form's own space;
the form object's matrix maps that space onto the page. Ignoring it puts embedded
charts and images in the wrong place (usually the bottom-left corner).
"""

from __future__ import annotations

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
            yield obj, (x0, y0, x1, y1)

    yield from walk(None, None, 0)


def to_top_left(page: pdfium.PdfPage, box: RawBox) -> tuple[float, float, float, float]:
    """Convert to the model's coordinates: top-left origin, relative to the crop box."""
    left, _, _, top_edge = page.get_cropbox()
    x0, y0, x1, y1 = box
    return (round(x0 - left, 2), round(top_edge - y1, 2),
            round(x1 - left, 2), round(top_edge - y0, 2))
