"""Ruled tables: pdfplumber's "lines" strategy finds tables drawn with a full grid of rules.

It is slow (~6x pypdfium2), so it only runs on candidate pages: pages with enough vector drawing
operations to hold a ruled table. Run it on the normalized copy (see reflow.ingest.load.normalize).
The grids that are a chart's or the page's frame are told apart here too. This is the part of
table detection the extraction stage runs; the rest runs in the analysis.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from contextlib import ExitStack, closing
from pathlib import Path

import pdfplumber
import pypdfium2 as pdfium

from reflow import geometry
from reflow.extract import pagecontent
from reflow.extract.drawings import Drawing
from reflow.extract.grid import find_ruled_tables
from reflow.extract.lines import Line
from reflow.extract.tables.cells import MIN_FILL, TableData, _looks_numeric
from reflow.model import BBox

# A page needs at least this many ruling strokes to be worth checking.
MIN_PATHS = 4


def _ruled_header_rows(rows: list[list[str | None]]) -> int:
    """1, or 2 when the first row is a banner across the table ("BLUEVALUE RATES") over a row
    of column names ("AGE", "Plan A" …) with figures under them."""
    if len(rows) < 3 or sum(1 for c in rows[0] if c) != 1:
        return 1
    names, body = rows[1], [c for row in rows[2:] for c in row if c]
    if not all(names) or any(_looks_numeric(c) for c in names):
        return 1
    return 2 if body and sum(map(_looks_numeric, body)) >= 0.5 * len(body) else 1



# Chart marks that make a grid a chart's, with the count each needs. Ticks and bars do not: a
# real table's cell rules are short strokes too (an IRS tax table has over a hundred), and a
# zebra-shaded table has repeated bars (EPA p789). Seven small icons in a legend table are
# dots too (Pub 17 p7), so dots need more than a chart_marks' four.
CHART_GRID_MARKS = {"dots": 10, "wedges": 3}


# A form's ruled grid has circles for its choices and a logo's curves: dots and wedges too. Its
# cells hold labels and no figure at all, where a chart's own table holds its values.
MIN_LABEL_CELLS = 20


MIN_COLOURED = 10  # saturated-colour rules and fills in a sparse grid: a chart's colour


MIN_CHART_CURVES = 3  # coloured data lines through a grid, however full its cells are


MIN_CURVE_POINTS = 20  # a data series has many points; a chevron or an arrow has a few


def _saturated(color: object) -> bool:
    """An RGB or CMYK colour whose channels differ widely: a colour, not grey or black."""
    if not isinstance(color, (list, tuple)) or len(color) not in (3, 4):
        return False
    return max(color[:3]) - min(color[:3]) >= 0.25


def _coloured(page, box: BBox) -> int:
    """The saturated-colour rules, lines and fills whose boxes lie inside `box`."""
    x0, top, x1, bottom = box
    return sum(1 for o in (*page.rects, *page.curves, *page.lines)
               if o["x0"] >= x0 - 2 and o["x1"] <= x1 + 2 and o["top"] >= top - 2
               and o["bottom"] <= bottom + 2
               and (_saturated(o.get("non_stroking_color")) or _saturated(o.get("stroking_color"))))


def _coloured_curves(page, box: BBox) -> int:
    """The stroked, unfilled, saturated-colour curves of at least MIN_CURVE_POINTS points whose
    boxes lie inside `box`: a chart's data lines. A ruled table's rules are straight lines and
    its fills are rectangles, so it has none; a diagram's filled or short arrows do not count."""
    x0, top, x1, bottom = box
    return sum(1 for o in page.curves
               if o["x0"] >= x0 - 2 and o["x1"] <= x1 + 2 and o["top"] >= top - 2
               and o["bottom"] <= bottom + 2 and not o.get("fill")
               and len(o.get("pts") or ()) >= MIN_CURVE_POINTS
               and _saturated(o.get("stroking_color")))


