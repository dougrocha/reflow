"""pdfplumber's table finder, with its cell search made linear in the size of a ruling's row.

`pdfplumber.table.intersections_to_cells` finds, for every intersection of the rulings, the first
rectangle that has it as its top-left corner. It copies the rest of the sorted points for each
one, scans them for the points below and to the right, and rebuilds two sets of edge boxes for
every pair it tests (and evaluates a `typing` annotation each time), so a page with thousands of
intersections spends seconds there: about 2.4 s of the 21 s that p17 takes to extract at `-j 1`.

`cells_of` returns the same cells in the same order. It indexes the points by column and by
row once, keeps each point's edge boxes as sets, and walks the same pairs in the same order, so
the first rectangle it finds is the one pdfplumber finds. `RuledFinder` is `TableFinder` with
that function in the one place `TableFinder.__init__` calls it. Everything else (the
intersections, the grouping of cells into tables, the text of a cell) is pdfplumber's.

So are the edges, less the ones nobody can see (`shown_edges`): pdfplumber takes every side of
every filled rectangle for a rule, also the sides of a fill painted on a larger fill of its own
colour.
"""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Iterable, Mapping, Sequence
from types import SimpleNamespace
from typing import Any

from pdfplumber.table import (
    Table,
    TableFinder,
    TableSettings,
    cells_to_tables,
    edges_to_intersections,
)
from pdfplumber.utils import line_to_edge, obj_to_bbox, rect_to_edges

type Point = tuple[float, float]
type Cell = tuple[float, float, float, float]
type Part = tuple[int, int]


def cells_of(intersections: Mapping[Point, Mapping[str, Any]]) -> list[Cell]:
    """The cells `pdfplumber.table.intersections_to_cells(intersections)` returns, in its order."""
    points = sorted(intersections)
    verticals = {p: {obj_to_bbox(e) for e in intersections[p]["v"]} for p in points}
    horizontals = {p: {obj_to_bbox(e) for e in intersections[p]["h"]} for p in points}

    def connects(a: Point, b: Point) -> bool:
        if a[0] == b[0] and not verticals[a].isdisjoint(verticals[b]):
            return True
        return a[1] == b[1] and not horizontals[a].isdisjoint(horizontals[b])

    # `points` ascends by x then y, so a column ascends by y and a row by x.
    columns: dict[float, list[Point]] = {}
    rows: dict[float, list[Point]] = {}
    for p in points:
        columns.setdefault(p[0], []).append(p)
        rows.setdefault(p[1], []).append(p)
    column_at = {p: k for group in columns.values() for k, p in enumerate(group)}
    row_at = {p: k for group in rows.values() for k, p in enumerate(group)}

    cells: list[Cell] = []
    for point in points:
        below = columns[point[0]][column_at[point] + 1:]
        right = rows[point[1]][row_at[point] + 1:]
        for lower in below:
            if not right:
                break
            if not connects(point, lower):
                continue
            for beside in right:
                if not connects(point, beside):
                    continue
                corner = (beside[0], lower[1])
                if corner in intersections and connects(corner, beside) and connects(corner, lower):
                    cells.append((point[0], point[1], corner[0], corner[1]))
                    break
            else:
                continue
            break
    return cells


COVER_SLACK = 0.01  # points: two edges this close are one edge
# A fill of at least this share of the page is the page's background, or a panel under the whole
# layout, not a cell's shading: every cell filled with that colour would lie "on its own colour"
# and lose its edges, and with them its rows and columns. It covers nothing.
BACKGROUND_SHARE = 0.5
FILL_PARTS = 16   # `covered_fills` looks fills up by the part of their area, this many each way


def _colour(colour: object) -> object:
    return tuple(colour) if isinstance(colour, (list, tuple)) else colour


