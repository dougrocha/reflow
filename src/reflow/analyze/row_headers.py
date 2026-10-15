"""Row headers and header ids for data tables (phase-next U8; #51).

A post-pass over TABLE nodes, whichever engine made them, so neither tables.py nor
layout.table_node changes (both are being edited by the point-fix workers). It reads the
cells themselves: a column is numeric when at least NUMERIC_SHARE of its data cells are
numbers (table_evidence.is_number); when column 0 is text and a numeric column follows,
the column-0 data cells become TH scope="row". Spanned header bands (a TH with colspan
over a second header row) get ids and the data cells get `headers` listing them, so a
screen reader announces both levels.

Writes attrs only: cell.role = TH, cell.attrs["scope"] = "row"; cell.attrs["id"] on header
cells of multi-row bands; cell.attrs["headers"] = [ids]. render.html reads them (U36).
"""

from __future__ import annotations

from reflow.model import Node

NUMERIC_SHARE = 0.6
MIN_DATA_ROWS = 2


def mark_row_headers(table: Node) -> bool:
    """Promote column 0 to row headers when the table is a label-plus-numbers table.
    Returns True when it changed anything. Docling tables that already carry scope="row"
    are left alone."""
    # TODO(U8): rows = TR children; header = first attrs["header_rows"] rows (or rows whose
    # cells are all TH); data = the rest; per column j: share of is_number over data cells.
    raise NotImplementedError("phase-next U8: row_headers.mark_row_headers")


def link_header_bands(table: Node) -> bool:
    """For a header band of two or more rows with spanning cells: give each header cell an
    id "<table id>-h<r>-<c>" and each data cell `headers` naming the cells above it."""
    raise NotImplementedError("phase-next U8: row_headers.link_header_bands")


def apply(root: Node) -> dict[str, int]:
    """Run both over every TABLE under `root`; returns counts {"row_headers": n, "bands": n}."""
    raise NotImplementedError("phase-next U8: row_headers.apply")
