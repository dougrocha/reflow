"""The places to fill in on a scanned form page, found by rules from the page image and its OCR
lines: underlines, blank ruled cells, comb digit boxes and checkbox squares.

Pure: a grayscale image and the page's lines in, candidates out. No model, no Run, no pdfium
(except `detect`, the worker entry, which renders the page). PIL only; numpy is not a
dependency. Coordinates are points, top-left origin, like Line.bbox and Widget.bbox.

A candidate is certain exactly when it has no doubts. Doubts are the only route to "asked":
the scan-field assist (analyze.scan_fields) asks the model about candidates with doubts, and
the rules alone keep only the certain ones.

How the page is read: dark pixels are found row by row as runs (`re` over the row's bytes),
and runs stacked in adjacent rows merge into thin rules; the transposed image gives the
vertical ones. Every shape is built from rules alone, so a bold glyph's stem never counts: a
box needs a top and a bottom rule spanning both of its sides.
"""

from __future__ import annotations

import bisect
import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from enum import StrEnum
from itertools import pairwise
from pathlib import Path
from typing import TYPE_CHECKING, Literal, NamedTuple

from PIL.Image import Transpose

from reflow.analyze.forms import ABOVE_GAP, LEFT_GAP, OPTION_MARKER, RIGHT_GAP
from reflow.model import BBox

if TYPE_CHECKING:
    from PIL.Image import Image

    from reflow.extract import Line

SCALE = 150 / 72   # px per point the page is read at: 150 dpi, a scan's usual resolution

DARK = 160              # gray level below which a pixel is ink
MIN_RULE = 4.0          # pt: the shortest run kept as a rule or a box side
MAX_THICK = 3.0         # pt: a thicker run is a fill (a black bar), not a rule
TOL = 1.5               # pt: rules meet at a corner within this
SQUARE_SIDE = (6.0, 16.0)  # pt: a checkbox's side; glyph counters stay under it
COMB_WIDTH = (6.0, 30.0)   # pt: a comb box's width
MAX_BOX = 32.0          # pt: the tallest box a square or a comb is made of
BLANK = 0.04            # ink share of an area above which it is not clean
FILLED = 0.15           # ink share above which an area is filled in, not a place to write
CAPTION_DROP = 12.0     # pt: a cell's caption starts at most this far under its top rule
MAX_CELL = 120.0        # pt: the tallest ruled band read as one cell
MIN_STRIP = 9.0         # pt: the lowest blank strip a cell can be written in
FIELD_HEIGHT = 14.0     # pt: a one-line field, as the AcroForm widgets of IRS forms are drawn
MULTILINE = 30.0        # pt: a blank strip at least this tall takes more than one line
WRITE_ABOVE = 11.0      # pt: the space above an underline that is written in
MIN_UNDERLINE = 18.0    # pt
LONG_RULE = 0.6         # share of the page width: a rule this long may be a separator
MAX_RULE = 0.85         # share of the page width: a rule this long is one
MIN_CERTAIN = 2         # a page with fewer certain candidates is not taken for a form
LEADER = re.compile(r"[.…·_\-–\s]+")
# What OCR reads an empty checkbox square as: a token made only of these.
BOX_GLYPHS = re.compile(r"[\[\]|()OoD0QC£€¢©®§¥=]{1,2}")
MARKER = "□"       # matches forms.OPTION_MARKER, so the planner splits the row's labels
assert OPTION_MARKER.fullmatch(MARKER)


class Shape(StrEnum):
    """What the rules saw."""
    UNDERLINE = "underline"   # a free horizontal rule with blank space above it
    CELL = "cell"             # the blank strip of a ruled cell under (or beside) its caption
    COMB = "comb"             # a run of equal adjacent boxes for single characters
    SQUARE = "square"         # a small closed empty square: a checkbox


