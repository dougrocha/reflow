"""extract.grid: the cell search returns the cells pdfplumber's returns, in the same order."""


from pdfplumber.table import TableFinder
from pdfplumber.utils import rect_to_edges

from reflow.extract.grid import RuledFinder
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
