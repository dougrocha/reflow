"""What a table is (`TableData`), and the cells, rows and columns that the aligned and scanned
readers build from text lines.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from itertools import combinations
from typing import NamedTuple

from reflow.extract.lines import Line
from reflow.extract.lines import SOFT_HYPHEN
from reflow.model import BBox

# Dot leaders ("Operating forces ............ 8,268"): the leader is cut from the cell text.
LEADER_TAIL = re.compile(r"(?:\s*[.·…_�]){3,}\s*$")


# A cell that is a number: 1,234 / –426 / (12) / 8.43† / 9% / $1,000 / $ (1,000), or a dash for
# "none". A soft hyphen (U+00AD) is the minus sign of some exports. A currency sign may stand
# apart from its figure ("$ 8,426,474").
NUMBER = re.compile(rf"^(?:\$\s?)?[(\[]?[-–—−{SOFT_HYPHEN}+]?\$?\d[\d,]*(?:\.\d+)?%?[)\]]?[*†‡§]?\d?$"
                    rf"|^(?:\$\s?)?[-–—−{SOFT_HYPHEN}]$")


# A value with a note in brackets: "7.54 (7.72±0.16)". The value is what lines up.
NUMBER_WITH_NOTE = re.compile(r"^([-–—−+]?\d[\d,]*(?:\.\d+)?%?)\s*\([^()]*\)$")


# Marks that fill a cell of a checklist grid on their own ("●" under each age it applies to).
CELL_MARKS = frozenset("●○◆✓✔✗✘")  # not boxes: "■ I moved out …" is a form (see analyze.forms)


MIN_GLYPH_WIDTH = 1.5  # a single character narrower than this (points) is a kerning fragment


RIGHT_TOL = 3.0       # numbers that share a right edge within this are one column (points)


LEFT_TOL = 3.0        # labels that share a left edge within this are one column


LABEL_GROUP = 12.0    # label edges this close form one column: indents within a label column


HEADER_TOL = 5.0      # a header may sit a little off the right edge of the numbers below it


ROW_OVERLAP = 0.45    # cells share a row when their centres are this fraction of a line apart


MIN_NUMBER_CELLS = 2  # a numeric column needs this many numbers to count


MIN_FILL = 0.4  # share of a table's cells that hold text or numbers (sparse schedules stay)


class TableMethod(StrEnum):
    """How a table was found; the published `attrs["method"]`."""
    RULED = "ruled"  # pdfplumber lines
    ALIGNED = "aligned"  # text alignment
    CALENDAR = "calendar"  # a printed month (analyze.calendar)
    FORM_GRID = "form-grid"  # a form's boxes, whose labels are in the controls' own boxes


class Bar(NamedTuple):
    """A form's section bar in a table cell: the box and the text of its lines."""
    box: BBox
    text: str


class TableFact(NamedTuple):
    """A review fact about a table; it becomes a Fact on the table's node."""
    code: str
    detail: str
    data: dict


@dataclass
class TableData:
    page: int
    bbox: BBox  # top-left coordinates, like the model
    rows: list[list[str | None]]  # None marks a cell merged into the one on its left
    method: TableMethod = TableMethod.RULED
    header_rows: int = 1  # leading rows that are headers (TH)
    why: str | None = None  # how the table was found, for the review trace
    cells: list[BBox] = field(default_factory=list)  # the boxes of the text lines in its cells
    # A ruled table's cell boxes, laid out like `rows` (None where the grid has no cell there).
    # With them, the lines that no cell holds can be found (see unheld_lines).
    grid: list[list[BBox | None]] = field(default_factory=list)
    # Saturated-colour rules and fills inside a ruled table's box (a chart's colour, chart_grid).
    coloured: int = 0
    # Stroked saturated-colour curves inside it: a chart's data lines (see chart_grid).
    coloured_curves: int = 0
    # The box of the printed text of each cell, laid out like `rows` (None for an empty cell).
    # Only a table that knows its cells' text (a calendar's days) fills it; the table node's
    # cells then carry these boxes.
    boxes: list[list[BBox | None]] = field(default_factory=list)
    caption: str | None = None  # the table's printed title, and its box
    caption_bbox: BBox | None = None
    # By (row, column): a calendar day's status and notes (analyze.calendar).
    days: dict[tuple[int, int], dict] = field(default_factory=dict)
    # By (row, column): the form section bars of the cells (table_nodes.mark_section_bars), and
    # the cells that hold the rest of a bar the grid cut into several.
    bars: dict[tuple[int, int], Bar] = field(default_factory=dict)
    bar_parts: set[tuple[int, int]] = field(default_factory=set)
    facts: list[TableFact] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.method = TableMethod(self.method)

    def has_cell_notes(self, i: int, j: int) -> bool:
        """Whether the cell carries a day, a bar or a bar part."""
        return (i, j) in self.days or (i, j) in self.bars or (i, j) in self.bar_parts


