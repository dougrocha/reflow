"""What a table is (`TableData`) and what a cell that is a number looks like."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from reflow.extract.lines import SOFT_HYPHEN
from reflow.model import BBox

# A cell that is a number: 1,234 / –426 / (12) / 8.43† / 9% / $1,000 / $ (1,000), or a dash for
# "none". A soft hyphen (U+00AD) is the minus sign of some exports. A currency sign may stand
# apart from its figure ("$ 8,426,474").
NUMBER = re.compile(rf"^(?:\$\s?)?[(\[]?[-–—−{SOFT_HYPHEN}+]?\$?\d[\d,]*(?:\.\d+)?%?[)\]]?[*†‡§]?\d?$"
                    rf"|^(?:\$\s?)?[-–—−{SOFT_HYPHEN}]$")


MIN_FILL = 0.4  # share of a table's cells that hold text or numbers (sparse schedules stay)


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


def looks_numeric(text: str | None) -> bool:
    return bool(text) and bool(NUMBER.match(text.strip()))
