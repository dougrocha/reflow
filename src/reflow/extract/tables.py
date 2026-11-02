"""Table detection, in two ways.

Ruled tables: pdfplumber's "lines" strategy finds tables drawn with a full grid of rules. It is
slow (~6x pypdfium2), so it only runs on candidate pages: pages with enough vector drawing
operations to hold a ruled table. Run it on the normalized copy (see reflow.ingest.load.normalize).

Aligned tables: tables without a full grid (booktabs rules, short underlines, or whitespace
alone). They are found from the text lines: consecutive rows whose cells line up in columns.
Numbers align on their right edge, labels on their left edge, and dot leaders after a label
are ignored. Layout columns of the page are kept apart, so two schedules side by side never
merge into one table.
"""

from __future__ import annotations

import bisect
import math
import re
from collections import Counter
from collections.abc import Iterable, Sequence
from contextlib import ExitStack, closing
from dataclasses import dataclass, field, replace
from itertools import combinations
from pathlib import Path

import pdfplumber
import pypdfium2 as pdfium

from reflow.analyze import geometry
from reflow.extract import Drawing, Line, pagecontent
from reflow.extract.grid import find_ruled_tables
from reflow.leaders import is_contents_entry
from reflow.model import BBox

# A page needs at least this many ruling strokes to be worth checking.
MIN_PATHS = 4

# --- aligned tables ----------------------------------------------------------------------

# Dot leaders ("Operating forces ............ 8,268"): the leader is cut from the cell text.
LEADER_TAIL = re.compile(r"(?:\s*[.·…_�]){3,}\s*$")
# A cell that is a number: 1,234 / –426 / (12) / 8.43† / 9% / $1,000, or a dash for "none".
NUMBER = re.compile(r"^[(\[]?[-–—−+]?\$?\d[\d,]*(?:\.\d+)?%?[)\]]?[*†‡§]?\d?$|^[-–—−]$")
# A value with a note in brackets: "7.54 (7.72±0.16)". The value is what lines up.
NUMBER_WITH_NOTE = re.compile(r"^([-–—−+]?\d[\d,]*(?:\.\d+)?%?)\s*\([^()]*\)$")
MIN_LOSS_SHARE = 0.1  # a ruled table that loses this share of its lines is read again
MIN_MERGED_FIGURES = 3  # a line of this many figures only is a row read as one line
# Marks that fill a cell of a checklist grid on their own ("●" under each age it applies to).
CELL_MARKS = frozenset("●○◆✓✔✗✘")  # not boxes: "■ I moved out …" is a form (see analyze.forms)
MIN_GLYPH_WIDTH = 1.5  # a single character narrower than this (points) is a kerning fragment
RIGHT_TOL = 3.0       # numbers that share a right edge within this are one column (points)
LEFT_TOL = 3.0        # labels that share a left edge within this are one column
LABEL_GROUP = 12.0    # label edges this close form one column: indents within a label column
HEADER_TOL = 5.0      # a header may sit a little off the right edge of the numbers below it
ROW_OVERLAP = 0.45    # cells share a row when their centres are this fraction of a line apart
MAX_HEADING_WORDS = 8  # a label-only row inside a table (a sub-heading) is at most this long
LIST_LABEL = re.compile(r"^(\(?[a-z]{1,3}[.)]|\(?[ivx]{1,4}[.)])\s")  # "a. " or "(iv) "
LIST_NUMBER = re.compile(r"^\d{1,2}[.)]\s")  # "6. " or "12) "
CAPTION = re.compile(r"^(table|figure|fig\.|chart|exhibit)\s*[0-9]", re.I)
MIN_LAYOUT_GUTTER = 6.0  # a gap between layout columns, in points
GUTTER_CROSSINGS = 0.02  # share of lines a layout gutter may be crossed by (rules, strays)
CENTRAL = 0.12        # a layout gutter lies within this share of the page width of its middle
GUTTER_ROUNDING = 0.1  # a gutter may fall this many points short of MIN_LAYOUT_GUTTER (edge rounding)
BAND_GUTTER_DRIFT = 2 * MIN_LAYOUT_GUTTER  # a band's gutter may sit this far from the page's
MIN_ROW_SEGMENTS = 3  # segments on one baseline that make a table row beside a full-width line
MAX_ROW_GAP = 2.5     # rows further apart than this many row heights end a table
MIN_TABLE_ROWS = 3
MIN_WORD_TABLE_ROWS = 5  # a table of words only (no numbers): a header and at least four rows
MIN_NUMBER_CELLS = 2  # a numeric column needs this many numbers to count
MIN_FILL = 0.4  # share of a table's cells that hold text or numbers (sparse schedules stay)
MAX_CELL_WORDS = 8  # average words in a label cell of an unruled table: more is running text
MAX_WRAPPED_SHARE = 0.2  # rows starting mid-sentence, in a table of words
MAX_JUNK_SHARE = 0.2  # cells that are a mark or a fragment, not text or a number
HEADING_MAX_WORDS = 6  # a heading over a table's columns is a label, not a sentence
SENTENCE_BREAK = re.compile(r"[.!?](\s|$)")
MIN_NUMBER_SHARE = 0.4  # ... and to fill this share of the table's rows
# A table with no heading above its figures is kept when this many rows (and this share of its
# rows) open with a budget line code: the rows continue a schedule whose headings are a page back.
MIN_CODED_ROWS = 3
MIN_CODED_SHARE = 0.5
MIN_HEADLESS_YEARS = 3  # a schedule's year columns: actual, then two estimates
# A year heading inside a table's body ("2025 est.", "2023 actual") means two schedules' headings
# have run together: a header-less table of figures is not kept then.
YEAR_HEADING_ANY = re.compile(r"\b(est\.?|actual)(\s|$)", re.I)
YEAR_LABEL = re.compile(r"^(19|20)\d{2}\s+(actual|est\.?|enacted)$", re.I)  # "2023 actual"
CODE_CELL = re.compile(r"^(?!(?:19|20)\d{2}$)\d{4,6}$")  # a budget line code (not a year)


@dataclass
class TableData:
    page: int
    bbox: BBox  # top-left coordinates, like the model
    rows: list[list[str | None]]  # None marks a cell merged into the one on its left
    method: str = "ruled"  # "ruled" (pdfplumber lines) or "aligned" (text alignment)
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
    mismatch: str | None = None  # why the printed cells are not what the table should hold
    # Attrs for the cell at (row, column): a calendar day's status and notes (analyze.calendar).
    cell_attrs: dict[tuple[int, int], dict] = field(default_factory=dict)
    # Review facts about the table, as (code, detail, data) (analyze.calendar).
    facts: list[tuple[str, str, dict]] = field(default_factory=list)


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


def _figure_width(text: str) -> float:
    """Width of a figure in em, between a proportional and a Helvetica-like font: digits are
    wider than the commas and points between them."""
    return sum(0.26 if ch in ".,%" else 0.53 for ch in text)