def chart_grid(table: TableData, drawings: Sequence[Drawing]) -> str | None:
    """Why a ruled table is a chart's gridlines rather than a table, or None. Two kinds of
    evidence make it a chart's (EVIDENCE r4b1 section 4; each is checked on the corpus):
    - a drawing with dots or wedges (chart marks, see CHART_GRID_MARKS) around it: a chart's
      own small table of values (census pp 23 and 27: their cells are not sparse). A grid of
      labels with no figure in it is a form's, its choice circles the dots (MIN_LABEL_CELLS);
    - a sparse grid (fill below MIN_FILL, the test the aligned tables pass) with coloured
      rules and fills inside it: a coloured chart whose labels sit outside the grid (census
      pp 13, 19, 20, 22 and 25). A sparse worksheet in black and white is kept (Pub 17 p33:
      fill 0.38, no colour); so is a zebra-shaded table (EPA p789: bars, no colour);
    - coloured data curves through the grid (MIN_CHART_CURVES): a chart whose axis values fill
      every cell (resnet p5 Figure 4, p8 Figure 6). A table has no coloured curves; a phase
      diagram's filled arrows are not data (NASA SE handbook p34)."""
    if table.method != "ruled":
        return None
    cells = [c for row in table.rows for c in row if c is not None]  # None: a merged cell
    fill = sum(1 for c in cells if c) / len(cells) if cells else 1.0
    sparse = fill < MIN_FILL
    area = geometry.area(table.bbox)
    marks = [m for d in drawings if area and geometry.overlap(table.bbox, d.bbox) >= 0.9 * area
             for m in d.marks if m[0] in CHART_GRID_MARKS and m[1] >= CHART_GRID_MARKS[m[0]]]
    labels = [c for c in cells if c and c.strip()]
    if marks and not (len(labels) >= MIN_LABEL_CELLS and not any(map(_looks_numeric, labels))):
        return f"gridlines inside a chart ({', '.join(f'{n} {k}' for k, n in marks)})"
    if sparse and table.coloured >= MIN_COLOURED:
        return (f"gridlines of a chart: {round(100 * fill)}% of its cells hold text, "
                f"{table.coloured} coloured rules and fills")
    if table.coloured_curves >= MIN_CHART_CURVES:
        return (f"gridlines of a chart: {table.coloured_curves} coloured data curves through "
                f"its {round(100 * fill)}%-filled cells")
    return None


PAGE_FRAME_AREA = 0.95  # a ruled box this share of the page (or more) is the page's border


PAGE_FRAME_CELL = 0.6   # ... and one of its cells holds this share of its text lines


def page_frame(table: TableData, page_w: float, page_h: float,
               lines: Sequence[Line]) -> str | None:
    """Why a ruled table is the page's decorative frame rather than a table, or None: its box
    covers the page and one cell holds most of the text lines inside it (the rest of the page's
    rules are the table's other, nearly empty cells). A full-page form spreads its text over
    many cells, so no one cell holds PAGE_FRAME_CELL of it."""
    if table.method != "ruled" or not table.grid:
        return None
    page = (0.0, 0.0, page_w, page_h)
    if geometry.overlap(table.bbox, page) < PAGE_FRAME_AREA * geometry.area(page):
        return None
    inside = [l for l in lines if geometry.inside(l.bbox, table.bbox, slack=2)]
    if not inside:
        return None
    biggest = max((sum(1 for l in inside
                       if box[0] <= (l.x0 + l.x1) / 2 <= box[2] and box[1] <= (l.top + l.bottom) / 2 <= box[3])
                   for row in table.grid for box in row if box is not None), default=0)
    if biggest < PAGE_FRAME_CELL * len(inside):
        return None
    share = round(100 * biggest / len(inside))
    return f"the page's frame: one cell holds {share}% of the {len(inside)} text lines around it"


def candidate_pages(drawings_by_page: dict[int, list[Drawing]]) -> list[int]:
    return [n for n, drawings in drawings_by_page.items()
            if sum(d.rules for d in drawings) >= MIN_PATHS]