def covered_fills(rects: Sequence[Mapping[str, Any]], page_area: float = 0.0) -> set[int]:
    """The indexes of the filled, unstroked rectangles that paint nothing anyone can see:
    each lies wholly on a fill of its own colour, with no fill of another colour painted on
    that one before it (`rects` is in paint order). Word shades a cell with two such fills,
    the cell and the text area inside its padding. Of two fills with one box, the later is
    the covered one. A fill of `BACKGROUND_SHARE` of `page_area` or more covers nothing."""
    filled = [k for k, r in enumerate(rects) if r.get("fill")]
    if len(filled) < 2:
        return set()
    boxes = [(float(r["x0"]), float(r["top"]), float(r["x1"]), float(r["bottom"]))
             for r in (rects[k] for k in filled)]
    names: dict[object, int] = {}
    colours = [names.setdefault(_colour(rects[k].get("non_stroking_color")), len(names))
               for k in filled]
    # Two fills that meet lie on one part of the area at least, so a page of thousands of fills
    # compares each with the few near it, not with all the others.
    left_most, top_most = min(b[0] for b in boxes), min(b[1] for b in boxes)
    width = max(1.0, max(b[2] for b in boxes) - left_most)
    height = max(1.0, max(b[3] for b in boxes) - top_most)

    def part(offset: float, length: float) -> int:
        return int(min(max(0.0, offset / length * FILL_PARTS), FILL_PARTS - 1))

    def parts(box: tuple[float, float, float, float]) -> list[Part]:
        x0, top, x1, bottom = box
        slack = 2 * COVER_SLACK   # what a fill covers may stand out of it by COVER_SLACK
        downs = range(part(top - top_most - slack, height),
                      part(bottom - top_most + slack, height) + 1)
        return [(across, down)
                for across in range(part(x0 - left_most - slack, width),
                                    part(x1 - left_most + slack, width) + 1)
                for down in downs]

    # By part, in paint order: every fill, and those of one colour that may cover another: not the
    # backgrounds (an area of 0 means the page is unknown).
    painted: dict[Part, list[int]] = {}
    coverers: dict[tuple[int, Part], list[tuple[float, float, float, float, int]]] = {}
    for n, (x0, top, x1, bottom) in enumerate(boxes):
        may_cover = page_area <= 0 or (x1 - x0) * (bottom - top) < BACKGROUND_SHARE * page_area
        for at in parts(boxes[n]):
            painted.setdefault(at, []).append(n)
            if may_cover:
                coverers.setdefault((colours[n], at), []).append((*boxes[n], n))

    def painted_over(i: int, since: int) -> bool:
        """Whether a fill of another colour, painted after `since` and before `i`, overlaps
        fill `i`."""
        x0, top, x1, bottom = boxes[i]
        for at in parts(boxes[i]):
            near = painted[at]
            for m in near[bisect_right(near, since):bisect_right(near, i - 1)]:
                if (colours[m] != colours[i] and boxes[m][0] < x1 and boxes[m][2] > x0
                        and boxes[m][1] < bottom and boxes[m][3] > top):
                    return True
        return False

    covered: set[int] = set()
    for i, k in enumerate(filled):
        if rects[k].get("stroke"):
            continue
        x0, top, x1, bottom = boxes[i]
        left, upper = x0 + COVER_SLACK, top + COVER_SLACK
        right, lower = x1 - COVER_SLACK, bottom - COVER_SLACK
        earlier = -1   # the last fill painted before this one that holds it
        at = part(x0 - left_most, width), part(top - top_most, height)
        for u, v, w, z, j in coverers.get((colours[i], at), ()):
            if not (u <= left and v <= upper and w >= right and z >= lower) or j == i:
                continue
            if j < i:
                earlier = j
            elif (abs(x0 - u) > COVER_SLACK or abs(top - v) > COVER_SLACK
                    or abs(x1 - w) > COVER_SLACK or abs(bottom - z) > COVER_SLACK):
                # A larger fill painted after this one hides it, whatever was painted in
                # between. (Of two with one box, the later is the covered one.)
                covered.add(k)
                break
        else:
            # On an earlier fill, unless it shows again on what was painted over that one; the
            # last one that holds it leaves the fewest fills in between.
            if earlier >= 0 and not painted_over(i, earlier):
                covered.add(k)
    return covered