@dataclass
class _Cell:
    line: Line
    text: str
    x0: float
    x1: float  # right edge, leader dots excluded
    top: float
    bottom: float
    numeric: bool

    @property
    def height(self) -> float: return self.bottom - self.top

    @property
    def cy(self) -> float: return (self.top + self.bottom) / 2

    @property
    def cx(self) -> float: return (self.x0 + self.x1) / 2


@dataclass
class _Row:
    cells: list[_Cell]
    kind: str = "prose"  # "table", "sub" (label-only heading), "cont" (wrapped label), "prose"
    extra: list[_Cell] = field(default_factory=list)  # wrapped label lines of this row

    @property
    def top(self) -> float: return min(c.top for c in self.cells + self.extra)

    @property
    def bottom(self) -> float: return max(c.bottom for c in self.cells + self.extra)

    @property
    def height(self) -> float: return max(c.height for c in self.cells)


@dataclass
class _Column:
    kind: str  # "num" (right edges of numbers) or "text" (left edges of labels)
    edges: list[float] = field(default_factory=list)
    cells: list[_Cell] = field(default_factory=list)

    @property
    def lo(self) -> float: return min(c.x0 for c in self.cells)

    @property
    def hi(self) -> float: return max(c.x1 for c in self.cells)


def _ink(text: str) -> float:
    """Rough width of a string in em: dots and spaces are narrow."""
    return sum(0.28 if ch in ". ·…_" else 0.55 for ch in text)


def _cell(line: Line) -> _Cell | None:
    text = " ".join(line.text.split())
    stripped = LEADER_TAIL.sub("", text).strip()
    if not stripped or not any(ch.isalnum() or ch in "–—−-" + SOFT_HYPHEN or ch in CELL_MARKS
                               for ch in stripped):
        return None
    x0, x1 = line.x0, line.x1
    if len(stripped) == 1 and x1 - x0 < MIN_GLYPH_WIDTH:
        return None  # one letter-spaced glyph of a code ("5 2 6"), not a cell of its own
    numeric = bool(NUMBER.match(stripped)) or stripped in CELL_MARKS  # a mark is a value
    if stripped != text:
        # The leader is as wide as its dots: scale the box down to the text that is left.
        x1 = x0 + (x1 - x0) * _ink(stripped) / max(_ink(text), 1e-6)
    elif (m := NUMBER_WITH_NOTE.match(stripped)):
        # "7.54 (7.72±0.16)": a value and its note. The value sets the right edge.
        numeric = True
        x1 = x0 + (x1 - x0) * _ink(m[1]) / max(_ink(stripped), 1e-6)
    return _Cell(line, stripped, x0, round(x1, 2), line.top, line.bottom, numeric)


def _rows(cells: list[_Cell]) -> list[_Row]:
    """Cells on one baseline make a row, in reading order."""
    groups: list[list[_Cell]] = []
    for cell in sorted(cells, key=lambda c: (c.cy, c.x0)):
        for group in groups:
            ref = group[0]
            if abs(cell.cy - ref.cy) <= ROW_OVERLAP * max(cell.height, ref.height):
                group.append(cell)
                break
        else:
            groups.append([cell])
    rows = [_Row(sorted(g, key=lambda c: c.x0)) for g in groups]
    return sorted(rows, key=lambda r: r.top)


