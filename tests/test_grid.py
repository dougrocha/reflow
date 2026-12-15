"""extract.grid: the cell search returns the cells pdfplumber's returns, in the same order."""

import random

import numpy as np
import pytest
from pdfplumber.table import TableFinder
from pdfplumber.utils import rect_to_edges

from reflow.extract.grid import BACKGROUND_SHARE, COVER_SLACK, RuledFinder, covered_fills
from reflow.extract.tables.ruled import (
    _between_bands,
    _extract,
    _header_block,
    _join_block_rows,
)


def _fill(x0: float, top: float, x1: float, bottom: float, colour: object = 0.9, **more) -> dict:
    return {"x0": x0, "top": top, "x1": x1, "bottom": bottom, "fill": True, "stroke": False,
            "non_stroking_color": colour, **more}


def test_a_page_background_leaves_the_cells_of_a_table_alone():
    # Each cell is a fill, the rows alternating grey and white, on a white page: no rules.
    white, grey = (1, 1, 1), (0.9, 0.9, 0.9)
    cells = [_fill(100 + 100 * c, 100 + 20 * r, 200 + 100 * c, 120 + 20 * r,
                   grey if r % 2 == 0 else white) for r in range(6) for c in range(3)]
    page = _Rects([_fill(0, 0, 612, 792, white), *cells])
    [table] = RuledFinder(page).tables
    assert [len(row.cells) for row in table.rows] == [3] * 6


def _cell(x0: float, top: float, x1: float, bottom: float, colour: object = 0.0) -> list[dict]:
    """A cell's four rules, each a thin black fill, as Word draws a border."""
    return [_fill(x0, top, x1, top + 0.5, colour), _fill(x0, bottom, x1, bottom + 0.5, colour),
            _fill(x0, top, x0 + 0.5, bottom, colour), _fill(x1, top, x1 + 0.5, bottom + 0.5, colour)]


class _Rects:
    """The part of a pdfplumber page that RuledFinder reads: its rectangles as edges."""
    lines: list = []
    curve_edges: list = []
    bbox = (0.0, 0.0, 612.0, 792.0)

    def __init__(self, rects: list[dict]):
        self.rects = [{**r, "width": r["x1"] - r["x0"], "height": r["bottom"] - r["top"],
                       "y0": -r["bottom"], "y1": -r["top"], "doctop": r["top"],
                       "object_type": "rect"} for r in rects]
        self.edges = [e for r in self.rects for e in rect_to_edges(r)]


def test_the_padding_of_a_shaded_cell_is_no_column():
    grid = [r for x in (100, 200) for y in (100, 120) for r in _cell(x, y, x + 100, y + 20)]
    shade = [_fill(100.5, 100.5, 200, 120), _fill(105, 102, 195, 118),
             _fill(200.5, 100.5, 300, 120), _fill(205, 102, 295, 118)]
    page = _Rects(grid + shade)
    assert len(TableFinder(page).cells) > 4   # pdfplumber: the text areas' sides are rules
    [table] = RuledFinder(page).tables
    assert [len(row.cells) for row in table.rows] == [2, 2]
    assert len(table.cells) == 4


def _word(text: str, x: float, top: float, size: float = 10.0) -> list[dict]:
    return [{"text": ch, "x0": x + k * size / 2, "x1": x + (k + 1) * size / 2, "top": top,
             "bottom": top + size, "doctop": top, "size": size, "height": size, "width": size / 2,
             "upright": True, "fontname": "F", "object_type": "char"} for k, ch in enumerate(text)]


def _banded(names: tuple[str, str]) -> _Rects:
    """Two grids of two rows by two columns, each under a bar 5 pt high, drawn as one grid;
    the lower one's column names are `names`."""
    rects = [_fill(100, 95, 300.5, 100, (1, 0.8, 0)), _fill(100, 140.5, 300.5, 145, (1, 0.8, 0)),
             _fill(100, 145, 300.5, 145.5, 0.0), _fill(100, 140, 100.5, 145.5, 0.0),
             _fill(300, 140, 300.5, 145.5, 0.0)]
    rects += [r for top in (100, 120, 145, 165) for x in (100, 200)
              for r in _cell(x, top, x + 100, top + 20)]
    page = _Rects(rects)
    page.chars = [c for text, x, top in (
        ("Item", 110, 105), ("Needs", 210, 105), ("crown", 110, 125), ("chart", 210, 125),
        (names[0], 110, 150), (names[1], 210, 150), ("graft", 110, 170), ("film", 210, 170))
        for c in _word(text, x, top)]
    return page