class Doubt(StrEnum):
    """Why a candidate is not certain. Each is a pure predicate over the page geometry."""
    NO_CAPTION = "no-caption"       # no OCR line near enough to label it
    GRID_CELL = "grid-cell"         # inside a ruled grid: a table, not a form
    LONG_RULE = "long-rule"         # an underline long enough to be a separator
    INK_INSIDE = "ink-inside"       # the area is not clean: a mark, a value, a stray glyph
    TEXT_INSIDE = "text-inside"     # an OCR line overlaps the area
    SHORT_COMB = "short-comb"       # a run of only two boxes
    FEW_FIELDS = "few-fields"       # the page has too few certain candidates to be a form


# What each doubt means, in the words the model is shown. One entry per Doubt.
DOUBT_TEXT: dict[Doubt, str] = {
    Doubt.NO_CAPTION: "no printed caption sits next to it",
    Doubt.GRID_CELL: "it is a cell of a ruled table",
    Doubt.LONG_RULE: "the line is long enough to be a separator rule",
    Doubt.INK_INSIDE: "there is some ink inside it",
    Doubt.TEXT_INSIDE: "printed text overlaps it",
    Doubt.SHORT_COMB: "it is a run of only two boxes",
    Doubt.FEW_FIELDS: "the page has few other places to fill in",
}
assert set(DOUBT_TEXT) == set(Doubt), "every Doubt needs its DOUBT_TEXT"


@dataclass(frozen=True)
class Candidate:
    page: int
    shape: Shape
    bbox: BBox                              # the area to write in, as an AcroForm widget's rect
    cells: int = 1                          # COMB: boxes in the run (the field's maxlength)
    multiline: bool = False                 # CELL tall enough for more than one line
    doubts: frozenset[Doubt] = frozenset()

    @property
    def kind(self) -> Literal["text", "checkbox"]:
        return "checkbox" if self.shape is Shape.SQUARE else "text"

    @property
    def certain(self) -> bool:
        return not self.doubts


# -- raster primitives ------------------------------------------------------------------------

class _Rule(NamedTuple):
    """A thin straight run of ink, in points: from `lo` to `hi` along it, `a` to `b` across."""
    lo: float
    hi: float
    a: float
    b: float

    @property
    def at(self) -> float:
        return (self.a + self.b) / 2

    def spans(self, lo: float, hi: float) -> bool:
        return self.lo <= lo + TOL and self.hi >= hi - TOL


def _rules(bw: Image) -> list[_Rule]:
    """Runs of ink at least MIN_RULE long in each row, merged with the runs of about the same
    extent in the rows under them; the merged stacks no thicker than MAX_THICK."""
    width, height = bw.size
    data = bw.tobytes()
    run = re.compile(rb"\x00{%d,}" % round(MIN_RULE * SCALE))
    slack = 3  # px: a rule's rows may start or end a pixel or two apart
    done: list[list[int]] = []
    open_: list[list[int]] = []   # x0, y0, x1, y1, last row's x0, last row's x1
    for y in range(height):
        base = y * width
        grown: list[list[int]] = []
        for m in run.finditer(data, base, base + width):
            x0, x1 = m.start() - base, m.end() - base
            for s in open_:
                if abs(s[4] - x0) <= slack and abs(s[5] - x1) <= slack:
                    s[0], s[2], s[3], s[4], s[5] = min(s[0], x0), max(s[2], x1), y, x0, x1
                    open_.remove(s)
                    grown.append(s)
                    break
            else:
                grown.append([x0, y, x1, y, x0, x1])
        done.extend(open_)
        open_ = grown
    done.extend(open_)
    # Stacks that touch are one rule when they cover nearly the same extent (a scan's rows
    # start and end a pixel apart), or when one is a sliver of a row lying along the other (a
    # rule's row broken in pieces). A black bar under a rule is neither, so the rule stays thin.
    thick = MAX_THICK * SCALE
    done.sort(key=lambda s: s[1])
    merged: list[list[int]] = []
    near: list[list[int]] = []   # the merged stacks that reach the current row
    for s in done:
        near = [m for m in near if m[3] >= s[1] - 1]
        for m in near:
            overlap = min(m[2], s[2]) - max(m[0], s[0])
            if overlap >= 0.8 * max(m[2] - m[0], s[2] - s[0]) or (
                    overlap >= 0.8 * min(m[2] - m[0], s[2] - s[0]) and s[3] - s[1] <= 1
                    and max(m[3], s[3]) - min(m[1], s[1]) + 1 <= thick):
                m[0], m[2], m[3] = min(m[0], s[0]), max(m[2], s[2]), max(m[3], s[3])
                break
        else:
            merged.append(s)
            near.append(s)
    return [_Rule(x0 / SCALE, x1 / SCALE, y0 / SCALE, (y1 + 1) / SCALE)
            for x0, y0, x1, y1, _, _ in merged if (y1 + 1 - y0) / SCALE <= MAX_THICK]