def _cell(line: Line) -> _Cell | None:
    text = " ".join(line.text.split())
    stripped = LEADER_TAIL.sub("", text).strip()
    if not stripped or not any(ch.isalnum() or ch in "–—−-" or ch in CELL_MARKS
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


def _layout_gutter(lines: Sequence[Line], width: float) -> tuple[float, float] | None:
    """The gap between the page's two layout columns: a central strip that (almost) no line
    crosses, with lines on both sides. A table never spans it."""
    if not lines or width <= 0:
        return None
    n = int(width) + 2
    cover = [0] * (n + 2)
    for line in lines:
        # A unit cell counts as crossed only when the line covers more than half of it, so a
        # line that overhangs a gap by a hundredth of a point does not close the gap.
        first = max(0, math.floor(line.x0 - 0.5) + 1)
        end = min(n, math.ceil(line.x1 - 0.5))
        if first < end:
            cover[first] += 1
            cover[end] -= 1
    allowed = max(1, round(GUTTER_CROSSINGS * len(lines)))
    best: tuple[float, float] | None = None
    level, start = 0, None
    for x in range(n + 1):
        level += cover[x]
        if level <= allowed:
            if start is None:
                start = x
            continue
        if start is not None:
            lo, hi = start, x
            start = None
            # The cover array works in whole points; the gap's real edges are the nearest
            # line ends on each side, so a 6 pt gutter is not measured as 5.
            left_ends = [l.x1 for l in lines if l.x1 <= lo + 0.5]
            right_starts = [l.x0 for l in lines if l.x0 >= hi - 0.5]
            if len(left_ends) < 5 or len(right_starts) < 5:
                continue
            right = [l for l in lines if l.x0 >= hi - 0.5]
            if sum(_marks_only(l.text) for l in right) > 0.5 * len(right):
                continue  # marks beside labels ("● ● ●"): a checklist's columns, not the page's
            lo_f, hi_f = max(left_ends), min(right_starts)
            mid = (lo_f + hi_f) / 2
            if hi_f - lo_f >= MIN_LAYOUT_GUTTER - GUTTER_ROUNDING and abs(mid - width / 2) <= CENTRAL * width:
                if best is None or abs(mid - width / 2) < abs((best[0] + best[1]) / 2 - width / 2):
                    best = (lo_f, hi_f)  # the gap nearest the middle of the page
    return best


def _marks_only(text: str) -> bool:
    words = text.split()
    return bool(words) and all(w in CELL_MARKS for w in words)


def _split_at(lines: list[Line], gutter: tuple[float, float]) -> list[list[Line]]:
    mid = (gutter[0] + gutter[1]) / 2
    return [[l for l in lines if (l.x0 + l.x1) / 2 < mid],
            [l for l in lines if (l.x0 + l.x1) / 2 >= mid]]


def _crosses_centre(line: Line, width: float) -> bool:
    """A line that runs across the whole strip where a layout gutter may lie (see CENTRAL):
    a full-width table row or caption. No gutter in that strip can lie under it."""
    return line.x0 <= width * (0.5 - CENTRAL) and line.x1 >= width * (0.5 + CENTRAL)


def _layout_regions(lines: list[Line], width: float) -> list[list[Line]]:
    """The layout columns of the page. A page-wide gutter splits it in two. Without one, a
    full-width line with no line beside it (a caption, a full-width paragraph line) ends a
    band of the page, and each band is split at the gutter found within it, if it has one.
    Full-width table rows have cells beside them, so they stay in their band; where a band
    is split, a row goes to the side its left edge is on, with its labels."""
    gutter = _layout_gutter(lines, width)
    if gutter is not None:
        return _split_at(lines, gutter)
    full = [l for l in lines if _crosses_centre(l, width)]
    # A full-width line of a table (a row the extractor read as one line, under a row of
    # cells) is not a band's end: it stays with its rows. A caption always ends a band.
    ends = [l for l in full if not any(o is not l and o.top < l.bottom and o.bottom > l.top
                                       for o in lines)
            and (CAPTION.match(l.text.strip()) or not _beside_row(l, lines))]
    if not ends:
        return [lines]
    ends_ids = {id(l) for l in ends}
    bottoms = sorted(l.bottom for l in ends)
    bands: dict[int, list[Line]] = {}
    for l in lines:
        if id(l) not in ends_ids:
            bands.setdefault(bisect.bisect_right(bottoms, l.top), []).append(l)
    # The layout columns are the same down the page: the band with most lines sets the
    # gutter, and a band whose gutter lies elsewhere is one column (a gap between a table's
    # stub labels and its figures, ResNet Table 9: the table rows are all the band holds).
    gutters = {k: _layout_gutter(band, width) for k, band in bands.items()}
    found = [k for k, g in gutters.items() if g is not None]
    page_mid = None
    if found:
        g = gutters[max(found, key=lambda k: len(bands[k]))]
        page_mid = (g[0] + g[1]) / 2
    regions = [ends]
    for k, band in bands.items():
        gutter = gutters[k]  # table rows across the band count as crossings
        if gutter is None or abs((gutter[0] + gutter[1]) / 2 - page_mid) > BAND_GUTTER_DRIFT:
            regions.append(band)
        else:
            mid = (gutter[0] + gutter[1]) / 2
            regions += [[l for l in band if l.x0 < mid], [l for l in band if l.x0 >= mid]]
    return regions


def _beside_row(line: Line, lines: list[Line]) -> bool:
    """Whether a row of MIN_ROW_SEGMENTS segments on one baseline lies within a line height
    above or below `line`, under its span: the line is a row of that table."""
    near = [o for o in lines if o is not line and o.x0 < line.x1 and o.x1 > line.x0
            and (0 <= line.top - o.bottom <= NEIGHBOUR_GAP * line.height
                 or 0 <= o.top - line.bottom <= NEIGHBOUR_GAP * line.height)]
    for o in near:
        same = [p for p in near if abs((p.top + p.bottom) - (o.top + o.bottom)) / 2
                <= ROW_OVERLAP * max(p.height, o.height)]
        if len(same) >= MIN_ROW_SEGMENTS:
            return True
    return False


def aligned_tables(page: int, lines: Sequence[Line], width: float = 0.0,
                   rules: Sequence[BBox] = ()) -> list[TableData]:
    """Tables found from text alignment alone: one per run of aligned rows, in each layout
    column of the page. `lines` are the page's text lines, artifacts removed; `width` is the
    page width (0 to keep the page as one layout column). `rules` are the boxes of the page's
    ruling strokes: a table of words only (no numbers) counts when rules frame it."""
    usable = [l for l in lines if l.text.strip() and not l.rotated]
    tables, held = ocr_grid_tables(page, usable)
    usable = [l for l in usable if id(l) not in held]  # the grid's lines are not read twice
    for region in _layout_regions(usable, width):
        tables += _region_tables(page, region, rules, width)
    return tables


# --- grids of scanned words ---------------------------------------------------------------
#
# A scanned table has no vector rules and no figures to frame it, and its OCR rows are skewed:
# the cells of one row sit on baselines a few points apart, and the rows pack tighter than the
# lines are tall. Rows from baselines alone then split or fuse. The first column of such a
# table is a stub of labels that repeat on one left edge, one per row: each stub label anchors
# a row, and every other cell joins the row of the nearest label. A header, which may be split
# over several lines, sits just above the first row.

MIN_GRID_ROWS = 3  # stub labels (rows) that make a grid of scanned words
MIN_GRID_COLS = 4  # columns, the stub included
GRID_FILL = 0.7  # share of the body cells that hold text
GRID_COLUMN_SHARE = 0.6  # a column of the grid has a cell in this share of the rows
GRID_HEADER_GAP = 1.0  # header lines closer than this many line heights are one header
GRID_BODY_GAP = 1.6  # ... and the header lies this close above the first row
GRID_ROW_SPLIT = 0.4  # a clear band this tall (line heights) between lines is a header-row break
GRID_SKEW = 0.6  # a column's cells sit this close (line heights, on average) to their row's label
GRID_SENTENCES = 0.3  # share of the cells that may be sentences before the grid is prose
MAX_GRID_ROWS = 80  # a stub longer than this is not read (keeps the work per page small)
MAX_GRID_STUBS = 12  # stub columns tried on one page
RULE_TAIL = re.compile(r"^(.*_)\s+([^\s_][^_]{0,13})$")  # "foot ____ ft": a cell, a rule, a cell
SENTENCE_END = re.compile(r"\w[.!?]$")
SECTION_TITLE = re.compile(r"^\d+[.)]\s")
GRID_EMPTY_ROW = 0.5  # cost of a row a column leaves empty, in row pitches
GRID_FAR_ROWS = 3.0  # an end label this many pitches from the rest is not a row
GRID_COLUMN_TOL = 6.0  # cell left edges this close are one column
GRID_LABELLED = 0.6  # share of the columns the header must name
MAX_GRID_HEADER_WORDS = 4  # a header cell is a label, not a sentence
HYPHEN_END = re.compile("[-­]$")
RULE_RUNS = re.compile(r"\s*(?:_\s*){2,}|\s*-{3,}\s*")  # leader fragments left inside a cell


def ocr_grid_tables(page: int, lines: Sequence[Line]) -> tuple[list[TableData], set[int]]:
    """Tables of words found in scanned text (OCR lines) by their stub column, with the ids of
    the lines they hold. Only OCR text is read this way: a text layer that was typeset has
    its own alignment to go by, and aligned words there are prose until a rule frames them."""
    origin: dict[int, int] = {}  # a piece cut from a fused line → the line it came from
    work: list[Line] = []
    for l in lines:
        pieces = _cut_rule_tail(l) if l.ocr and not l.rotated else [l]
        origin.update({id(p): id(l) for p in pieces})
        work += pieces
    cells = [c for l in work if l.ocr and not l.rotated and (c := _cell(l)) is not None
             and any(ch.isalnum() for ch in c.text)]
    if len(cells) < MIN_GRID_ROWS * MIN_GRID_COLS:
        return [], set()
    tables: list[TableData] = []
    held: set[int] = set()
    for stubs in _stub_columns(cells):
        free = [c for c in cells if id(c.line) not in held]
        stubs = [s for s in stubs if id(s.line) not in held]
        if len(stubs) < MIN_GRID_ROWS:
            continue
        found = _ocr_grid(page, stubs, free, work)
        if found is not None:
            table, used = found
            tables.append(table)
            held |= {origin[i] for i in used}
    return tables, held


def _cut_rule_tail(line: Line) -> list[Line]:
    """An OCR line that ends in a short token after a rule of underscores ("foot (or mile)
    _____ ____ ft (or mi)") is two cells: the scan's cell rule and then the next cell. The
    cut is by the text's width. The line is cut only for the grid reading; a line that ends
    up in no grid stays whole in the text."""
    m = RULE_TAIL.match(line.text.strip())
    if m is None or len(m[2].split()) > 3:
        return [line]
    run = re.search(r"[_\s]+$", m[1])
    if run is None or run[0].count("_") < 3:
        return [line]
    text = line.text.strip()
    x = line.x0 + (line.x1 - line.x0) * _ink(m[1] + " ") / max(_ink(text), 1e-6)
    return [replace(line, bbox=(line.x0, line.top, round(x, 2), line.bottom), text=m[1]),
            replace(line, bbox=(round(x, 2), line.top, line.x1, line.bottom), text=m[2])]


def _stub_columns(cells: list[_Cell]) -> list[list[_Cell]]:
    """Groups of text cells on one left edge, at least MIN_GRID_ROWS of them, left to right."""
    text = sorted((c for c in cells if not c.numeric), key=lambda c: c.x0)
    groups: list[list[_Cell]] = []
    for c in text:
        if groups and c.x0 - groups[-1][-1].x0 <= LEFT_TOL:
            groups[-1].append(c)
        else:
            groups.append([c])
    # Few stub columns are tried, the longest first, so a page of scattered text stays cheap.
    big = sorted((g for g in groups if len(g) >= MIN_GRID_ROWS), key=len, reverse=True)
    return [sorted(g, key=lambda c: c.cy)
            for g in sorted(big[:MAX_GRID_STUBS], key=lambda g: g[0].x0)]


def _median(values: Sequence[float]) -> float:
    ordered = sorted(values)
    mid = len(ordered) // 2
    return ordered[mid] if len(ordered) % 2 else (ordered[mid - 1] + ordered[mid]) / 2


def _joined(cells: Iterable[_Cell]) -> str:
    """The text of cells read top to bottom, a word cut at a line end ("Abbrevia-" over "tion")
    mended, leader fragments dropped."""
    text = ""
    for c in sorted(cells, key=lambda c: (round(c.cy / 4), c.x0)):
        part = RULE_RUNS.sub(" ", c.text).strip()
        if not part:
            continue
        if text and HYPHEN_END.search(text) and part[:1].islower():
            text = HYPHEN_END.sub("", text) + part
        else:
            text = f"{text} {part}".strip()
    return text


def _trim_stubs(stubs: list[_Cell]) -> list[_Cell]:
    """A title or a note on the stub's left edge, far above or below the labels (more than
    GRID_FAR_ROWS times their usual pitch, and several lines), is not one of them."""
    stubs = list(stubs)
    while len(stubs) > MIN_GRID_ROWS:
        for end, near in ((0, 1), (-1, -2)):
            rest = stubs[1:] if end == 0 else stubs[:-1]
            pitch = [b.cy - a.cy for a, b in zip(rest, rest[1:])]
            gap = abs(stubs[near].cy - stubs[end].cy)
            if gap > GRID_FAR_ROWS * max(_median(pitch), stubs[end].height):
                del stubs[end]
                break
        else:
            return stubs
    return stubs


def _ocr_grid(page: int, stubs: list[_Cell], cells: list[_Cell], lines: Sequence[Line]
              ) -> tuple[TableData, set[int]] | None:
    stubs = _trim_stubs(stubs)
    if len(stubs) > MAX_GRID_ROWS:
        return None
    height = _median([c.height for c in stubs])
    pitch = [b.cy - a.cy for a, b in zip(stubs, stubs[1:])]
    if min(pitch) < 0.6 * height:
        return None  # labels that overlap vertically are not one per row
    step = min(_median(pitch), 2.5 * height)
    bounds = [(a.cy + b.cy) / 2 for a, b in zip(stubs, stubs[1:])]
    first, last = stubs[0].cy - 0.5 * step, stubs[-1].cy + 0.75 * step
    edge = max(s.x0 for s in stubs) + LEFT_TOL
    stub_ids = {id(s.line) for s in stubs}
    body = [c for c in cells if id(c.line) not in stub_ids and c.x0 > edge
            and first <= c.cy <= last]
    if not body:
        return None
    # The columns right of the stub: cells on one left edge, in a fair share of the rows.
    body.sort(key=lambda c: c.x0)
    groups: list[list[_Cell]] = []
    for c in body:
        if groups and c.x0 - groups[-1][-1].x0 <= GRID_COLUMN_TOL:
            groups[-1].append(c)
        else:
            groups.append([c])
    need = max(MIN_GRID_ROWS, math.ceil(GRID_COLUMN_SHARE * len(stubs)))
    columns = [g for g in groups
               if len({bisect.bisect(bounds, c.cy) for c in g}) >= need]
    if len(columns) + 1 < MIN_GRID_COLS:
        return None
    spans = [(min(s.x0 for s in stubs), _median([s.x1 for s in stubs]))] + [
        (_median([c.x0 for c in g]), _median([c.x1 for c in g])) for g in columns]
    starts = [lo for lo, _ in spans]

    def column_of(x0: float) -> int:  # the last column that starts at or left of the cell
        return max(0, bisect.bisect(starts, x0 + GRID_COLUMN_TOL) - 1)

    grid: list[list[list[_Cell]]] = [[[] for _ in spans] for _ in stubs]
    for i, s in enumerate(stubs):
        grid[i][0].append(s)
    by_column: list[list[_Cell]] = [[] for _ in spans]
    for c in body:
        by_column[column_of(c.x0)].append(c)
    if by_column[0]:
        return None  # text between the stub and its first column belongs to no cell
    for k in range(1, len(spans)):
        placed = _place_column(by_column[k], stubs, step)
        if placed is None:
            return None  # a cell far from every row, or rows it cannot fill: the rows are not read
        if placed and sum(abs(c.cy - stubs[i].cy) for c, i in placed) / len(placed) \
                > GRID_SKEW * height:
            return None  # the column does not follow the rows of the stub
        for c, i in placed:
            grid[i][k].append(c)
    rows: list[list[str | None]] = [[_joined(cs) for cs in row] for row in grid]
    filled = sum(1 for row in rows for t in row if t)
    if filled < GRID_FILL * len(rows) * len(spans):
        return None  # mostly empty: text blocks side by side, not a table
    words = [len(t.split()) for row in rows for t in row if t]
    if sum(words) / len(words) > MAX_CELL_WORDS:
        return None
    full = [t for row in rows for t in row if t]
    if sum(1 for t in full if SENTENCE_END.search(t) and len(t.split()) >= 2) \
            > GRID_SENTENCES * len(full):
        return None  # cells that end like sentences: columns of prose

    head = _grid_header(cells, grid, spans, edge - LEFT_TOL, height)
    if head is None:
        return None
    header_rows, header_cells = head
    body_cells = [c for row in grid for cs in row for c in cs]
    used = {id(c.line) for c in body_cells + header_cells}
    boxes = [c.line.bbox for c in body_cells + header_cells]
    bbox = (min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes))
    for l in lines:  # a line with text inside the box that no cell holds would vanish
        cx, cy = (l.x0 + l.x1) / 2, (l.top + l.bottom) / 2
        if id(l) not in used and bbox[0] <= cx <= bbox[2] and bbox[1] <= cy <= bbox[3] \
                and any(ch.isalnum() for ch in l.text):
            return None
    grid_rows = header_rows + rows
    why = (f"scanned words in columns: {len(grid_rows)} rows × {len(spans)} columns, "
           f"{len(header_rows)} header rows, rows anchored on the labels at x {starts[0]:g}")
    return (TableData(page, tuple(round(v, 2) for v in bbox), grid_rows, method="aligned",
                      header_rows=len(header_rows), cells=boxes, why=why), used)