def test_a_bar_over_a_table_is_no_row_and_the_column_names_again_start_a_table():
    page = _banded(("Item", "Needs"))
    [whole] = RuledFinder(page).tables
    assert len(whole.rows) == 6   # pdfplumber: each bar is a row of one cell
    upper, lower = _between_bands(page, [whole])
    assert _extract(page, upper) == [["Item", "Needs"], ["crown", "chart"]]
    assert _extract(page, lower) == [["Item", "Needs"], ["graft", "film"]]


def test_an_empty_row_that_holds_a_line_of_text_is_kept():
    page = _Rects([r for top in (100, 120, 140) for r in (
        _cell(100, top, 300, top + 20) if top == 120 else
        [*_cell(100, top, 200, top + 20), *_cell(200, top, 300, top + 20)])])
    page.chars = [c for text, x, top in (("Item", 110, 105), ("Needs", 210, 105),
                                         ("crown", 110, 145), ("chart", 210, 145))
                  for c in _word(text, x, top)]
    [table] = _between_bands(page, RuledFinder(page).tables)
    assert len(table.rows) == 3


def _box(x0: float, top: float, x1: float, bottom: float) -> tuple[float, float, float, float]:
    return (x0, top, x1, bottom)


def test_a_heading_over_the_names_of_its_columns_is_two_header_rows():
    # "User Roles" stands beside both rows; "Areas" spans three columns over their names.
    rows = [["User Roles", None, "Areas", None, None], [None, None, "Eligibility", "Training", "Claims"],
            ["1", "General", "x", "x", ""], ["2", "Other", "x", "", ""]]
    grid = [[_box(0, 0, 100, 30), None, _box(100, 0, 250, 15), None, None],
            [None, None, _box(100, 15, 150, 30), _box(150, 15, 200, 30), _box(200, 15, 250, 30)],
            [_box(0, 30, 20, 45), _box(20, 30, 100, 45), _box(100, 30, 150, 45),
             _box(150, 30, 200, 45), _box(200, 30, 250, 45)],
            [_box(0, 45, 20, 60), _box(20, 45, 100, 60), _box(100, 45, 150, 60),
             _box(150, 45, 200, 60), _box(200, 45, 250, 60)]]
    assert _header_block(rows, grid) == 2
    joined, _ = _join_block_rows(rows[2:], grid[2:])
    assert joined == rows[2:]
    # With a figure among the names it is a record, and stays one row.
    rows[1][3] = "12"
    assert _header_block(rows, grid) == 0
    # With an empty cell it is no header either.
    rows[1][3] = ""
    assert _header_block(rows, grid) == 0


_BIG = _fill(100, 100, 200, 140)
_SMALL = _fill(110, 110, 190, 130)


@pytest.mark.parametrize(("rects", "covered"), [
    pytest.param([], set(), id="no fills"),
    pytest.param([_BIG, {**_SMALL, "fill": False}], set(), id="one fill"),
    pytest.param([_BIG, _SMALL], {1}, id="on an earlier fill"),
    pytest.param([_SMALL, _BIG], {0}, id="under a later one"),
    pytest.param([_BIG, _BIG, _BIG], {1, 2}, id="the later of one box"),
    pytest.param([{**_SMALL, "fill": False}, _BIG, _SMALL], {2}, id="indexes of all rects"),
    pytest.param([_BIG, {**_SMALL, "stroke": True}], set(), id="a stroked fill shows"),
    pytest.param([{**_BIG, "stroke": True}, _SMALL], {1}, id="a stroked fill covers"),
    pytest.param([_BIG, _fill(110, 110, 190, 130, 0.5)], set(), id="another colour"),
    pytest.param([_fill(100, 100, 200, 140, [1, 1, 1]), _fill(110, 110, 190, 130, (1, 1, 1))],
                 {1}, id="a colour as list or tuple"),
    pytest.param([_BIG, _fill(120, 115, 130, 125, 0.5), _SMALL], set(),
                 id="another colour in between"),
    pytest.param([_BIG, _fill(190, 110, 195, 130, 0.5), _SMALL], {2},
                 id="another colour in between that only touches"),
    pytest.param([_fill(120, 115, 130, 125, 0.5), _BIG, _SMALL], {2},
                 id="another colour before both"),
    pytest.param([_SMALL, _fill(120, 115, 130, 125, 0.5), _BIG], {0},
                 id="another colour under a later one"),
    pytest.param([_fill(COVER_SLACK, 0, 20, 20), _fill(0, 0, 10, 10)], {1},
                 id="outside by the slack"),
    pytest.param([_fill(COVER_SLACK * 1.1, 0, 20, 20), _fill(0, 0, 10, 10)], set(),
                 id="outside by more than the slack"),
])
def test_covered_fills(rects, covered):
    assert covered_fills(rects) == covered


