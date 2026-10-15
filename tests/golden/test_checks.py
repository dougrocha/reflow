"""Unit tests for the golden check helpers. Fast and unmarked, so the default run includes them."""

from __future__ import annotations

import pytest

from checks import CHECKS, SHELL_CHECKS, CheckFailed, parse_html


def _table(spec: dict, html: str) -> None:
    CHECKS["table"](spec, parse_html(html), lambda: "")


def test_exact_counts_colspan_in_the_row_width():
    html = ("<table><tr><th colspan='2'>Method</th></tr>"
            "<tr><td>a</td><td>b</td></tr></table>")
    _table({"rows": 2, "cols": 2, "exact": True}, html)
    # Without exact, the minimum counts raw cells, so a single colspan=2 cell is only 1 column.
    with pytest.raises(CheckFailed):
        _table({"rows": 1, "cols": 2}, "<table><tr><th colspan='2'>M</th></tr></table>")


def test_exact_counts_rowspan_in_the_rows_below():
    # Row 2 has two cells, but the rowspan from row 1 fills column 0, so it covers 3 columns.
    html = ("<table><tr><th rowspan='2'>Method</th><th>top-1</th><th>top-5</th></tr>"
            "<tr><td>28.5</td><td>9.9</td></tr></table>")
    _table({"rows": 2, "cols": 3, "exact": True}, html)


def test_exact_requires_every_row_to_span_all_columns():
    # The raw count is 3 at the top, so the minimum passes; exact sees the 2-wide second row.
    html = "<table><tr><td>a</td><td>b</td><td>c</td></tr><tr><td>1</td><td>2</td></tr></table>"
    _table({"rows": 2, "cols": 3}, html)
    with pytest.raises(CheckFailed, match=r"row widths \[3, 2\]"):
        _table({"rows": 2, "cols": 3, "exact": True}, html)


def test_exact_requires_the_row_count_to_match():
    html = "<table><tr><td>a</td></tr><tr><td>b</td></tr></table>"
    _table({"rows": 1, "cols": 1}, html)  # a minimum: two rows is enough
    with pytest.raises(CheckFailed, match="2 rows"):
        _table({"rows": 1, "cols": 1, "exact": True}, html)


def test_exact_still_checks_cells():
    html = "<table><tr><td>a</td><td>b</td></tr></table>"
    with pytest.raises(CheckFailed, match="missing cells \\['c'\\]"):
        _table({"rows": 1, "cols": 2, "exact": True, "cells": ["a", "c"]}, html)


def test_exact_passes_when_any_table_on_the_page_matches():
    chart = "<table><tr><td>axis</td></tr></table>"
    real = "<table><tr><td>x</td><td>y</td></tr><tr><td>1</td><td>2</td></tr></table>"
    _table({"rows": 2, "cols": 2, "exact": True, "cells": ["y", "2"]}, chart + real)


def test_non_exact_minimums_are_unchanged():
    html = "<table><tr><td>a</td><td>b</td><td>c</td></tr><tr><td>1</td></tr></table>"
    _table({"rows": 2, "cols": 3, "cells": ["a", "1"]}, html)


def test_shell_contains_reads_the_document_shell():
    shell = parse_html("<header><h1>Deep Residual Learning</h1></header>"
                       "<div class='pg'>Body text</div>")
    SHELL_CHECKS["shell_contains"](["Deep Residual Learning"], shell)
    with pytest.raises(CheckFailed):
        SHELL_CHECKS["shell_contains"](["Body text is not the title"], shell)
