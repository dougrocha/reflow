"""extract.grid: the cell search returns the cells pdfplumber's returns, in the same order."""

from pathlib import Path

import pdfplumber
from hypothesis import given, settings
from hypothesis import strategies as st
from pdfplumber.table import TableFinder, edges_to_intersections, intersections_to_cells

from reflow.extract.grid import RuledFinder, cells_of
from reflow.extract.tables import _extract

SAMPLES = Path(__file__).resolve().parent.parent / "samples"


def _edge(orientation: str, a: int, b: int, c: int) -> dict:
    """A rule on a grid of 10 pt: `a` is its fixed coordinate, b..c its extent."""
    lo, hi = sorted((b, c))
    if orientation == "h":
        return {"orientation": "h", "x0": lo * 10.0, "x1": hi * 10.0, "top": a * 10.0, "bottom": a * 10.0}
    return {"orientation": "v", "x0": a * 10.0, "x1": a * 10.0, "top": lo * 10.0, "bottom": hi * 10.0}


rules = st.builds(_edge, st.sampled_from("hv"), st.integers(0, 8), st.integers(0, 8), st.integers(0, 8))


@settings(max_examples=400, deadline=None)
@given(st.lists(rules, max_size=40))
def test_the_cells_are_pdfplumbers_cells_in_its_order(edges):
    intersections = edges_to_intersections(edges, 3, 3)
    assert cells_of(intersections) == intersections_to_cells(intersections)


@settings(max_examples=100, deadline=None)
@given(st.integers(2, 7), st.integers(2, 7), st.lists(st.tuples(st.integers(0, 6), st.integers(0, 6)), max_size=6))
def test_a_ruled_grid_with_gaps_gives_the_same_cells(columns, rows, gaps):
    edges = [_edge("h", y, 0, columns) for y in range(rows + 1)] \
        + [_edge("v", x, 0, rows) for x in range(columns + 1)]
    for x, y in gaps:   # a short rule between two grid lines is missing
        edges.append(_edge("h", y, x, x + 1))
    intersections = edges_to_intersections(edges, 3, 3)
    assert cells_of(intersections) == intersections_to_cells(intersections)


def test_a_page_of_a_real_document_has_the_same_tables():
    with pdfplumber.open(SAMPLES / "fw9.pdf") as pdf:
        for page in pdf.pages[:3]:
            ours, theirs = RuledFinder(page), TableFinder(page)
            assert ours.cells == theirs.cells
            assert [t.cells for t in ours.tables] == [t.cells for t in theirs.tables]
            assert [t.bbox for t in ours.tables] == [t.bbox for t in theirs.tables]


def test_the_text_of_a_table_is_what_table_extract_gives():
    seen = 0
    for name in ("fw9", "resnet"):
        with pdfplumber.open(SAMPLES / f"{name}.pdf") as pdf:
            for page in pdf.pages[:6]:
                for table in RuledFinder(page).tables:
                    assert _extract(page, table) == table.extract()
                    seen += 1
    assert seen