@pytest.mark.parametrize(("page_area", "covered"), [
    (0.0, {1}),                               # the page is unknown: any fill covers
    (100 * 40 / BACKGROUND_SHARE, set()),     # a fill of just that share is the background
    (100 * 40 / BACKGROUND_SHARE + 1, {1}),
])
def test_a_fill_of_the_background_share_of_the_page_covers_nothing(page_area, covered):
    assert covered_fills([_BIG, _SMALL], page_area) == covered


def _covered_fills_with_numpy(rects, page_area):
    """`covered_fills` as it was written on numpy, the answer the plain one must give."""
    filled = [k for k, r in enumerate(rects) if r.get("fill")]
    if len(filled) < 2:
        return set()
    at = np.array(filled)
    box = np.array([[rects[k][side] for side in ("x0", "top", "x1", "bottom")] for k in filled],
                   dtype=float)
    names = {}
    colour = np.array([names.setdefault(
        tuple(c) if isinstance(c := rects[k]["non_stroking_color"], list) else c, len(names))
        for k in filled])
    may_cover = ((box[:, 2] - box[:, 0]) * (box[:, 3] - box[:, 1]) < BACKGROUND_SHARE * page_area
                 if page_area > 0 else np.ones(len(filled), dtype=bool))
    on = ((colour[:, None] == colour[None, :]) & may_cover[None, :]
          & (box[None, :, 0] <= box[:, None, 0] + COVER_SLACK)
          & (box[None, :, 1] <= box[:, None, 1] + COVER_SLACK)
          & (box[None, :, 2] >= box[:, None, 2] - COVER_SLACK)
          & (box[None, :, 3] >= box[:, None, 3] - COVER_SLACK))
    covered = set()
    for i, j in zip(*np.nonzero(on), strict=True):
        if i == j or rects[at[i]].get("stroke") or int(at[i]) in covered:
            continue
        if j > i:
            if np.all(np.abs(box[i] - box[j]) <= COVER_SLACK):
                continue
        else:
            between = slice(j + 1, i)
            if np.any((colour[between] != colour[i])
                      & (box[between, 0] < box[i, 2]) & (box[between, 2] > box[i, 0])
                      & (box[between, 1] < box[i, 3]) & (box[between, 3] > box[i, 1])):
                continue
        covered.add(int(at[i]))
    return covered


def test_covered_fills_gives_the_answers_numpy_gave():
    # Edges on a coarse grid, moved by about the slack, so boxes often nest, match and touch.
    random_ = random.Random(0)

    def edge(low: int) -> float:
        return low + random_.choice((0, 0, 0, 0.005, -0.005, 0.01, -0.01, 0.02, -0.02))

    def rect() -> dict:
        x0, top = random_.randrange(4) * 10, random_.randrange(4) * 10
        return _fill(edge(x0), edge(top), edge(x0 + random_.randrange(4) * 10),
                     edge(top + random_.randrange(4) * 10),
                     random_.choice((0.0, 0.5, [1, 1, 1], None)),
                     fill=random_.random() < 0.9, stroke=random_.random() < 0.1)

    answered = 0
    for _ in range(2000):
        rects = [rect() for _ in range(random_.randrange(30))]
        page_area = random_.choice((0.0, 200.0, 800.0, 1800.0, 10_000.0))
        covered = covered_fills(rects, page_area)
        assert covered == _covered_fills_with_numpy(rects, page_area), (rects, page_area)
        answered += len(covered)
    assert answered > 1000   # the inputs do cover fills
