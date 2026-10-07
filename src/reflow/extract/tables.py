"""Ruled-table detection with pdfplumber's table finder.

pdfplumber is slow (~6x pypdfium2), so it only runs on candidate pages: pages with
enough vector drawing operations to hold a ruled table. Its default "lines" strategy
finds tables drawn with rules; tables laid out with whitespace alone aren't found.
Run it on the normalized copy (see reflow.ingest.normalize).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

import pdfplumber

from reflow.extract import Drawing
from reflow.model import BBox

# A page needs at least this many ruling strokes to be worth checking.
MIN_PATHS = 4


@dataclass
class TableData:
    page: int
    bbox: BBox  # top-left coordinates, like the model
    rows: list[list[str | None]]  # None marks a cell merged into the one on its left


def candidate_pages(drawings_by_page: dict[int, list[Drawing]]) -> list[int]:
    return [n for n, drawings in drawings_by_page.items()
            if sum(d.rules for d in drawings) >= MIN_PATHS]


def find_tables(path: Path, pages: Iterable[int]) -> dict[int, list[TableData]]:
    found: dict[int, list[TableData]] = {}
    with pdfplumber.open(path) as pdf:
        for n in pages:
            page = pdf.pages[n - 1]
            try:
                for table in page.find_tables():
                    rows = [[_clean(c) for c in row] for row in table.extract()]
                    if len(rows) < 2 or max(len(r) for r in rows) < 2:
                        continue
                    if not any(c for row in rows for c in row):
                        continue
                    x0, top, x1, bottom = table.bbox
                    found.setdefault(n, []).append(TableData(
                        n, (round(x0, 2), round(top, 2), round(x1, 2), round(bottom, 2)), rows))
            finally:
                page.close()
    return found


def _clean(cell: str | None) -> str | None:
    if cell is None:
        return None
    return " ".join(cell.split())