def _place_column(cells: list[_Cell], stubs: list[_Cell], reach: float
                  ) -> list[tuple[_Cell, int]] | None:
    """The row of each cell of one column, in order down the column, each within `reach` of
    its row's label. Skew moves a cell off its row's baseline, so the nearest label is not
    always its row; the order down the column is the surer guide. Rows never run backwards
    down a column, and each row left empty costs GRID_EMPTY_ROW of a row pitch, so a cell
    that sits between two rows goes where it leaves no gap. None when no assignment keeps
    every cell within reach: the rows cannot be told apart, and the table is not read."""
    cells = sorted(cells, key=lambda c: c.cy)
    n, r = len(cells), len(stubs)
    if n == 0:
        return []
    inf = math.inf
    gap = GRID_EMPTY_ROW * reach

    def cost(i: int, j: int) -> float:
        d = abs(cells[i].cy - stubs[j].cy)
        return d if d <= reach else inf

    best = [[inf] * r for _ in range(n)]
    came = [[-1] * r for _ in range(n)]
    for j in range(r):
        best[0][j] = cost(0, j) + gap * j
    for i in range(1, n):
        for j in range(r):
            here = cost(i, j)
            if here == inf:
                continue
            for pj in range(j + 1):
                skipped = j - pj - 1 if pj < j else 0
                total = best[i - 1][pj] + here + gap * skipped
                if total < best[i][j]:
                    best[i][j], came[i][j] = total, pj
    j = min(range(r), key=lambda j: best[n - 1][j] + gap * (r - 1 - j))
    if best[n - 1][j] == inf:
        return None
    rows = [0] * n
    for i in range(n - 1, -1, -1):
        rows[i] = j
        j = came[i][j]
    return list(zip(cells, rows))


def _grid_header(cells: list[_Cell], grid: list[list[list[_Cell]]],
                 spans: list[tuple[float, float]], left: float, height: float
                 ) -> tuple[list[list[str | None]], list[_Cell]] | None:
    """The header lines above the first row, as header rows: lines that touch or nearly touch
    in a chain upward from the first row, each short and over the columns. Lines are cut into
    rows where a clear band lies between them; a line of a row that is not the last spans from
    its column to the one before the next line's (a group heading, "Metric" over its unit and
    abbreviation); the last row names the columns, the lines of one column joined. None when
    that row names too few columns."""
    held = {id(c.line) for row in grid for cs in row for c in cs}
    first = min(c.top for cs in grid[0] for c in cs)
    right = max(c.x1 for row in grid for cs in row for c in cs) + 3 * LEFT_TOL
    # A header may run past its column, up to where the next one starts.
    starts = [lo for lo, _ in spans]
    reach = list(zip(starts, starts[1:] + [right]))
    above = sorted((c for c in cells if id(c.line) not in held and c.bottom <= first + 0.3 * c.height
                    and c.cx >= left and c.x0 <= right
                    and any(c.x1 >= lo - LEFT_TOL and c.x0 <= hi for lo, hi in reach)),
                   key=lambda c: -c.bottom)
    chain: list[_Cell] = []
    top = first
    for c in above:
        limit = GRID_BODY_GAP if not chain else GRID_HEADER_GAP
        if top - c.bottom > limit * max(c.height, height) \
                or len(c.text.split()) > MAX_GRID_HEADER_WORDS \
                or (SENTENCE_END.search(c.text) and len(c.text.split()) >= 2) \
                or SECTION_TITLE.match(c.text):
            break  # a sentence or a numbered title ends the header
        chain.append(c)
        top = min(top, c.top)
    if not chain:
        return None
    chain.sort(key=lambda c: (c.top, c.x0))
    bands: list[list[_Cell]] = []
    reach = 0.0
    for c in chain:
        if bands and c.top - reach < GRID_ROW_SPLIT * c.height:
            bands[-1].append(c)
            reach = max(reach, c.bottom)
        else:
            bands.append([c])
            reach = c.bottom

    def column_at(c: _Cell) -> int:
        def gap(k: int) -> float:
            lo, hi = spans[k]
            return max(lo - c.cx, c.cx - hi, 0.0)
        return min(range(len(spans)), key=lambda k: (gap(k), abs(c.cx - sum(spans[k]) / 2)))

    out: list[list[str | None]] = []
    for n, band in enumerate(bands):
        row: list[str | None] = [""] * len(spans)
        by: dict[int, list[_Cell]] = {}
        for c in band:
            by.setdefault(column_at(c), []).append(c)
        ks = sorted(by)
        for i, k in enumerate(ks):
            row[k] = _joined(by[k])
            if n < len(bands) - 1:  # a group heading spans up to the next heading's column
                end = ks[i + 1] if i + 1 < len(ks) else len(spans)
                for j in range(k + 1, end):
                    row[j] = None
        out.append(row)
    if sum(1 for t in out[-1] if t) < GRID_LABELLED * len(spans):
        return None
    return out, chain


YEAR = re.compile(r"^(19|20)\d{2}$")
YEAR_HEADING = re.compile(r"^(actual|est\.?|enacted)\b", re.I)  # a column heading, "2024 est." over "est."
CODE_START = re.compile(r"^(\d{3,6})\s+(?=\S)")  # budget line codes: "0799 Total direct …"
CODE_COLUMN_TOL = 2.0  # codes this close to one left edge are one code column