def _ink(bw: Image, box: BBox) -> float:
    """The share of dark pixels in `box` (points)."""
    x0, y0, x1, y1 = (round(v * SCALE) for v in box)
    if x1 <= x0 or y1 <= y0:
        return 0.0
    return bw.crop((x0, y0, x1, y1)).histogram()[0] / ((x1 - x0) * (y1 - y0))


def _inset(box: BBox, d: float) -> BBox:
    return box[0] + d, box[1] + d, box[2] - d, box[3] - d


class _Box(NamedTuple):
    """A closed rectangle of rules: two horizontals and the verticals between them."""
    bbox: BBox   # the sides' centre lines
    top: _Rule
    bottom: _Rule
    ink: float   # inside, clear of the sides


class _Page:
    """One page's rules and lines, and the queries the shape rules make of them."""

    def __init__(self, image: Image, lines: Sequence[Line]):
        self.bw = image.point(lambda v: 0 if v < DARK else 255)
        self.width = image.width / SCALE
        self.h = sorted(_rules(self.bw), key=lambda r: r.at)
        self.v = sorted(_rules(self.bw.transpose(Transpose.TRANSPOSE)), key=lambda r: r.at)
        self.v_at = [r.at for r in self.v]
        self.lines = [l for l in lines if not l.rotated and any(c.isalnum() for c in l.text)]

    def ink(self, box: BBox) -> float:
        return _ink(self.bw, box)

    def verticals(self, x0: float, x1: float, top: float, bottom: float) -> list[float]:
        """The x of each vertical rule between x0 and x1 that runs from top to bottom."""
        i = bisect.bisect_left(self.v_at, x0 - TOL)
        j = bisect.bisect_right(self.v_at, x1 + TOL)
        xs: list[float] = []
        for r in self.v[i:j]:
            if r.spans(top, bottom) and (not xs or r.at - xs[-1] > TOL):
                xs.append(r.at)
        return xs

    def rule_over(self, line: Line) -> _Rule | None:
        """The rule a caption hangs from: the nearest one at most CAPTION_DROP above the line
        that runs on under its first words."""
        under = min(line.x1, line.x0 + 24)
        return max((r for r in self.h if line.top - CAPTION_DROP <= r.at <= line.top + 1
                    and r.spans(line.x0, under)), key=lambda r: r.at, default=None)

    def boxes(self) -> list[_Box]:
        found: dict[tuple[int, ...], _Box] = {}
        for i, top in enumerate(self.h):
            for bottom in self.h[i + 1:]:
                height = bottom.at - top.at
                if height > MAX_BOX:
                    break
                lo, hi = max(top.lo, bottom.lo), min(top.hi, bottom.hi)
                if height < SQUARE_SIDE[0] or hi - lo < SQUARE_SIDE[0]:
                    continue
                for x0, x1 in pairwise(self.verticals(lo, hi, top.at, bottom.at)):
                    if x1 - x0 < SQUARE_SIDE[0]:
                        continue
                    bbox = (x0, top.at, x1, bottom.at)
                    key = tuple(round(v) for v in bbox)
                    if key not in found:
                        inside = _inset(bbox, min(1.5, (x1 - x0) / 4, height / 4))
                        found[key] = _Box(bbox, top, bottom, self.ink(inside))
        return list(found.values())



