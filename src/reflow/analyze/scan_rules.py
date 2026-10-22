"""The places to fill in on a scanned form page, found by rules from the page image and its OCR
lines: underlines, blank ruled cells, comb digit boxes and checkbox squares.

Pure: a grayscale image and the page's lines in, candidates out. No model, no Run, no pdfium
(except `detect`, the worker entry, which renders the page). PIL only; numpy is not a
dependency. Coordinates are points, top-left origin, like Line.bbox and Widget.bbox.

A candidate is certain exactly when it has no doubts. Doubts are the only route to "asked":
the scan-field assist (analyze.scan_fields) asks the model about candidates with doubts, and
the rules alone keep only the certain ones.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from reflow.model import BBox

if TYPE_CHECKING:
    from PIL.Image import Image

    from reflow.extract import Line

SCALE = 150 / 72   # px per point the page is read at: 150 dpi, a scan's usual resolution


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


def propose(image: Image, lines: Sequence[Line], page: int) -> list[Candidate]:
    """Every candidate on one page, in (top, x0) order. `image` is the page in mode "L" at
    SCALE px per point."""
    raise NotImplementedError


def scrub(lines: Sequence[Line], candidates: Sequence[Candidate]) -> list[Line]:
    """The page's lines with OCR noise that a kept candidate explains taken out: the glyphs
    OCR reads a checkbox square as ("O", "]", "[") and leader dots before an underline, so the
    form rules can bind the captions. Lines that touch no candidate come back unchanged."""
    raise NotImplementedError


def detect(pdf: Path, number: int, lines: Sequence[Line]) -> list[Candidate]:
    """Render page `number` of `pdf` at SCALE in grayscale and propose. Picklable, for the
    pool; the caller holds the pdfium lock when it runs in-process."""
    raise NotImplementedError