def _cluster(values: Iterable[float], tol: float) -> list[list[float]]:
    groups: list[list[float]] = []
    for v in sorted(values):
        if groups and v - groups[-1][-1] <= tol:
            groups[-1].append(v)
        else:
            groups.append([v])
    return groups


def _columns(cells: list[_Cell], years: Sequence[_Cell] = ()) -> list[_Column]:
    """Columns from the edges that repeat: right edges of numbers, left edges of labels. A
    column needs at least two cells. A single figure is a column only under a year label in
    `years` (a schedule's year heading over its one row of figures). Only cells of multi-cell
    rows define columns, so prose lines don't make a column of their own."""
    columns: list[_Column] = []
    num = [c for c in cells if c.numeric]
    for group in _cluster((c.x1 for c in num), RIGHT_TOL):
        members = [c for c in num if group[0] - RIGHT_TOL <= c.x1 <= group[-1] + RIGHT_TOL]
        headed = any(abs(y.x1 - group[-1]) <= HEADER_TOL for y in years)
        if len(members) >= MIN_NUMBER_CELLS or (members and headed):
            columns.append(_Column("num", group, members))
    text = [c for c in cells if not c.numeric]
    labels: list[_Column] = []
    for group in _cluster((c.x0 for c in text), LABEL_GROUP):
        members = [c for c in text if group[0] - 0.01 <= c.x0 <= group[-1] + 0.01]
        if len(members) >= 2:
            labels.append(_Column("text", group, members))
    # Two groups whose spans overlap are one column unless a row holds a cell of each. Label
    # groups that never share a row are one column of centred or ragged labels: they merge.
    merged = True
    while merged:
        merged = False
        for a, b in combinations(labels, 2):
            if _spans_overlap(a, b) and not _share_row(a, b):
                labels.remove(a)
                labels.remove(b)
                labels.append(_Column("text", sorted(a.edges + b.edges), a.cells + b.cells))
                merged = True
                break
    # A group inside another's span that never shares a row with it (a label edge inside a
    # number column: its headings or notes) is dropped; _assign places its cells by their
    # centres. The one with more cells stays, numbers first.
    kept: list[_Column] = []
    for col in sorted(columns + labels, key=lambda col: (col.kind != "num", -len(col.cells))):
        if all(not _spans_overlap(col, k) or _share_row(col, k) for k in kept):
            kept.append(col)
    return sorted(kept, key=lambda col: col.lo)


def _spans_overlap(a: _Column, b: _Column) -> bool:
    return a.hi > b.lo and b.hi > a.lo


def _share_row(a: _Column, b: _Column) -> bool:
    """Whether some row holds a cell of each column: two columns, not one."""
    return any(ca is not cb and abs(ca.cy - cb.cy) <= ROW_OVERLAP * max(ca.height, cb.height)
               for ca in a.cells for cb in b.cells)


def _assign(cell: _Cell, columns: list[_Column]) -> int | None:
    """The column a cell belongs to, by its edges, else by the share of its width it covers."""
    if cell.numeric:
        for i, col in enumerate(columns):
            if col.kind == "num" and any(abs(cell.x1 - e) <= RIGHT_TOL for e in col.edges):
                return i
    for i, col in enumerate(columns):
        if col.kind == "text" and col.edges[0] - LEFT_TOL <= cell.x0 <= col.edges[-1] + LEFT_TOL:
            return i
    for i, col in enumerate(columns):  # a header over numbers, its right edge a little off
        if col.kind == "num" and any(abs(cell.x1 - e) <= HEADER_TOL for e in col.edges):
            return i
    centre = (cell.x0 + cell.x1) / 2
    for i, col in enumerate(columns):  # a centred header or dash: the span its centre falls in
        if col.kind == "num" and col.lo - LEFT_TOL <= centre <= col.hi + LEFT_TOL:
            return i
    best, best_share = None, 0.3
    width = max(cell.x1 - cell.x0, 1e-6)
    for i, col in enumerate(columns):  # otherwise the column whose span covers most of it
        share = max(0.0, min(cell.x1, col.hi) - max(cell.x0, col.lo)) / width
        if share > best_share:
            best, best_share = i, share
    return best


def _looks_numeric(text: str | None) -> bool:
    return bool(text) and bool(NUMBER.match(text.strip()))