def find_tables(path: Path, pages: Iterable[int],
                contents: dict[int, pagecontent.PageContent] | None = None
                ) -> dict[int, list[TableData]]:
    """The ruled tables on these pages. pdfplumber parses each page here (the cost of table
    finding); with a `contents` dict, the same parse also fills it with the page's
    PageContent for the tag tree and the links, so no later reader parses the page again."""
    found: dict[int, list[TableData]] = {}
    with pdfplumber.open(path) as pdf, ExitStack() as stack:
        text_pdf = None
        for n in pages:
            page = pdf.pages[n - 1]
            try:
                if contents is not None:
                    contents[n] = pagecontent.PageContent.from_page(page, words=bool(page.page_obj.annots))
                for table in find_ruled_tables(page):
                    complete = _complete_open_sides(page, table)
                    if complete is not table:
                        if text_pdf is None:
                            text_pdf = stack.enter_context(pdfium.PdfDocument(path))
                        with closing(text_pdf[n - 1]) as text_page:
                            with closing(text_page.get_textpage()) as text:
                                height = text_page.get_height()
                                rows = [[_clean(text.get_text_bounded(
                                    b[0], height - b[3], b[2], height - b[1])) if b else None
                                    for b in row.cells] for row in complete.rows]
                        table = complete
                    else:
                        rows = [[_clean(c) for c in row] for row in _extract(page, table)]
                    if len(rows) < 2 or max(len(r) for r in rows) < 2:
                        continue
                    if not any(c for row in rows for c in row):
                        continue
                    if _is_entry_box(rows):
                        continue  # form boxes for digits: no data to tabulate
                    x0, top, x1, bottom = table.bbox
                    cols = max(len(r) for r in rows)
                    grid = [[None if c is None else tuple(round(v, 2) for v in c) for c in row.cells]
                            for row in table.rows]
                    rows, grid = _join_block_rows(rows, grid)
                    heads = _ruled_header_rows(rows)
                    found.setdefault(n, []).append(TableData(
                        n, (round(x0, 2), round(top, 2), round(x1, 2), round(bottom, 2)), rows,
                        method="ruled", header_rows=heads, grid=grid,
                        coloured=_coloured(page, table.bbox),
                        coloured_curves=_coloured_curves(page, table.bbox),
                        why=f"ruled lines: {len(rows)} rows × {cols} columns, "
                            f"{heads} header row{'' if heads == 1 else 's'}"))
            finally:
                page.close()
    return found


def _extract(page, table) -> list[list[str | None]]:
    """table.extract(), with the same text. Table.extract tests every char of the page against
    every row and then every cell of the row, and works out each char's centre every time. Here
    the centres are worked out once, only the chars inside the table are tested, and a cell tests
    only the chars of its row. The test is Table.extract's (centre at or after the box's left and
    top edge, before its right and bottom edge), and the text of a cell is pdfplumber's extract_text."""
    x0, top, x1, bottom = table.bbox
    inside = []
    for c in page.chars:
        h, v = (c["x0"] + c["x1"]) / 2, (c["top"] + c["bottom"]) / 2
        if x0 <= h < x1 and top <= v < bottom:
            inside.append((h, v, c))
    out: list[list[str | None]] = []
    for row in table.rows:
        left, upper, right, lower = row.bbox
        in_row = [m for m in inside if left <= m[0] < right and upper <= m[1] < lower]
        texts: list[str | None] = []
        for cell in row.cells:
            if cell is None:
                texts.append(None)
                continue
            cx0, ctop, cx1, cbottom = cell
            chars = [m[2] for m in in_row if cx0 <= m[0] < cx1 and ctop <= m[1] < cbottom]
            texts.append(pdfplumber.utils.extract_text(chars) if chars else "")
        out.append(texts)
    return out