def shown_edges(page: Any) -> list[Mapping[str, Any]]:
    """`page.edges`, without the sides of the fills that `covered_fills` names: the border of
    one colour inside itself is no rule. A page without rectangles of its own (the stand-in
    of reflow.extract.rulings) keeps its edges."""
    rects: Sequence[dict[str, Any]] = getattr(page, "rects", ())
    x0, top, x1, bottom = page.bbox
    covered = covered_fills(rects, (x1 - x0) * (bottom - top))
    if not covered:
        return page.edges
    return [*map(line_to_edge, page.lines),
            *(e for k, r in enumerate(rects) if k not in covered for e in rect_to_edges(r)),
            *page.curve_edges]


class RuledFinder(TableFinder):
    """pdfplumber's TableFinder, with `cells_of` finding the cells and `shown_edges` its
    rules."""

    def __init__(self, page: Any, settings: Any = None) -> None:
        self.settings = TableSettings.resolve(settings)
        # get_edges reads the edges and the box of `self.page`.
        shown: Any = SimpleNamespace(edges=shown_edges(page), bbox=page.bbox)
        self.page = shown
        self.edges = self.get_edges()
        self.page = page
        self.intersections = edges_to_intersections(
            self.edges, self.settings.intersection_x_tolerance,
            self.settings.intersection_y_tolerance)
        self.cells = cells_of(self.intersections)
        self.tables = [Table(self.page, group) for group in cells_to_tables(self.cells)]


JOIN_GAP = 1.0  # points: rule segments on one line this close end to end are one rule


def _joined_rules(edges: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """The horizontal rules of `edges`, segments that meet end to end on one line joined: a
    table drawn one cell border at a time has its rules in pieces, one per column. Each rule
    says how many `pieces` it was drawn in."""
    rows: dict[float, list[tuple[float, float, float]]] = {}
    for e in edges:
        if e.get("orientation") == "h":
            rows.setdefault(round(e["top"], 1), []).append((e["x0"], e["x1"], e["top"]))
    out: list[dict[str, Any]] = []
    for pieces in rows.values():
        pieces.sort()
        a, b, y = pieces[0]
        n = 1
        for p0, p1, py in pieces[1:]:
            if p0 <= b + JOIN_GAP:
                b, n = max(b, p1), n + 1
            else:
                out.append({"top": y, "x0": a, "x1": b, "pieces": n})
                a, b, y, n = p0, p1, py, 1
        out.append({"top": y, "x0": a, "x1": b, "pieces": n})
    return out


def wider_rule_groups(edges: Iterable[Mapping[str, Any]], bbox: tuple[float, float, float, float]
                      ) -> list[tuple[float, float, list[Mapping[str, Any]]]]:
    """The groups of three or more horizontal rules that span a table of box `bbox` and run
    further out than it does, as (left, right, rules), the largest group first: where a
    borderless outside column may sit (ruled._complete_open_sides)."""
    x0, top, x1, bottom = bbox
    groups: dict[tuple[float, float], list[Mapping[str, Any]]] = {}
    for rule in _joined_rules(edges):
        if (top - 1 <= rule["top"] <= bottom + 1
                and rule["x0"] <= x0 + 1 and rule["x1"] >= x1 - 1):
            groups.setdefault((round(rule["x0"], 1), round(rule["x1"], 1)), []).append(rule)
    return [(left, right, group)
            for (left, right), group in sorted(groups.items(), key=lambda item: -len(item[1]))
            if len(group) >= 3 and not (left >= x0 - 1 and right <= x1 + 1)]


def find_ruled_tables(page: Any, settings: Any = None) -> list[Table]:
    """`page.find_tables(settings)`, for a pdfplumber page or a crop of one."""
    return RuledFinder(page, settings).tables