def _split_codes(lines: list[Line]) -> list[Line]:
    """A line that starts with a row code ("0799 Total direct obligations") gets the code split
    off as its own segment, when several lines start with codes at the same left edge."""
    starts = [l for l in lines if CODE_START.match(" ".join(l.text.split()))]
    edges = [e for group in _cluster((l.x0 for l in starts), CODE_COLUMN_TOL)
             if len(group) >= 3 for e in group]
    if not edges:
        return lines
    out: list[Line] = []
    for line in lines:
        m = CODE_START.match(" ".join(line.text.split()))
        if m and YEAR_HEADING.match(" ".join(line.text.split())[m.end():]):
            m = None  # "2023 actual": a column heading, not a row code
        if m and not " ".join(line.text.split())[m.end():][:1].isupper():
            m = None  # "1992 and beyond …", "504 very low-income": running text, not a row
        if m and any(abs(line.x0 - e) <= CODE_COLUMN_TOL for e in edges):
            code = m.group(1)
            x1 = round(line.x0 + 0.56 * len(code) * line.size, 2)
            rest = " ".join(line.text.split())[m.end():]
            out.append(replace(line, bbox=(line.x0, line.top, x1, line.bottom), text=code))
            out.append(replace(line, bbox=(min(line.x1, x1 + 0.3 * line.size), line.top,
                                           line.x1, line.bottom), text=rest))
        else:
            out.append(line)
    return out


# A footnote flag standing for a missing figure: "N" (not available), "X", "NA", "S".
FLAG = re.compile(r"^[A-Z]{1,2}$")


def _split_merged(lines: list[Line], minimum: int = MIN_MERGED_FIGURES,
                  flags: bool = False) -> list[Line]:
    """A line that holds a row's figures only ("5,131.6 6,126.9 5,362.2"), or a checklist's marks
    only ("● ● ●"): the extractor ran the columns of the row together. It is cut into one line per figure. Each figure is as wide as
    its characters; the gaps between them share what is left of the line's width."""
    out: list[Line] = []
    for line in lines:
        words = line.text.split()
        marks = len(words) >= 2 and all(w in CELL_MARKS for w in words)  # "● ● ●"
        if not marks and (len(words) < minimum or line.rotated or not all(
                NUMBER.match(w) or (flags and FLAG.match(w)) for w in words)
                or not any(NUMBER.match(w) for w in words)):
            out.append(line)
            continue
        widths = [_figure_width(w) * line.size for w in words]
        gap = (line.x1 - line.x0 - sum(widths)) / (len(words) - 1)
        if gap < 0.5 * line.size:  # no room for column gaps: one figure per word is a guess
            out.append(line)
            continue
        x = line.x0
        for word, w in zip(words, widths):
            out.append(replace(line, bbox=(round(x, 2), line.top, round(x + w, 2), line.bottom),
                               text=word))
            x += w + gap
    return out


# Glyph widths in thousandths of an em, a serif (Times) and a sans (Helvetica) face: the width
# of a word in a line whose only known geometry is its box and its size. A face of the same
# kind is close enough for the room between words to be told from the words themselves.
def _widths(table: dict[int, str]) -> dict[str, int]:
    return {ch: w for w, chars in table.items() for ch in chars}


_SERIF = _widths({
    250: " ,.", 278: "/:;ijlt\\", 333: "!'()-I[]`fr’‘", 389: "Js", 444: "?acez“”", 469: "^",
    480: "{}", 500: "#$*0123456789_bdghknopquvxy–†‡", 541: "~", 556: "FPST", 564: "+<=>×±",
    611: "ELTZ", 667: "BCR", 722: "ADGHKNOQUVXYw", 778: "&m", 833: "%", 889: "M", 921: "@",
    944: "W", 1000: "—…"})
_SANS = _widths({
    222: "'ijl`’‘", 260: "|", 278: " !,./:;I[]\\ft", 333: "()-r“”", 334: "{}", 355: '"',
    389: "*", 469: "^", 500: "Jcksvxyz", 556: "#$?0123456789_abdeghnopqu–", 584: "+<=>~×±",
    611: "FTZ", 667: "&ABEKPSVXY", 722: "CDHNRUw", 778: "GOQ", 833: "Mm", 889: "%",
    944: "W", 1000: "—…", 1015: "@"})
SANS_FONT = re.compile(r"arial|helvetica|verdana|calibri|sans|univers|frutiger|myriad|segoe|"
                       r"tahoma|gothic|futura|optima", re.I)
CUT_TOL = 0.4  # line heights: a piece of a cut line may miss its column's cell by this much
STACK_TOL = 2.0  # points: two header lines stacked on one centre line up this closely
NEIGHBOUR_GAP = 1.0  # rows this many line heights apart are neighbours in one table


def _word_widths(line: Line) -> tuple[list[str], list[float], float]:
    """The words of a line, the width of each in points from the glyph widths of a serif or
    sans face at the line's size, and the width of a space (the extractor keeps no glyph
    positions). A face wider than the table (bold) can only make a line look more spaced
    than it is, so the widths are scaled down when they overrun the line's box."""
    widths = _SANS if SANS_FONT.search(line.font or "") else _SERIF
    default = 556 if widths is _SANS else 500
    words = line.text.split()
    scale = line.size / 1000
    ws = [sum(widths.get(ch, default) for ch in word) * scale for word in words]
    space = widths[" "] * scale
    ink = sum(ws) + (len(words) - 1) * space
    if ink > line.x1 - line.x0 > 0:
        shrink = (line.x1 - line.x0) / ink
        ws, space = [w * shrink for w in ws], space * shrink
    return words, ws, space


MIN_COLUMN_GAP = 0.3  # em: the room a cut claims beyond a space between its words
MAX_GROUPINGS = 3000  # ways to group a line's words into pieces that are worth trying


def _group_words(line: Line, cells: list[_Cell], tol: float
                 ) -> list[tuple[str, float, float]] | None:
    """The words of a line grouped into one piece per cell of `cells` (a neighbouring row's
    cells inside the line's span, left to right), each piece with the box it is placed in.
    The line must have room for the column gaps: its box less its glyphs and one space per
    word boundary leaves MIN_COLUMN_GAP em per cut, else its words are one phrase with
    ordinary spaces ("COCO trainval" over two columns is one heading). Among the groupings,
    the one whose pieces sit nearest the centres of their cells wins; a piece must overlap
    its cell, and pieces never close up tighter than a space. The first piece starts at the
    line's left edge and the last ends at its right edge. None when no grouping fits."""
    words, ws, space = _word_widths(line)
    n, m = len(words), len(cells)
    if n < m or m < 2:
        return None
    room = (line.x1 - line.x0) - sum(ws) - (n - 1) * space
    if room < (m - 1) * MIN_COLUMN_GAP * line.size:
        return None
    if math.comb(n - 1, m - 1) > MAX_GROUPINGS:
        return None
    best: tuple[float, list[tuple[str, float, float]]] | None = None
    for cuts in combinations(range(1, n), m - 1):
        bounds = [0, *cuts, n]
        pieces: list[tuple[str, float, float]] = []
        cost, end = 0.0, line.x0 - space
        for k in range(m):
            a, b = bounds[k], bounds[k + 1]
            width = sum(ws[a:b]) + (b - a - 1) * space
            cell = cells[k]
            if k == 0:
                x0 = line.x0
            elif k == m - 1:
                x0 = line.x1 - width
                if x0 < end + space - tol:
                    pieces = []
                    break
            else:
                x0 = max(cell.cx - width / 2, end + space)
            if x0 + width <= cell.x0 - tol or x0 >= cell.x1 + tol:
                pieces = []
                break  # the piece misses its cell
            cost += abs(x0 + width / 2 - cell.cx)
            pieces.append((" ".join(words[a:b]), x0, x0 + width))
            end = x0 + width
        if pieces and (best is None or cost < best[0]):
            best = (cost, pieces)
    return best[1] if best else None


def _neighbours(rows: list[_Row], i: int) -> bool:
    """Whether a row of one cell sits between two rows of several cells, close enough above
    and below to be a line of their table (not a line of text under it)."""
    row = rows[i]
    above = rows[i - 1] if i else None
    below = rows[i + 1] if i + 1 < len(rows) else None
    close = NEIGHBOUR_GAP * row.height
    return (above is not None and below is not None and len(above.cells) >= 2
            and len(below.cells) >= 2 and row.top - above.bottom <= close
            and below.top - row.bottom <= close)


MIN_STRICT_CELLS = 6  # cells a lone line must fall into when only one row of cells is near


def _cut_cell(cell: _Cell, rows: list[_Row], i: int, strict: bool,
              tops: list[float] | None = None, bottoms: list[float] | None = None
              ) -> list[_Cell] | None:
    """A cell of several words cut into the columns of a neighbouring row: one piece per cell
    of that row inside this cell's span (see _group_words). The rows nearby are tried from
    the one with most cells inside the span, nearest first. With `strict` (a line on its own
    next to one row of cells, which may be text under a table), the row must have
    MIN_STRICT_CELLS cells inside the span and each piece must be of the kind of the cell it
    falls into (a figure under a figure, words under words). None when nothing cuts.
    `tops` and `bottoms` are the rows' own (a row's top and bottom are a min and a max over
    its cells; _split_glued keeps them for the whole pass)."""
    if len(cell.text.split()) < 2 or CAPTION.match(cell.text):
        return None
    tol = CUT_TOL * cell.height
    if tops is None or bottoms is None:
        tops, bottoms = [r.top for r in rows], [r.bottom for r in rows]
    reach = 3 * cell.height
    low, high = bottoms[i] + reach, tops[i] - reach
    near = [j for j in range(len(rows)) if j != i and tops[j] <= low and bottoms[j] >= high]
    candidates = []
    for j in near:
        inside = [c for c in rows[j].cells if cell.x0 < c.cx < cell.x1
                  and c.x1 - c.x0 < cell.x1 - cell.x0]
        if len(inside) >= (MIN_STRICT_CELLS if strict else 2) \
                and all(b.x0 > a.x1 for a, b in zip(inside, inside[1:])):
            candidates.append((-len(inside), abs(rows[j].top - rows[i].top), inside))
    for _, _, inside in sorted(candidates, key=lambda c: c[:2]):
        grouped = _group_words(cell.line, inside, tol)
        if grouped is None:
            continue
        pieces = [p for text, x0, x1 in grouped if (p := _cell(replace(
            cell.line, bbox=(round(x0, 2), cell.top, round(x1, 2), cell.bottom), text=text)))]
        if len(pieces) == len(grouped) and not (
                strict and any(p.numeric != c.numeric for p, c in zip(pieces, inside))):
            return pieces
    return None