# -- shapes -----------------------------------------------------------------------------------

def _on_row(line: Line, box: BBox) -> bool:
    """The line's middle is level with the box, as forms._Planner._row reads it."""
    cy = (line.top + line.bottom) / 2
    return box[1] - 3 <= cy <= box[3] + 3


def _squares_and_combs(page: _Page, boxes: list[_Box], number: int) -> list[Candidate]:
    rows: dict[tuple[int, int], list[_Box]] = {}
    for box in boxes:
        rows.setdefault((id(box.top), id(box.bottom)), []).append(box)

    def grid(box: _Box) -> bool:
        """A box of about the same width shares its top or bottom rule: rows of a table."""
        return any((other.bottom is box.top or other.top is box.bottom)
                   and other.bbox[0] < box.bbox[2] - TOL and other.bbox[2] > box.bbox[0] + TOL
                   and abs(_width(other) - _width(box)) <= 0.3 * _width(box) for other in boxes)

    out: list[Candidate] = []
    combs: list[tuple[list[_Box], set[Doubt]]] = []
    for row in rows.values():
        row.sort(key=lambda b: b.bbox[0])
        runs: list[list[_Box]] = []
        for box in row:
            width = box.bbox[2] - box.bbox[0]
            usable = box.ink <= FILLED and COMB_WIDTH[0] <= width <= COMB_WIDTH[1]
            if not usable:
                runs.append([])
                continue
            if runs and runs[-1] and runs[-1][-1].bbox[2] == box.bbox[0] \
                    and abs(width - _width(runs[-1][-1])) <= 0.3 * width \
                    and box.ink <= BLANK and runs[-1][-1].ink <= BLANK:
                runs[-1].append(box)
            else:
                runs.append([box])
        for run in filter(None, runs):
            in_grid = any(grid(box) for box in run)
            if len(run) >= 2:
                combs.append((run, {Doubt.GRID_CELL} if in_grid else set()))
                continue
            box = run[0]
            w, h = _width(box), box.bbox[3] - box.bbox[1]
            if not (SQUARE_SIDE[0] <= min(w, h) and max(w, h) <= SQUARE_SIDE[1] and
                    max(w, h) <= 1.34 * min(w, h)):
                continue
            doubts = set()
            if in_grid:
                doubts.add(Doubt.GRID_CELL)
            if box.ink > BLANK:
                doubts.add(Doubt.INK_INSIDE)
            if not any(_on_row(l, box.bbox) and (
                    l.x1 > box.bbox[2] + 2 and l.x0 <= box.bbox[2] + RIGHT_GAP
                    or l.x1 <= box.bbox[0] + 2 and box.bbox[0] - l.x1 <= LEFT_GAP)
                    for l in page.lines):
                doubts.add(Doubt.NO_CAPTION)
            out.append(Candidate(number, Shape.SQUARE, box.bbox, doubts=frozenset(doubts)))
    spans = [_span(run) for run, _ in combs]
    for (run, doubts), bbox in zip(combs, spans):
        # The runs of one number (SSN 3-2-4) sit on one row a box or two apart, under one
        # caption.
        number_ = [bbox]
        for box in number_:
            number_ += [s for s in spans if s not in number_ and abs(s[1] - box[1]) <= TOL
                        and max(s[0], box[0]) - min(s[2], box[2]) <= 2 * _width(run[0])]
        if len(run) == 2 and len(number_) == 1:
            doubts.add(Doubt.SHORT_COMB)
        whole = (min(s[0] for s in number_), bbox[1], max(s[2] for s in number_), bbox[3])
        if not any(_caption_above(l, whole) or _caption_left(l, whole) for l in page.lines):
            doubts.add(Doubt.NO_CAPTION)
        out.append(Candidate(number, Shape.COMB, bbox, cells=len(run), doubts=frozenset(doubts)))
    return out


def _width(box: _Box) -> float:
    return box.bbox[2] - box.bbox[0]


