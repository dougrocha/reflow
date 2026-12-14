"""The reading of a TABLE node that the transcript and the Ask passages share: its header band,
its cells on the grid, and the columns of figures the transcript aligns to the end."""

from __future__ import annotations

import re
from collections import Counter

from reflow.model import Node, Role
from reflow.patterns import NUMBER


def header_rows(rows: list[Node]) -> list[Node]:
    """The header band: every leading row whose cells are all column headers (a TH with no
    scope), so a span that starts in one header row and runs into the next stays in one band."""
    header = []
    for tr in rows:
        if not tr.children or not all(c.role == Role.TH and "scope" not in c.attrs
                                      for c in tr.children):
            break
        header.append(tr)
    return header


# A figure, as a column of amounts, counts, percentages and dashes prints it: "$ 8,426,474",
# "$ (64,760)", "14.7%", "-", "0.830", "1,234*". A note mark set after it as a superscript
# ("1999⁹"), or a mark of significance before it ("*–4.0"), does not change that.
FIGURE = NUMBER
# ... and one printed without its leading zero, as a table of shares, correlations or cents
# prints it: ".83", "−.5", "(.25)", "$.83", "$ (.25)". The signs around it are NUMBER's.
POINT_FIGURE = re.compile(r"^(?:\$\s?)?[(\[]?[-–—−\u00ad+]?\$?\.\d+%?[)\]]?(?:[*†‡§]\d?)?$")
NOTE_MARK = re.compile(r"^[*†‡§]+|[⁰¹²³⁴⁵⁶⁷⁸⁹]+$")
# A statistical table's symbol for a figure it cannot give ("N", "(NA)", "(X)", "Z"), or a cell
# that only says so: neither a figure nor text, it counts for neither.
NO_FIGURE = re.compile(r"^\(?(?:[A-Z]{1,2}|N/?A|n/?a)\)?$")
FIGURE_SHARE = 0.8   # a column is figures when this share of its filled body cells are
MIN_FIGURES = 2      # ... and at least this many


def grid(rows: list[Node]) -> list[list[tuple[Node, int, int]]]:
    """Each row's cells, each with the grid column it starts in and the columns it spans: a
    cell takes the first column the rowspans of the rows above leave free."""
    taken: set[tuple[int, int]] = set()
    out: list[list[tuple[Node, int, int]]] = []
    for r, tr in enumerate(rows):
        col, cells = 0, []
        for c in tr.children:
            if c.role not in (Role.TD, Role.TH):
                continue
            while (r, col) in taken:
                col += 1
            span = max(1, int(c.attrs.get("colspan") or 1))
            down = max(1, int(c.attrs.get("rowspan") or 1))
            taken.update((r + dr, col + dc) for dr in range(down) for dc in range(span))
            cells.append((c, col, span))
            col += span
        out.append(cells)
    return out


def is_figure(text: str) -> bool:
    figure = NOTE_MARK.sub("", " ".join(text.split()))
    return bool(FIGURE.match(figure) or POINT_FIGURE.match(figure))


def figure_columns(rows: list[Node], header: int) -> set[int]:
    """The grid columns of a table whose body (the rows after the `header` band) is figures: of
    its data cells that fill one column, at least MIN_FIGURES, and FIGURE_SHARE of those with
    text, are figures. A row header (a TH in the body) is a label, never a figure. The decision
    is per column, so a column's cells line up the same way down the table."""
    figures: Counter[int] = Counter()
    filled: Counter[int] = Counter()
    for cells in grid(rows)[header:]:
        for c, col, span in cells:
            text = (c.text or "").strip()
            if span != 1 or not text or NO_FIGURE.match(text):
                continue
            filled[col] += 1
            figures[col] += c.role == Role.TD and is_figure(text)
    return {col for col, n in figures.items() if n >= MIN_FIGURES and n >= FIGURE_SHARE * filled[col]}