def _split_glued(rows: list[_Row]) -> list[_Row]:
    """Cells the extractor ran together across columns ("RPN+RCNN ResNet-101 dense", "# layers
    # params", "mAP areo bike" over three columns of figures), cut at the columns of the rows
    around them (see _cut_cell). A cell of a row with other cells is always a candidate; a
    line on its own only between two rows of cells, or next to one when its pieces match that
    row's cells in kind. Cutting one cell can expose the columns another needs, so this
    repeats until nothing changes."""
    for _ in range(4):
        changed = False
        tops, bottoms = [r.top for r in rows], [r.bottom for r in rows]
        for i, row in enumerate(rows):
            if len(row.cells) == 1:
                if _neighbours(rows, i):
                    strict = False
                elif any(len(rows[j].cells) >= 2 and abs(rows[j].top - row.top) <= 2.5 * row.height
                         for j in (i - 1, i + 1) if 0 <= j < len(rows)):
                    strict = True
                else:
                    continue
            else:
                strict = False
            cells: list[_Cell] = []
            for cell in row.cells:
                pieces = _cut_cell(cell, rows, i, strict, tops, bottoms)
                if pieces:
                    changed = True
                    cells += pieces
                else:
                    cells.append(cell)
            row.cells = sorted(cells, key=lambda c: c.x0)
            tops[i], bottoms[i] = row.top, row.bottom
        if not changed:
            break
    return rows


def _merge_stacked(rows: list[_Row]) -> list[_Row]:
    """Two-line column headings: a row of labels over a second row of labels, each label
    centred on the one above it ("LOC" over "method", "LOC error" over "on GT CLS"). The two
    rows are one header row, each label joined to the one under it; a label on its own
    centred between the two lines ("testing") belongs to it too. Only the first two such rows
    of a block merge: a third row that lines up the same way is a table of centred words,
    which stays as it is."""
    out: list[_Row] = []
    i = 0
    while i < len(rows):
        a = rows[i]
        pair = _stacked_pair(rows, i) if len(a.cells) >= 2 else None
        if pair is None:
            out.append(a)
            i += 1
            continue
        j, between = pair
        b = rows[j]
        cells = []
        for ca, cb in zip(a.cells, b.cells):
            box = (min(ca.x0, cb.x0), ca.top, max(ca.x1, cb.x1), cb.bottom)
            joined = _cell(replace(ca.line, bbox=box, text=f"{ca.text} {cb.text}"))
            cells.append(joined if joined is not None else ca)
        cells += [c for k in between for c in rows[k].cells]
        out.append(_Row(sorted(cells, key=lambda c: c.x0)))
        i = j + 1
    return out


def _stacked_pair(rows: list[_Row], i: int) -> tuple[int, list[int]] | None:
    """The row under `rows[i]` that stacks on it label for label, with the indexes of the
    single-label rows between them that lie inside the band, or None."""
    a = rows[i]
    if any(c.numeric for c in a.cells):
        return None
    if i and len(rows[i - 1].cells) >= 2 and a.top - rows[i - 1].bottom <= NEIGHBOUR_GAP * a.height:
        return None  # not the first row of its block
    between: list[int] = []
    for j in range(i + 1, len(rows)):
        b = rows[j]
        if b.top - a.bottom > NEIGHBOUR_GAP * a.height and not between:
            return None
        if len(b.cells) == 1 and not b.cells[0].numeric and b.top >= a.top - STACK_TOL:
            between.append(j)
            continue
        if not _stacks(a, b) or any(rows[k].bottom > b.bottom + STACK_TOL for k in between):
            return None
        if any(min(c.x1, o.x1) > max(c.x0, o.x0) for k in between for c in rows[k].cells
               for o in a.cells + b.cells):
            return None  # the lone label sits over a column of the pair: a heading, not a peer
        nxt = next((k for k in range(j + 1, len(rows)) if len(rows[k].cells) >= 2), None)
        if nxt is not None and rows[nxt].top - b.bottom <= NEIGHBOUR_GAP * b.height \
                and _stacks(b, rows[nxt]):
            return None  # three rows that line up: centred columns of words
        return j, between
    return None


def _stacks(a: _Row, b: _Row) -> bool:
    """Whether every label of row b is centred under a label of row a, one for one, and
    continues it: a second line of a heading starts in lower case ("LOC" / "method"). Rows
    of centred labels in capitals ("32×32" over "1+2n") are rows of their own."""
    if len(a.cells) != len(b.cells) or any(c.numeric for c in b.cells):
        return False
    return all(abs(ca.cx - cb.cx) <= STACK_TOL and min(ca.x1, cb.x1) > max(ca.x0, cb.x0)
               and cb.text[:1].islower() for ca, cb in zip(a.cells, b.cells))


def _merge_centred_values(rows: list[_Row]) -> list[_Row]:
    """A label set on two lines with its values centred between them: "Aspirin for the
    Prevention of Cardiovascular Disease:" / "● ● ● ●" / "Preventive Medication". The three
    rows are one, its label the two lines joined. The value row has no label, the lines touch
    it above and below, and the second line starts on the first one's left edge."""
    out: list[_Row] = []
    i = 0
    while i < len(rows):
        if i + 2 < len(rows) and _centred_between(rows[i], rows[i + 1], rows[i + 2]):
            a, values, b = rows[i], rows[i + 1], rows[i + 2]
            first, second = a.cells[0], b.cells[0]
            box = (min(first.x0, second.x0), first.top, max(first.x1, second.x1), second.bottom)
            label = _cell(replace(first.line, bbox=box, text=f"{first.text} {second.text}"))
            out.append(_Row([label or first, *values.cells]))
            i += 3
            continue
        out.append(rows[i])
        i += 1
    return out


def _centred_between(a: _Row, values: _Row, b: _Row) -> bool:
    if len(a.cells) != 1 or len(b.cells) != 1 or a.cells[0].numeric or b.cells[0].numeric:
        return False
    if not values.cells or not all(c.numeric for c in values.cells):
        return False
    first, second = a.cells[0], b.cells[0]
    if abs(first.x0 - second.x0) > LABEL_GROUP or first.text.rstrip().endswith("."):
        return False
    if any(c.x0 < max(first.x1, second.x1) for c in values.cells):
        return False  # the values sit beside the label, not under it
    height = max(first.height, second.height)
    return (b.top - a.bottom <= 0.6 * height
            and a.top + a.bottom < values.top + values.bottom < b.top + b.bottom
            and values.top < a.bottom + 0.3 * height and values.bottom > b.top - 0.3 * height)


def _region_tables(page: int, lines: list[Line], rules: Sequence[BBox], width: float = 0.0
                   ) -> list[TableData]:
    lines = [l for l in _split_codes(_split_merged(lines))
             if not is_contents_entry(l.text)]  # TOC lines: prose
    cells = [c for c in (_cell(l) for l in lines) if c is not None]
    rows = _merge_centred_values(_split_glued(_merge_stacked(_rows(cells))))
    units: list[_Row] = []  # rows that can belong to a table, and the rows that end one
    for i, row in enumerate(rows):
        above = rows[i - 1] if i else None
        if len(row.cells) >= 2 and units and above is not None and _wraps_row(row, above):
            # A wrapped label beside values: its words and values join the row above.
            row.kind = "cont"
            units[-1].extra.extend(row.cells)
            continue
        if len(row.cells) >= 2:
            row.kind = "table"
        elif len(row.cells) == 1 and above is not None and _is_continuation(row, above):
            # A wrapped label: its text joins the cell of the row it continues.
            row.kind = "cont"
            units[-1].extra.append(row.cells[0])
            continue
        elif len(row.cells) == 1 and _is_heading(row.cells[0]):
            row.kind = "sub"  # a heading inside a table
        else:
            row.kind = "prose"
        units.append(row)
    return _runs(page, units, rules, width)


def _label(row: _Row) -> _Cell | None:
    """The row's label: its leftmost cell that is text, not a number (a row code is a number)."""
    return min((c for c in row.cells if not c.numeric), key=lambda c: c.x0, default=None)


def _values(row: _Row) -> list[_Cell]:
    """Numbers to the right of the label: the figures of the row. A row code sits left of it."""
    label = _label(row)
    return [c for c in row.cells if c.numeric and label is not None and c.x0 > label.x1]


def _wraps_row(row: _Row, above: _Row) -> bool:
    """A row that is the second line of the label above it, with its values beside it. Two
    shapes: a line that starts in lower case under a label (values or not), or, with values on
    this line only, a label that starts in capitals under a label-only row of the table (a
    label that wraps before its figures: "Section 514 … Revitalization" / "Modifications 8")."""
    label, above_label = _label(row), _label(above)
    if label is None or above_label is None or LIST_LABEL.match(label.text):
        return False  # "b. So-called trust …" is a list item, not a wrapped label
    if above.kind not in ("table", "sub", "cont"):
        return False
    if abs(label.x0 - above_label.x0) > LABEL_GROUP:
        return False
    gap = row.top - above.bottom
    if gap > 0.6 * max(label.height, above.height):
        return False
    if label.text[:1].islower():
        if _heads_same_columns(row, above):
            return False  # a header line over a header line: its cells sit in the same columns
        # A lower-case line continues a label. Under a row with figures, only a label of its own
        # does: a line with figures of its own is the next row ("ours (ILSVRC'15)" 8.9 9.0).
        return not _values(above) or not _values(row)
    # Capitals: only under a label-only table row (a row code and a label, no figures), when
    # this line has the figures and no row code of its own (a code starts a new row), and the
    # first line does not end a clause.
    if above.kind != "table" or any(c.x0 > above_label.x1 for c in above.cells) \
            or not _values(row):
        return False  # the row above has no cell beside its label
    if any(c.numeric and c.x0 < label.x0 for c in row.cells):
        return False
    return not above_label.text.rstrip().endswith((":", ".", ";"))


def _heads_same_columns(row: _Row, above: _Row) -> bool:
    """Both rows carry cells beyond their labels, and a cell of this row shares its horizontal
    span with a cell of the row above: two header lines of one table, not a wrapped label."""
    label, above_label = _label(row), _label(above)
    beyond = [c for c in row.cells if c is not label]
    above_beyond = [c for c in above.cells if c is not above_label]
    return any(min(c.x1, a.x1) - max(c.x0, a.x0) > 0 for c in beyond for a in above_beyond)