def _span(run: list[_Box]) -> BBox:
    return run[0].bbox[0], run[0].bbox[1], run[-1].bbox[2], run[0].bbox[3]


def _caption_above(line: Line, box: BBox) -> bool:
    return (-3 <= box[1] - line.bottom <= ABOVE_GAP
            and line.x0 < box[2] and line.x1 > box[0] - 6)


def _caption_left(line: Line, box: BBox, reach: float = LEFT_GAP) -> bool:
    return _on_row(line, box) and line.x1 <= box[0] + 2 and box[0] - line.x1 <= reach


def _cells(page: _Page, number: int) -> tuple[list[Candidate], set[_Rule]]:
    """Blank strips of ruled bands, each under the caption printed at the top of its band.
    Also the rules every band found is bounded by, so they are not taken for underlines."""
    seen: set[tuple[int, ...]] = set()
    edges: set[_Rule] = set()
    out: list[Candidate] = []
    for line in page.lines:
        top = page.rule_over(line)
        if top is None:
            continue
        under = min(line.x1, line.x0 + 24)
        bottoms = [r for r in page.h if line.bottom - 1 <= r.at <= top.at + MAX_CELL
                   and r.spans(line.x0, under)]
        if not bottoms:
            continue
        bottom = min(bottoms, key=lambda r: r.at)
        sides = page.verticals(max(top.lo, bottom.lo), min(top.hi, bottom.hi), top.at, bottom.at)
        left = max([x for x in sides if x <= line.x0 + 1], default=max(top.lo, bottom.lo))
        right = min([x for x in sides if x > line.x0 + 1], default=min(top.hi, bottom.hi))
        cell = (left, top.at, right, bottom.at)
        key = tuple(round(v) for v in cell)
        if key in seen or right - left < MIN_UNDERLINE:
            continue
        seen.add(key)
        edges.update((top, bottom))
        inside = [l for l in page.lines
                  if left <= (l.x0 + l.x1) / 2 <= right and top.at <= (l.top + l.bottom) / 2 <= bottom.at]
        strip_top = max(l.bottom for l in [line, *inside])
        if bottom.at - strip_top < MIN_STRIP:
            continue
        ink = page.ink((left + 2, strip_top + 1, right - 2, bottom.at - 1.5))
        if ink > FILLED:
            continue
        multiline = bottom.at - strip_top >= MULTILINE
        bbox = (left + 1.5, strip_top if multiline else max(strip_top, bottom.at - FIELD_HEIGHT),
                right - 1, bottom.at)
        doubts = {Doubt.INK_INSIDE} if ink > BLANK else set()
        if _slack(page, (left, strip_top, right, bottom.at), top):
            doubts.add(Doubt.GRID_CELL)
        out.append(Candidate(number, Shape.CELL, bbox, multiline=multiline,
                             doubts=frozenset(doubts)))
    return out, edges


def _slack(page: _Page, strip: BBox, top: _Rule) -> bool:
    """Text runs on level with the blank strip elsewhere in its ruled band: the strip is the
    slack under a short entry of a table row, not a place to write. A caption that starts a
    cell of its own under a rule of its own (fw9's "6 City" beside the requester's box) does
    not count."""
    return any(l.top < strip[3] - 1 and l.bottom > strip[1] + 1
               and top.lo <= l.x0 <= top.hi and not strip[0] <= (l.x0 + l.x1) / 2 <= strip[2]
               and ((own := page.rule_over(l)) is None or own.at <= top.at + TOL)
               for l in page.lines)


