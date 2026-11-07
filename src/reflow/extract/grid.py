"""pdfplumber's table finder, with its cell search made linear in the size of a ruling's row.

`pdfplumber.table.intersections_to_cells` finds, for every intersection of the rulings, the first
rectangle that has it as its top-left corner. It copies the rest of the sorted points for each
one, scans them for the points below and to the right, and rebuilds two sets of edge boxes for
every pair it tests (and evaluates a `typing` annotation each time), so a page with thousands of
intersections spends seconds there: about 2.4 s of the 21 s that p17 takes to extract at `-j 1`.

`cells_of` returns the same cells in the same order. It indexes the points by column and by
row once, keeps each point's edge boxes as sets, and walks the same pairs in the same order, so
the first rectangle it finds is the one pdfplumber finds. `RuledFinder` is `TableFinder` with
that function in the one place `TableFinder.__init__` calls it. Everything else (the edges, the
intersections, the grouping of cells into tables, the text of a cell) is pdfplumber's.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from pdfplumber.table import (
    Table,
    TableFinder,
    TableSettings,
    cells_to_tables,
    edges_to_intersections,
)
from pdfplumber.utils import obj_to_bbox

type Point = tuple[float, float]
type Cell = tuple[float, float, float, float]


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


class RuledFinder(TableFinder):
    """pdfplumber's TableFinder, with `cells_of` finding the cells."""

    def __init__(self, page: Any, settings: Any = None) -> None:
        self.page = page
        self.settings = TableSettings.resolve(settings)
        self.edges = self.get_edges()
        self.intersections = edges_to_intersections(
            self.edges, self.settings.intersection_x_tolerance,
            self.settings.intersection_y_tolerance)
        self.cells = cells_of(self.intersections)
        self.tables = [Table(self.page, group) for group in cells_to_tables(self.cells)]


def wider_rule_groups(edges: Iterable[Mapping[str, Any]], bbox: tuple[float, float, float, float]
                      ) -> list[tuple[float, float, list[Mapping[str, Any]]]]:
    """The groups of three or more horizontal rules that span a table of box `bbox` and run
    further out than it does, as (left, right, rules), the largest group first: where a
    borderless outside column may sit (ruled._complete_open_sides)."""
    x0, top, x1, bottom = bbox
    groups: dict[tuple[float, float], list[Mapping[str, Any]]] = {}
    for rule in edges:
        if (rule.get("orientation") == "h" and top - 1 <= rule["top"] <= bottom + 1
                and rule["x0"] <= x0 + 1 and rule["x1"] >= x1 - 1):
            groups.setdefault((round(rule["x0"], 1), round(rule["x1"], 1)), []).append(rule)
    return [(left, right, group)
            for (left, right), group in sorted(groups.items(), key=lambda item: -len(item[1]))
            if len(group) >= 3 and not (left >= x0 - 1 and right <= x1 + 1)]


def find_ruled_tables(page: Any, settings: Any = None) -> list[Table]:
    """`page.find_tables(settings)`, for a pdfplumber page or a crop of one."""
    return RuledFinder(page, settings).tables