def _is_heading(cell: _Cell) -> bool:
    """A label on a line of its own inside a table: a few words, no sentence. Captions and
    sentences are prose, which ends a table."""
    text = cell.text
    words = len(text.split())
    if cell.numeric or words > MAX_HEADING_WORDS or CAPTION.match(text):
        return False
    return not (text.endswith(".") and words > 2)


def _is_continuation(row: _Row, prev: _Row) -> bool:
    """A single text cell right under a row, close enough to be its wrapped text: it starts in
    lower case, or the row above was cut off mid-phrase (no closing punctuation)."""
    cell = row.cells[0]
    gap = row.top - prev.bottom
    if cell.numeric or gap > 0.6 * max(cell.height, prev.height) or cell.text.endswith(":"):
        return False  # a heading ("Outlays, gross:") is a row of its own
    if prev.kind not in ("table", "sub", "cont") or cell.text[:1].isdigit():
        return False  # a new numbered or coded row is never wrapped text
    if all(c.numeric for c in prev.cells):
        return False  # a row of figures or marks alone ("18 30 40") has no label to wrap
    if cell.text[:1] in "*†‡§":
        return False  # "*Recommended for some women …": the note under the table
    values = _values(prev)
    if values and cell.x1 > min(v.x0 for v in values):
        return False  # a wrapped label stays left of the figures: this line is a footnote
    if cell.text[:1].islower():
        return True
    label = max((c for c in prev.cells if not c.numeric), key=lambda c: len(c.text),
                default=prev.cells[0])
    return not label.text.rstrip().endswith((":", ".", ")", ";"))


def _runs(page: int, units: list[_Row], rules: Sequence[BBox], width: float = 0.0
          ) -> list[TableData]:
    """Split the rows into runs: consecutive rows with no prose between them and no large gap.
    Each run is one candidate table, with its own columns."""
    runs: list[list[_Row]] = []
    current: list[_Row] = []
    prev: _Row | None = None
    for row in units:
        if row.kind == "prose":
            if current:
                runs.append(current)
            current, prev = [], None
            continue
        if prev is not None and row.top - prev.bottom > MAX_ROW_GAP * max(row.height, prev.height):
            if current:
                runs.append(current)
            current = []
        if _is_schedule_header(row) and sum(r.kind == "table" for r in current) >= 2:
            runs.append(current)  # a new schedule, with its own columns
            current = []
        current.append(row)
        prev = row
    if current:
        runs.append(current)
    return [t for run in runs if (t := _table(page, run, rules, width)) is not None]


SCHEDULE_HEAD = re.compile(r"(\bactual|\best\.?|\benacted)$|^identification code", re.I)


def _is_schedule_header(row: _Row) -> bool:
    """The heading row of a schedule: "Identification code …" and the year labels above its
    columns. A schedule is one table, so a new heading starts a new one."""
    return not any(c.numeric for c in row.cells) and any(
        SCHEDULE_HEAD.search(c.text) for c in row.cells)


def _coded_rows(run: list[_Row]) -> int:
    """Table rows that open with a budget line code ("234011 Guaranteed …", "3510 Budget
    authority …"): a schedule continued from the page before, whose column headings are not on
    this page. The code is the leftmost cell of the row, so a figure further right is not one."""
    count = 0
    for row in run:
        if row.kind == "table" and CODE_CELL.match(min(row.cells, key=lambda c: c.x0).text):
            count += 1
    return count


def _heading_rows(head: list[_Row], columns: list[_Column]) -> list[dict[int, list[_Cell]]]:
    """Label-only lines above a table's first row, as header rows of its grid. They are header
    rows only when one of them spans two or more columns ("top-5 localization err" over the
    val and test columns). Lines that share no column share a header row ("method" beside it).
    A column a heading spans, but does not start, maps to no cells: a colspan."""
    placed: list[list[tuple[_Cell, list[int]]]] = []
    for row in head:
        line: list[tuple[_Cell, list[int]]] = []
        for cell in row.cells + row.extra:  # a heading's second line joins it as a continuation
            # A sentence above the table (running text that ends a paragraph) is not a heading.
            if len(cell.text.split()) > HEADING_MAX_WORDS or SENTENCE_BREAK.search(cell.text):
                return []
            over = [i for i, col in enumerate(columns)
                    if min(cell.x1, col.hi) - max(cell.x0, col.lo) > 0]
            if len(over) < 2:
                k = _assign(cell, columns)
                if k is None:
                    return []
                over = [k]
            line.append((cell, over))
        placed.append(line)
    if not any(len(over) >= 2 for line in placed for _, over in line):
        return []
    rows: list[dict[int, list[_Cell]]] = []
    current: dict[int, list[_Cell]] = {}
    for line in placed:
        keys = {k for _, over in line for k in over}
        if current and keys & set(current):
            rows.append(current)
            current = {}
        for cell, over in line:
            current[over[0]] = [cell]
            for k in over[1:]:
                current[k] = []
    if current:
        rows.append(current)
    return rows


def _table(page: int, run: list[_Row], rules: Sequence[BBox], width: float = 0.0) -> TableData | None:
    # A heading ending in a colon ("Total:") over the figures labels them.
    lead_label = bool(run) and run[0].kind == "sub" and run[0].cells[0].text.endswith(":")
    head: list[_Row] = []  # label-only lines above the first row of the table
    while run and run[0].kind == "sub":
        head.append(run[0])
        run = run[1:]
    while run and run[-1].kind == "sub":
        run = run[:-1]
    words_only = not any(c.numeric for r in run for c in r.cells)
    if words_only and any(r.kind == "sub" for r in run):
        return None  # a line of its own inside a block of words: a list or a layout, not a table
    table_rows = sum(r.kind == "table" for r in run)
    # A row of year labels over the figures ("2023 actual  2024 est.  2025 est.") heads a
    # schedule: one row of figures under it is a table, and each year column needs one figure.
    schedule = bool(run) and run[0].kind == "table" and sum(
        bool(YEAR_LABEL.match(c.text.strip())) for c in run[0].cells) >= 2
    # Figures under a heading with a colon ("Total:", "Offsets against gross budget authority
    # and outlays:") are a table: the heading labels them, so they need no year labels above
    # them (a schedule that continues into the next column has none).
    short_block = lead_label and table_rows == 2 and len(run) == 2
    if len(run) < (2 if short_block or schedule else MIN_TABLE_ROWS) or table_rows < 2:
        return None
    if words_only and len(run) < MIN_WORD_TABLE_ROWS:
        return None  # a short block of words in two columns is a layout, not a table
    # Figures on a wrapped line of a row (its extra cells) define columns too: a label that
    # wraps before its figures puts them on the wrapped line.
    columns = _columns([c for r in run if r.kind == "table"
                        for c in r.cells + [e for e in r.extra if e.numeric]],
                       years=[c for c in run[0].cells if YEAR_LABEL.match(c.text.strip())]
                       if schedule else ())
    if schedule and columns:
        # The stub heading of a schedule ("Identification code …") labels the rows under it: a
        # column of its own on the left, where the row labels sit. A figure is no label, so the
        # stub's column does not need a second cell to repeat its edge.
        first_figure = min((col.lo for col in columns if col.kind == "num"), default=None)
        for cell in run[0].cells:
            if cell.numeric or YEAR_LABEL.match(cell.text.strip()) or first_figure is None \
                    or cell.x1 > first_figure or _assign(cell, columns) is not None:
                continue
            columns.append(_Column("text", [cell.x0], [cell]))
        columns.sort(key=lambda col: col.lo)
    # A number column is a column of figures: filled in a fair share of the rows. Stray
    # numbers at a line end (footnotes, years, list numbers) don't make one.
    need = MIN_NUMBER_CELLS if short_block else max(MIN_NUMBER_CELLS + 1,
                                                   MIN_NUMBER_SHARE * table_rows)
    # A sparse number column is kept when the heading row labels it (a year with few values).
    heading = [c for c in run[0].cells if not c.numeric] if not any(
        c.numeric for c in run[0].cells) else []
    columns = [c for c in columns if c.kind == "text" or len(c.cells) >= need
               or any(h.x1 >= c.lo - HEADER_TOL and h.x0 <= c.hi + HEADER_TOL for h in heading)]
    if not columns:
        return None
    placed = _heading_rows(head, columns)
    for row in run:
        by: dict[int, list[_Cell]] = {}
        spanning: list[_Cell] = []
        for cell in row.cells + row.extra:
            k = _assign(cell, columns)
            if k is not None:
                by.setdefault(k, []).append(cell)
            elif any(ch.isalnum() for ch in cell.text):
                spanning.append(cell)
        # A heading over several columns in a row of headings ("COCO train" over "@.5" and
        # "@[.5, .95]") spans the columns it covers, when nothing else in the row is in them.
        # Any other text in no column would vanish from the page: the run stays prose.
        for cell in spanning:
            over = [i for i, col in enumerate(columns)
                    if min(cell.x1, col.hi) - max(cell.x0, col.lo) > 0]
            if len(over) < 2 or any(c.numeric for c in row.cells) or any(k in by for k in over):
                return None
            by[over[0]] = [cell]
            for k in over[1:]:
                by[k] = []
        placed.append(by)
    used = sorted({k for by in placed for k in by})
    cols = [columns[k] for k in used]
    if len(cols) < 2:
        return None  # one column of values is a list
    numeric = any(col.kind == "num" for col in cols)
    text_cols = sum(col.kind == "text" for col in cols)
    if not numeric and text_cols < 2:
        return None  # a single run of labels is a list, not a table

    index = {k: i for i, k in enumerate(used)}
    grid: list[list[str | None]] = []
    boxes: list[BBox] = []
    for by in placed:
        line: list[str | None] = [""] * len(used)
        for k, cs in by.items():
            # No cells: a column a heading spans. None marks it merged into the cell on its left.
            line[index[k]] = " ".join(c.text for c in sorted(cs, key=lambda c: c.x0)) if cs else None
            boxes += [c.line.bbox for c in cs]
        grid.append(line)
    if _looks_like_prose(run, grid) or _looks_like_contacts(grid) or _looks_like_index(grid) \
            or _looks_like_bullets(grid) or _looks_like_merged_values(grid):
        return None
    cells_total = sum(len(line) for line in grid)
    if cells_total and sum(1 for line in grid for t in line if t) < MIN_FILL * cells_total:
        return None  # mostly empty cells: a layout of text blocks, not a table
    words = [len(t.split()) for line in grid for t in line if t and not _looks_numeric(t)]
    if words and sum(words) / len(words) > MAX_CELL_WORDS:
        return None  # long sentences in columns: running text, not a table
    # A label column of sentences is running text beside the table, even when its figures
    # sit in the rows (a paragraph's lines share the rows of a table on the right).
    # A numbered or lettered item ("6. Sole proprietorship …") is a list entry, not a sentence.
    labels = [line[0].split() for line in grid if line[0] and not _looks_numeric(line[0])
              and not LIST_LABEL.match(line[0]) and not LIST_NUMBER.match(line[0])]
    if cols[0].kind == "text" and labels and sum(map(len, labels)) / len(labels) > MAX_CELL_WORDS:
        return None
    header_rows = 0
    # In a grid of marks the figures over the columns are headings too ("18 30 40" over "●").
    marked = any(t in CELL_MARKS for line in grid for t in line if t)
    for line in grid:  # year labels over the numbers: rows with no number, above the body
        if any(line[i] and cols[i].kind == "num" for i in range(len(cols))) \
                and not any(_looks_numeric(v) and not YEAR.match(v) or v in CELL_MARKS
                            for v in line):
            header_rows += 1
        elif marked and not line[0] and all(not v or _looks_numeric(v) for v in line[1:]):
            header_rows += 1
        else:
            break
    if header_rows == 0 and grid and not any(_looks_numeric(v) for v in grid[0]):
        header_rows = 1
    labelled = any(grid[0][i] and cols[i].kind == "num" for i in range(len(cols))) if grid else False
    coded = _coded_rows(run)
    headless_ok = (coded >= MIN_CODED_ROWS and coded >= MIN_CODED_SHARE * table_rows
                   and not any(YEAR_HEADING_ANY.search(t) for line in grid for t in line if t))
    # Two schedules side by side are never one table: a header-less schedule lies in one column.
    headless_ok = headless_ok and not (width and min(b[0] for b in boxes) < width / 2
                                       < max(b[2] for b in boxes))
    # With no year headings, a figure's year is known only when every year has its column: a
    # schedule with an empty year column would read its figures one year off.
    years = sum(col.kind == "num" and not all(CODE_CELL.match(c.text) for c in col.cells)
                for col in cols)
    headless_ok = headless_ok and years >= MIN_HEADLESS_YEARS
    if numeric and not lead_label and (header_rows == 0 or not labelled) and not headless_ok:
        return None  # figures with no label above them: not a table of figures
    bbox = (round(min(b[0] for b in boxes), 2), round(min(b[1] for b in boxes), 2),
            round(max(b[2] for b in boxes), 2), round(max(b[3] for b in boxes), 2))
    framed = any(geometry.overlap(bbox, r) >= 0.5 * geometry.area(bbox) for r in rules)
    if not numeric and not framed:
        return None  # words in columns with no rules around them: a directory, not a table
    return TableData(page, bbox, grid, method="aligned", header_rows=header_rows, cells=boxes,
                     why=_describe(grid, cols, header_rows))