def _underlines(page: _Page, taken: set[_Rule], number: int) -> list[Candidate]:
    out: list[Candidate] = []
    for rule in page.h:
        length = rule.hi - rule.lo
        if rule in taken or length < MIN_UNDERLINE or length > MAX_RULE * page.width:
            continue
        if page.verticals(rule.lo - TOL, rule.lo + TOL, rule.a - 2, rule.a) or \
                page.verticals(rule.hi - TOL, rule.hi + TOL, rule.a - 2, rule.a):
            continue  # a side of a frame or a table
        if page.ink((rule.lo, rule.b, rule.hi, rule.b + 2)) > 0.5:
            continue  # the edge of a black bar
        bbox = (rule.lo, rule.at - WRITE_ABOVE, rule.hi, rule.at)
        ink = page.ink((rule.lo + 1, rule.a - WRITE_ABOVE, rule.hi - 1, rule.a - 1))
        if ink > FILLED:
            continue
        doubts = set()
        if ink > BLANK:
            doubts.add(Doubt.INK_INSIDE)
        if length > LONG_RULE * page.width:
            doubts.add(Doubt.LONG_RULE)
        if any(l.top < rule.a - 2 and l.bottom > bbox[1] + 2 and l.x0 < rule.hi and l.x1 > rule.lo
               and not LEADER.fullmatch(l.text) for l in page.lines if not _caption_left(l, bbox, 0)):
            doubts.add(Doubt.TEXT_INSIDE)
        if not any(_caption_left(l, bbox, 2 * LEFT_GAP) or _caption_above(l, bbox)
                   or 0 <= l.top - rule.at <= ABOVE_GAP and l.x0 >= rule.lo - 6 and l.x0 < rule.hi
                   for l in page.lines):
            doubts.add(Doubt.NO_CAPTION)
        out.append(Candidate(number, Shape.UNDERLINE, bbox, doubts=frozenset(doubts)))
    return out


def propose(image: Image, lines: Sequence[Line], page: int) -> list[Candidate]:
    """Every candidate on one page, in (top, x0) order. `image` is the page in mode "L" at
    SCALE px per point."""
    scan = _Page(image, lines)
    boxes = scan.boxes()
    found = _squares_and_combs(scan, boxes, page)
    cells, edges = _cells(scan, page)
    found += cells
    taken = edges | {b.top for b in boxes} | {b.bottom for b in boxes}
    found += _underlines(scan, taken, page)
    if sum(c.certain for c in found) < MIN_CERTAIN:
        found = [replace(c, doubts=c.doubts | {Doubt.FEW_FIELDS}) for c in found]
    return sorted(found, key=lambda c: (c.bbox[1], c.bbox[0]))


# -- OCR repair -------------------------------------------------------------------------------

def scrub(lines: Sequence[Line], candidates: Sequence[Candidate]) -> list[Line]:
    """The page's lines with OCR noise that a kept candidate explains taken out: the glyphs
    OCR reads a checkbox square as ("O", "]", "[") and leader dots before an underline, so the
    form rules can bind the captions. Lines that touch no candidate come back unchanged."""
    squares = [c.bbox for c in candidates if c.shape is Shape.SQUARE]
    targets = [c.bbox for c in candidates if c.shape in (Shape.UNDERLINE, Shape.SQUARE)]
    out: list[Line] = []
    for line in lines:
        if LEADER.fullmatch(line.text) and any(_caption_left(line, b, 2 * LEFT_GAP)
                                               for b in targets):
            continue
        on_line = [b for b in squares if _on_row(line, b)
                   and line.x0 - 2 <= (b[0] + b[2]) / 2 <= line.x1]
        if on_line:
            words = line.text.split(" ")
            junk = [i for i, w in enumerate(words) if BOX_GLYPHS.fullmatch(w)]
            if len(junk) == len(on_line):
                for i in junk:
                    words[i] = MARKER
                line = replace(line, text=" ".join(words))
        out.append(line)
    return out


def detect(pdf: Path, number: int, lines: Sequence[Line]) -> list[Candidate]:
    """Render page `number` of `pdf` at SCALE in grayscale and propose. Picklable, for the
    pool; the caller holds the pdfium lock when it runs in-process."""
    import pypdfium2 as pdfium

    doc = pdfium.PdfDocument(pdf)
    try:
        page = doc[number - 1]
        try:
            image = page.render(scale=SCALE, grayscale=True).to_pil().convert("L")
        finally:
            page.close()
    finally:
        doc.close()
    return propose(image, lines, number)
