"""extract.grid: the cell search returns the cells pdfplumber's returns, in the same order."""

from pathlib import Path

import pdfplumber
from hypothesis import given, settings
from hypothesis import strategies as st
from pdfplumber.table import TableFinder, edges_to_intersections, intersections_to_cells

from reflow.extract.grid import RuledFinder, cells_of
from reflow.extract.pagecontent import WORD_GAP
from reflow.extract.tables.ruled import _extract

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



def _near(orientation: str, a: float, b: float, c: float) -> dict:
    """A rule off the 10 pt grid by a fraction of a point, so edges almost meet or almost repeat."""
    lo, hi = sorted((b, c))
    if orientation == "h":
        return {"orientation": "h", "x0": lo, "x1": hi, "top": a, "bottom": a}
    return {"orientation": "v", "x0": a, "x1": a, "top": lo, "bottom": hi}


# A rule's position takes one of two offsets, so rules still line up into cells; its ends are off
# the grid by any fraction, so edges almost meet.
position = st.builds(lambda n, offset: n * 10.0 + offset, st.integers(0, 8),
                     st.sampled_from([0.0, 0.3]))
end = st.builds(lambda n, offset: n * 10.0 + offset, st.integers(0, 8),
                st.floats(-2.5, 2.5, allow_nan=False, allow_infinity=False))
near_rules = st.builds(_near, st.sampled_from("hv"), position, end, end)


@settings(max_examples=400, deadline=None)
@given(st.lists(near_rules, max_size=40), st.floats(0, 5), st.floats(0, 5))
def test_fractional_and_near_duplicate_rules_give_pdfplumbers_cells(edges, x_tol, y_tol):
    edges = edges + edges[: len(edges) // 3]   # some rules drawn twice
    intersections = edges_to_intersections(edges, x_tol, y_tol)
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
    # With words split at WORD_GAP font sizes: resnet's pdfTeX cells space their words by
    # kerning, which pdfplumber's default 3 pt misses ("outputsize").
    seen = 0
    for name in ("fw9", "resnet"):
        with pdfplumber.open(SAMPLES / f"{name}.pdf") as pdf:
            for page in pdf.pages[:6]:
                for table in RuledFinder(page).tables:
                    assert _extract(page, table) == table.extract(x_tolerance_ratio=WORD_GAP)
                    seen += 1
    assert seen