def _looks_like_prose(run: list[_Row], grid: list[list[str | None]]) -> bool:
    """Columns of running text: most rows start mid-sentence (lower case), or the cells are
    fragments and stray marks. Labels and figures in a table don't look like that."""
    labels: list[str] = []
    lower: list[bool] = []  # a label that starts mid-sentence, on a row with no figures of its own
    body = [r for r in run if r.kind == "table"]
    for row in body[1:] if body and all(not c.numeric for c in body[0].cells) else body:
        texts = [c.text for c in row.cells if not c.numeric]  # the header row is not a label
        if texts:
            labels.append(texts[0])
            # A wrapped label is a single cell: a line of words over columns is a header line.
            lower.append(len(row.cells) == 1 and not _values(row))
    wrapped = sum(1 for t, bare in zip(labels, lower)
                  if bare and t[:1].islower() and not LIST_LABEL.match(t))
    if labels and wrapped > MAX_WRAPPED_SHARE * len(labels):
        return True
    cells = [t for line in grid for t in line if t]
    junk = sum(1 for t in cells if not NUMBER.match(t) and t not in CELL_MARKS
               and sum(ch.isalnum() for ch in t) < 2)
    return bool(cells) and junk > MAX_JUNK_SHARE * len(cells)


# Contact and provider text: phone numbers, ZIP codes after a state, credentials in brackets,
# web addresses. A directory of these is a list of listings, not a table.
CONTACT_CELL = re.compile(
    r"\(\d{3}\)\s?\d{3}-\d{4}|\b[A-Z]{2} \d{5}\b|\bwebsite:|\blanguage:|\bwww\.|"
    r"\.(com|org|gov)\b|\b(MD|DO|ANP|GNP|FNP|PA|NP|DDS|PhD|PharmD|RN)\s?\([FM]\)",
    re.I)
MAX_CONTACT_SHARE = 0.08  # share of a table's cells that may be contact text


def _looks_like_contacts(grid: list[list[str | None]]) -> bool:
    cells = [t for line in grid for t in line if t]
    hits = sum(1 for t in cells if CONTACT_CELL.search(t))
    return hits >= 2 and hits > MAX_CONTACT_SHARE * len(cells)


INDEX_LEADER = re.compile(r"\.\s?\.\s?\.")  # a dot leader left inside a cell: an index entry


def _looks_like_index(grid: list[list[str | None]]) -> bool:
    """An index or listing: entries with dot leaders and page numbers. Leaders at the end of a
    label are cut before the cell is built, so a leader still in a cell is an entry, not data."""
    return any(t and INDEX_LEADER.search(t) for line in grid for t in line)


def _looks_like_merged_values(grid: list[list[str | None]]) -> bool:
    """A cell that holds several figures and nothing else ("41.5 48.4 49.9 51.1 53.8"): the
    columns of a row were read as one line, so the table's structure is not known."""
    for line in grid:
        for t in line:
            words = t.split() if t else []
            if len(words) >= 3 and all(NUMBER.match(w) for w in words):
                return True
    return False


def _looks_like_bullets(grid: list[list[str | None]]) -> bool:
    """Bulleted items in the cells: a list of sentences beside other text, not a table."""
    return sum(1 for line in grid for t in line if t and t.startswith("•")) >= 2


def _looks_numeric(text: str | None) -> bool:
    return bool(text) and bool(NUMBER.match(text.strip()))


def _describe(grid: list[list[str | None]], cols: list[_Column], header_rows: int) -> str:
    edges = [col.edges[-1] for col in cols if col.kind == "num"]
    right = f"; numbers right-aligned at x {', '.join(f'{e:g}' for e in edges)}" if edges else ""
    headers = f"{header_rows} header row{'' if header_rows == 1 else 's'}"
    return f"aligned columns: {len(grid)} rows × {len(cols)} columns, {headers}{right}"


def _ruled_header_rows(rows: list[list[str | None]]) -> int:
    """1, or 2 when the first row is a banner across the table ("BLUEVALUE RATES") over a row
    of column names ("AGE", "Plan A" …) with figures under them."""
    if len(rows) < 3 or sum(1 for c in rows[0] if c) != 1:
        return 1
    names, body = rows[1], [c for row in rows[2:] for c in row if c]
    if not all(names) or any(_looks_numeric(c) for c in names):
        return 1
    return 2 if body and sum(map(_looks_numeric, body)) >= 0.5 * len(body) else 1


def merge_tables(ruled: list[TableData], aligned: list[TableData],
                 lines: Sequence[Line] = ()) -> list[TableData]:
    """Ruled tables, with aligned tables where they add to them. An aligned table that
    covers one ruled table and is clearly larger (a partly ruled table, its other columns
    unruled) replaces it. So does one that holds more of the text lines inside the ruled
    table than the ruled table's own cells do (`lines` are the page's text lines: a ruled
    grid whose cells came out empty or garbled). Otherwise the ruled table wins where the
    two overlap."""
    kept = list(ruled)
    for a in aligned:
        overlapping = [r for r in kept if geometry.overlap(a.bbox, r.bbox) > 0]
        if not overlapping:
            kept.append(a)
            continue
        # Larger is a partly ruled table completed. Over two ruled tables it is the two run
        # together (the BlueValue and Standard rates, one above the other): they stay two.
        larger = len(overlapping) == 1 and all(
            geometry.area(a.bbox) >= 1.2 * geometry.area(r.bbox)
            and geometry.overlap(a.bbox, r.bbox) >= 0.8 * geometry.area(r.bbox) for r in overlapping)
        if larger or (lines and all(_holds_more(a, r, lines) for r in overlapping)):
            kept = [r for r in kept if r not in overlapping] + [a]
    return sorted(kept, key=lambda t: (t.bbox[1], t.bbox[0]))


def _holds_more(aligned: TableData, ruled: TableData, lines: Sequence[Line]) -> bool:
    """Whether the aligned table holds more of the text lines in the ruled table's box than
    the ruled table does, and covers most of the box."""
    if not ruled.grid or geometry.overlap(aligned.bbox, ruled.bbox) < 0.8 * geometry.area(ruled.bbox):
        return False
    inside = [l for l in lines if geometry.inside(l.bbox, ruled.bbox)]
    lost = len(unheld_lines(ruled, inside))
    theirs = sum(1 for l in inside if any(geometry.overlap(l.bbox, c) >= 0.5 * geometry.area(l.bbox)
                                          for c in aligned.cells))
    return theirs > len(inside) - lost


def repair_ruled(table: TableData, lines: Sequence[Line], glyphs: Sequence[Line] = ()
                 ) -> TableData:
    """A ruled table with what its cells lost put back, as far as it can be: the lines no cell
    holds are added to empty cells (adopt_unheld); a table that loses a large share of its
    lines is filled again from the lines (refill_ruled), if that holds more. `lines` are the
    page's text lines, `glyphs` further marks (dashes) that a cell may hold."""
    lost = unheld_lines(table, lines)
    if not lost:
        return table
    best = adopt_unheld(table, lost)
    left = unheld_lines(best, lines)
    inside = sum(1 for l in lines if geometry.inside(l.bbox, table.bbox))
    if left and len(left) >= MIN_LOSS_SHARE * inside:
        again = refill_ruled(table, [*lines, *glyphs])
        if again is not None and len(unheld_lines(again, lines)) < len(left):
            best = again
    return best