def _complete_open_sides(page, table):
    """Recover borderless outside columns from repeated horizontal-rule endpoints."""
    x0, top, x1, bottom = table.bbox
    rules = [e for e in page.edges if e.get("orientation") == "h"
             and top - 1 <= e["top"] <= bottom + 1
             and e["x0"] <= x0 + 1 and e["x1"] >= x1 - 1]
    groups: dict[tuple[float, float], list] = {}
    for rule in rules:
        groups.setdefault((round(rule["x0"], 1), round(rule["x1"], 1)), []).append(rule)
    for (left, right), group in sorted(groups.items(), key=lambda item: -len(item[1])):
        if len(group) < 3 or left >= x0 - 1 and right <= x1 + 1:
            continue
        if abs(min(e["top"] for e in group) - top) > 1 \
                or abs(max(e["top"] for e in group) - bottom) > 1:
            continue
        # Keep the exact endpoints: rounding them could crop a rule out of the page.
        left = min(e["x0"] for e in group)
        right = max(e["x1"] for e in group)
        crop = page.crop((left, top, right, bottom))
        candidates = find_ruled_tables(crop, {"explicit_vertical_lines": [left, right]})
        for candidate in candidates:
            if all(abs(a - b) <= 1 for a, b in
                   zip(candidate.bbox, (left, top, right, bottom))) \
                    and any(_stacked_block(a.cells, b.cells)
                            for a, b in zip(candidate.rows, candidate.rows[1:])):
                return candidate
    return table


def _stacked_block(above: Sequence[BBox | None], below: Sequence[BBox | None]) -> bool:
    """A spanning data cell above subdivisions, beside stubs as tall as both parts."""
    a = [b for b in above if b is not None]
    b = [b for b in below if b is not None]
    if not a or len(b) < 2:
        return False
    end = max(box[3] for box in a)
    split = min(box[1] for box in b)
    if abs(max(box[3] for box in b) - end) > 0.01:
        return False
    # One record, not several: outside the spanning cell no rule may cut across the block.
    # The cells beside it must run through the split (ResNet Table 1: the layer-name and
    # output-size stubs). A ruled boundary there means separate records that merely sit
    # beside a tall label or a merged heading (a ledger's category cell, a directory entry).
    def spans(box: BBox) -> bool:
        if abs(box[3] - split) > 0.01 or sum(
                box[0] <= part[0] + 0.01 and box[2] >= part[2] - 0.01 for part in b) < 2:
            return False
        beside = [o for o in a if o[2] <= box[0] + 0.01 or o[0] >= box[2] - 0.01]
        return bool(beside) and all(o[3] >= end - 0.01 for o in beside) \
            and len(beside) == len(a) - 1
    return any(spans(box) for box in a)


def _join_block_rows(rows: list[list[str | None]], grid: list[list[BBox | None]]
                     ) -> tuple[list[list[str | None]], list[list[BBox | None]]]:
    """Keep stacked cells in one logical row when their vertical bands overlap.

    A partial rule can divide the right-hand cells while a stub spans the whole block.
    The model has colspans but no rowspans, so retain that block as one row.
    """
    out: list[list[str | None]] = []
    boxes: list[list[BBox | None]] = []
    bottom = -math.inf
    for row, band in zip(rows, grid):
        have = [b for b in band if b is not None]
        top, end = min(b[1] for b in have), max(b[3] for b in have)
        if not boxes or top >= bottom - 0.01 or not _stacked_block(boxes[-1], band):
            out.append(list(row))
            boxes.append(list(band))
        else:
            for j, (text, box) in enumerate(zip(row, band)):
                if box is None:
                    continue
                previous = boxes[-1][j]
                out[-1][j] = " ".join(t for t in (out[-1][j], text) if t)
                boxes[-1][j] = ((min(previous[0], box[0]), min(previous[1], box[1]),
                                max(previous[2], box[2]), max(previous[3], box[3]))
                               if previous else box)
        bottom = max(bottom, end)
    return out, boxes


def _is_entry_box(rows: list[list[str | None]]) -> bool:
    """A form's entry boxes (SSN or EIN digits): at most a label, and empty cells below it.
    A dash in a box is a separator between digit groups, not data."""
    def empty(c: str | None) -> bool:
        return not c or set(c) <= set("-–—−")
    filled = [c for row in rows for c in row if not empty(c)]
    return len(filled) <= 1 or all(empty(c) for row in rows[1:] for c in row)


def _clean(cell: str | None) -> str | None:
    if cell is None:
        return None
    return " ".join(cell.split())