def _grid_geometry(table: TableData) -> tuple[list[tuple[float, float] | None], list[tuple[float, int]]]:
    """The vertical band of each row of a ruled table's grid (None for a row with no cell), and
    the left edge of each column of its widest row (the columns a line is placed in)."""
    bands: list[tuple[float, float] | None] = []
    for boxes in table.grid:
        have = [b for b in boxes if b is not None]
        bands.append((min(b[1] for b in have), max(b[3] for b in have)) if have else None)
    widest = max(table.grid, key=lambda boxes: sum(b is not None for b in boxes))
    return bands, [(b[0], j) for j, b in enumerate(widest) if b is not None]


def _locate(table: TableData, bands: list[tuple[float, float] | None],
            starts: list[tuple[float, int]], line: Line) -> tuple[int, int] | None:
    """The row and column of a ruled table's grid that a line belongs to: the row whose band
    holds the line's centre, and the cell of that row it lies in, else the column of the
    widest row at that x."""
    cx, cy = (line.x0 + line.x1) / 2, (line.top + line.bottom) / 2
    holding = [(band[1] - band[0], i) for i, band in enumerate(bands)
               if band and band[0] <= cy <= band[1]]
    if not holding:
        return None
    i = min(holding)[1]  # a tall cell spanning rows holds the line too: the thinnest row wins
    j = next((j for j, b in enumerate(table.grid[i]) if b is not None and b[0] <= cx <= b[2]),
             None)
    if j is None:
        # No cell of this row there: the line starts a cell right of the last cell before it
        # (a heading over the columns the rules do not reach), else at the grid's column at x.
        before = [b[2] for b in table.grid[i] if b is not None and b[2] <= cx + 1]
        edge = max(before) - 1 if before else None
        j = next((j for x, j in starts if edge is not None and edge <= x <= cx), None)
        if j is None:
            j = max(((x, j) for x, j in starts if x <= cx + 1), default=(0, None))[1]
    return None if j is None else (i, j)


def adopt_unheld(table: TableData, lost: Sequence[Line]) -> TableData:
    """A ruled table with the lines its cells did not hold added where they belong: a heading
    that sits beside the grid's own cells (a spanning heading over columns the rules do not
    reach), or a figure the cell text left out. A line is added to a cell that is empty (or
    merged into the cell on its left, where it starts a cell of its own); a line whose cell
    holds other text stays out of the table, in the text flow."""
    if not table.grid or not lost:
        return table
    bands, starts = _grid_geometry(table)
    rows = [list(r) for r in table.rows]
    grid = [list(r) for r in table.grid]
    added: list[str] = []
    for line in lost:
        at = _locate(table, bands, starts, line)
        if at is None:
            continue
        i, j = at
        if rows[i][j] or j >= len(rows[i]):
            continue
        rows[i][j] = " ".join(line.text.split())
        grid[i][j] = line.bbox
        added.append(rows[i][j])
    if not added:
        return table
    return replace(table, rows=rows, grid=grid,
                   why=(table.why or "ruled table") + f"; text outside the cells added: {added}")


def refill_ruled(table: TableData, lines: Sequence[Line]) -> TableData | None:
    """A ruled table whose cell text came out wrong (see unheld_lines), filled again from the
    page's own text lines. The rows are the grid's rows; the columns are those of the grid's
    widest row, the same for every row (the grid's cells differ from row to row where its rules
    do). Each line goes to the cell it lies in; a line of figures that runs over several cells
    is cut into its figures first (see _split_merged). A line over several columns becomes a
    heading with a colspan, when those cells hold nothing else; a line that fits no row stays
    out of the table. None when the table has no grid."""
    if not table.grid:
        return None
    bands, starts = _grid_geometry(table)
    widest = max(table.grid, key=lambda boxes: sum(b is not None for b in boxes))
    columns = sorted((b[0], b[2]) for b in widest if b is not None)
    if len(columns) < 2:
        return None
    last = len(columns) - 1
    put: dict[tuple[int, int], list[Line]] = {}
    spanning: list[tuple[int, list[int], Line]] = []
    for line in _split_merged([l for l in lines if geometry.inside(l.bbox, table.bbox)],
                              minimum=2, flags=True):
        cy = (line.top + line.bottom) / 2
        holding = [(band[1] - band[0], i) for i, band in enumerate(bands)
                   if band and band[0] <= cy <= band[1]]
        if not holding:
            continue
        i = min(holding)[1]
        width = max(line.x1 - line.x0, 1e-6)
        over = [j for j, (lo, hi) in enumerate(columns)
                if min(hi, line.x1) - max(lo, line.x0) >= width / 3]
        if len(over) > 1:
            spanning.append((i, over, line))  # a heading over several columns
            continue
        cx = (line.x0 + line.x1) / 2
        j = next((j for j, (lo, hi) in enumerate(columns) if lo <= cx <= hi), None)
        if j is None:
            j = max((j for j, (lo, _) in enumerate(columns) if lo <= cx), default=0)
        put.setdefault((i, min(j, last)), []).append(line)
    # A line over several columns becomes a cell with a colspan, when those cells hold nothing else.
    merged: set[tuple[int, int]] = set()
    for i, over, line in spanning:
        if not any((i, j) in put or (i, j) in merged for j in over):
            put[(i, over[0])] = [line]
            merged |= {(i, j) for j in over[1:]}
    rows: list[list[str | None]] = []
    grid: list[list[BBox | None]] = []
    for i, band in enumerate(bands):
        top, bottom = band if band else (table.bbox[1], table.bbox[1])
        out: list[str | None] = []
        out_boxes: list[BBox | None] = []
        for j, (lo, hi) in enumerate(columns):
            found = put.get((i, j))
            if found:
                found.sort(key=lambda l: (round(l.top), l.x0))
                out.append(" ".join(" ".join(l.text.split()) for l in found))
                right = max(hi, max(l.x1 for l in found))
                out_boxes.append((lo, top, right, bottom))
            elif (i, j) in merged:
                out.append(None)
                out_boxes.append(None)
            else:
                out.append("")
                out_boxes.append((lo, top, hi, bottom))
        rows.append(out)
        grid.append(out_boxes)
    return replace(table, rows=rows, grid=grid, why=(table.why or "ruled table") +
                   "; cell text read again from the page's text lines")


def _covered_cells(line: Line, boxes: list[BBox | None]) -> list[int]:
    """The cells of a row that a line lies over, by at least a third of its width each."""
    width = max(line.x1 - line.x0, 1e-6)
    return [j for j, b in enumerate(boxes)
            if b is not None and min(b[2], line.x1) - max(b[0], line.x0) >= width / 3]


def _alnum(text: str) -> Counter[str]:
    """The letters and digits of a text, casefolded: the cells' reader and the lines' reader may
    give a word set in small capitals in different cases ("INFORmATION", "Information")."""
    return Counter(ch for ch in text.casefold() if ch.isalnum())


def recase_cells(table: TableData, lines: Sequence[Line]) -> TableData:
    """A ruled table whose cell words take the case of the same words in the page's text lines.
    The cells' reader maps each glyph on its own and misses the text layer's /ActualText, so a
    word set in small capitals can come out in mixed case ("COVERAgE") where the text layer
    says "coverage". A word changes only when the lines over its cell spell it, casefolded, one
    way, and not the cell's way."""
    if not table.grid:
        return table
    rows = [list(r) for r in table.rows]
    changed = False
    for i, (boxes, row) in enumerate(zip(table.grid, table.rows)):
        for j, (box, text) in enumerate(zip(boxes, row)):
            if box is None or not text:
                continue
            spelt: dict[str, set[str]] = {}
            for l in lines:
                if geometry.overlap(l.bbox, box) > 0:
                    for w in l.text.split():
                        spelt.setdefault(w.casefold(), set()).add(w)
            words = []
            for w in text.split(" "):
                ways = spelt.get(w.casefold(), set())
                words.append(next(iter(ways)) if len(ways) == 1 and w not in ways else w)
            if (new := " ".join(words)) != text:
                rows[i][j] = new
                changed = True
    if not changed:
        return table
    return replace(table, rows=rows,
                   why=(table.why or "ruled table") + "; cell words take the text lines' case")


def unheld_lines(table: TableData, lines: Sequence[Line]) -> list[Line]:
    """The text lines inside a ruled table's box (by the middle of their height) that none of
    its cells holds: the grid's
    text extraction left them out (a cell the grid does not have, a row read as one line,
    a spanning header). Each line must find its letters and digits in the cells it lies on.
    A table with no cell boxes holds all."""
    if not table.grid:
        return []
    cells = [(box, " ".join(t.split()) if t else "")
             for boxes, row in zip(table.grid, table.rows) for box, t in zip(boxes, row)
             if box is not None]
    have_in = [_alnum(t) for _, t in cells]
    lost: list[Line] = []
    for line in sorted((l for l in lines if geometry.inside(geometry.core(l.bbox), table.bbox)),
                       key=lambda l: (l.top, l.x0)):
        need = _alnum(line.text)
        if not need:
            continue
        cy = (line.top + line.bottom) / 2
        on = [i for i, (box, _) in enumerate(cells)
              if box[1] <= cy <= box[3] and min(box[2], line.x1) - max(box[0], line.x0) > 0]
        have: Counter[str] = Counter()
        for i in on:
            have += have_in[i]
        if any(need[ch] > have[ch] for ch in need):
            lost.append(line)
    return lost


# --- ruled tables --------------------------------------------------------------------------

# Chart marks that make a grid a chart's, with the count each needs. Ticks and bars do not: a
# real table's cell rules are short strokes too (an IRS tax table has over a hundred), and a
# zebra-shaded table has repeated bars (EPA p789). Seven small icons in a legend table are
# dots too (Pub 17 p7), so dots need more than a chart_marks' four.
CHART_GRID_MARKS = {"dots": 10, "wedges": 3}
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
      own small table of values (census pp 23 and 27: their cells are not sparse);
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
    if marks:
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
