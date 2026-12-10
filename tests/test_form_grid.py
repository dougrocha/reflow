"""A printed form ruled into boxes is read as a form, not as one table: the grid finder's
form layout (analyze.form_grid), the check boxes a form draws (analyze.drawn_boxes, extract.drawings)
and what the planner (analyze.forms) and the table repair (analyze.tables.repair) do for them.
Synthetic pages: boxes, lines and widgets at set positions."""

from __future__ import annotations



from reflow.analyze import drawn_boxes, form_grid
from reflow.analyze.forms import plan_forms
from reflow.extract.forms import Detection, DetectionSource, Widget
from reflow.extract.lines import Line
from reflow.extract.pages import PageContent
from reflow.extract.tables.cells import TableData
from reflow.analyze.tables.repair import unscramble_cells
from reflow.model import Role

SIZE = 6.0


def _line(x0: float, top: float, text: str, bold: bool = False, size: float = SIZE) -> Line:
    return Line(1, (x0, top, x0 + 3 * len(text), top + size), text, size, bold, False, "Arial")


def _square(x: float, top: float, side: float = 10.0) -> tuple[float, float, float, float]:
    return (x, top, x + side, top + side)


def _grid(rows: list[list[tuple[float, float, float, float] | None]], texts: list[list[str | None]]
          ) -> TableData:
    boxes = [b for row in rows for b in row if b is not None]
    return TableData(1, (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes),
                         max(b[3] for b in boxes)), texts, grid=rows)


def _form_page() -> tuple[TableData, list[Line]]:
    """Two columns of boxes of every size, each with a numbered caption at its top-left and room
    below, then a services band of four rows of one set of columns (a taller header and three
    lines)."""
    rows: list = []
    texts: list = []
    lines: list[Line] = []
    top = 10.0
    number = 1
    for split, height in ((100, 30), (70, 34), (120, 28), (90, 40), (80, 32)):
        rows.append([(10, top, split, top + height), (split, top, 190, top + height)])
        texts.append([f"{number}. A caption", f"{number + 1}. B caption"])
        lines += [_line(12, top + 2, f"{number}. A caption"), _line(split + 2, top + 2, f"{number + 1}. B caption")]
        number += 2
        top += height
    cols = [(10, 40), (40, 80), (80, 120), (120, 160), (160, 190)]
    for k in range(4):
        height = 20 if k == 0 else 12   # the header row is taller than the lines under it
        rows.append([(x0, top, x1, top + height) for x0, x1 in cols])
        heads = ["24. Date", "25. Area", "26. Tooth", "27. Number", "28. Surface"]
        texts.append(heads if k == 0 else [""] * 5)
        if k == 0:
            lines += [_line(x0 + 2, top + 2, head) for (x0, _), head in zip(cols, heads)]
        top += height
    return _grid(rows, texts), lines


def test_a_grid_of_numbered_boxes_is_a_form_and_its_repeated_rows_stay_a_table():
    table, lines = _form_page()
    kept, regions = form_grid.split([table], lines)
    assert [t.method for t in kept] == ["ruled"] and len(kept[0].rows) == 4
    assert kept[0].header_rows == 1 and max(len(r) for r in kept[0].rows) == 5
    assert len(regions) == 1 and regions[0].bbox[3] == 174
    assert len(regions[0].lines) == 10


def test_a_table_with_a_numbered_first_column_is_not_a_form():
    rows = [[(10, 10 + 12 * i, 40, 22 + 12 * i), (40, 10 + 12 * i, 100, 22 + 12 * i)] for i in range(20)]
    texts = [[f"{i + 1}.", "item"] for i in range(20)]
    lines = [l for i in range(20) for l in (_line(12, 12 + 12 * i, f"{i + 1}."), _line(42, 12 + 12 * i, "item"))]
    table = _grid(rows, texts)
    kept, regions = form_grid.split([table], lines)
    assert kept == [table] and regions == []


def test_the_items_come_in_the_printed_numbering_and_a_bar_goes_before_its_first_item():
    table, lines = _form_page()
    _, [region] = form_grid.split([table], lines + [_line(12, 160 - 4, "SECTION BAR", bold=True)])
    grid = form_grid.build(region, set(), [])
    texts = [n.text for n in grid.nodes]
    numbered = [t for t in texts if t[0].isdigit()]
    assert numbered == [f"{n}. {'A' if n % 2 else 'B'} caption" for n in range(1, 11)]
    # a bar under the last caption has no item below it: it stays last
    assert grid.nodes[-1].role == Role.H2 and grid.nodes[-1].text == "SECTION BAR"


def test_a_caption_that_wraps_stays_one_item_and_the_next_caption_starts_another():
    box = (10.0, 10.0, 100.0, 60.0)
    region = form_grid.Region(1, box, [box], [
        _line(12, 12, "52. Phone"), _line(22, 19, "Number ( ) -"), _line(12, 40, "53. Name")])
    texts = [n.text for n in form_grid.build(region, set(), []).nodes]
    assert texts == ["52. Phone Number ( ) -", "53. Name"]


def test_a_line_that_crosses_a_wall_is_cut_before_the_caption_after_it():
    left, right = (10.0, 10.0, 33.0, 40.0), (33.0, 10.0, 110.0, 40.0)
    line = _line(12, 12, "D ____ 32. Total Fee")
    region = form_grid.Region(1, (10, 10, 110, 40), [left, right], [line])
    # 3 points a character from x=12: the wall at x=33 is at character 7, where "32." starts
    cuts = form_grid.wall_cuts([region], [line])
    assert [p.text for p in cuts[id(line)]] == ["D ____", "32. Total Fee"]
    plain = _line(12, 12, "D ____ and more text")
    assert form_grid.wall_cuts([region], [plain]) == {}   # no caption after the wall: left whole


# -- drawn check boxes -----------------------------------------------------------------------


def _page(lines: list[Line], squares: list) -> PageContent:
    return PageContent(1, 612, 792, lines, [], squares=squares)


def test_a_drawn_square_with_a_label_beside_it_is_a_check_box():
    page = _page([_line(25, 102, "M"), _line(65, 102, "F")], [_square(10, 100), _square(50, 100)])
    assert drawn_boxes.check_boxes(page) == [_square(10, 100), _square(50, 100)]


def test_a_square_beside_a_figure_or_off_the_page_is_no_check_box():
    marks = _page([_line(25, 102, "-0.5"), _line(65, 102, "1.2")], [_square(10, 100), _square(50, 100)])
    assert drawn_boxes.check_boxes(marks) == []   # a chart's markers, with numbers beside them
    slug = _page([_line(25, -98, "Draft"), _line(65, -98, "Pt. size")], [_square(10, -100), _square(50, -100)])
    assert drawn_boxes.check_boxes(slug) == []    # a printer's slug above the page


# -- the planner and the repair --------------------------------------------------------------


def _drawn(index: int, x: float, top: float) -> Widget:
    return Widget(1, index, "checkbox", (x, top, x + 10, top + 10), detected=Detection(DetectionSource.DRAWN, "square"))


def test_choices_in_two_boxes_of_a_form_grid_are_two_groups_not_one_stack():
    # "7. Gender  M F" in one box, "10. Relationship  Self Spouse" in the box under it: the boxes'
    # check boxes line up in a column, so without the grid they would be one stack.
    upper, lower = (10.0, 10.0, 100.0, 40.0), (10.0, 40.0, 100.0, 70.0)
    lines = [_line(12, 12, "7. Gender"), _line(25, 25, "M"), _line(55, 25, "F"),
             _line(12, 42, "10. Relationship"), _line(25, 55, "Self"), _line(55, 55, "Spouse")]
    widgets = [_drawn(0, 12, 24), _drawn(1, 42, 24), _drawn(2, 12, 54), _drawn(3, 42, 54)]
    page = PageContent(1, 612, 792, lines, [], widgets=widgets)
    region = form_grid.Region(1, (10, 10, 100, 70), [upper, lower], lines)
    plan = plan_forms(page, lines, lines, [form_grid.as_table(region)])
    groups = [n for nodes in plan.cells.values() for n in nodes if n.role == Role.GROUP]
    assert sorted((g.text, [k.text for k in g.children]) for g in groups) == [
        ("10. Relationship", ["Self", "Spouse"]), ("7. Gender", ["M", "F"])]
    assert plan.flow == []


def test_a_row_that_prints_each_label_before_its_box_names_the_last_box_by_the_words_before_it():
    # "Dental? [] Medical? [] (note)": the note after the last box is not its label
    box = (10.0, 10.0, 300.0, 30.0)
    lines = [_line(12, 14, "4. Dental?"), _line(80, 14, "Medical?"), _line(140, 14, "(If both, complete 5-11.)")]
    widgets = [_drawn(0, 60, 12), _drawn(1, 120, 12)]
    page = PageContent(1, 612, 792, lines, [], widgets=widgets)
    region = form_grid.Region(1, box, [box], lines)
    plan = plan_forms(page, lines, lines, [form_grid.as_table(region)])
    [group] = [n for nodes in plan.cells.values() for n in nodes if n.role == Role.GROUP]
    assert [k.text for k in group.children] == ["4. Dental?", "Medical?"]
    assert id(lines[2]) not in plan.consumed


def test_a_cell_the_cells_reader_mixed_is_read_again_from_the_lines():
    box = (10.0, 10.0, 100.0, 40.0)
    table = TableData(1, box, [["5 2 . P N h u o m n b e e r ( ) -"]], grid=[[box]])
    lines = [_line(12, 12, "52. Phone"), _line(22, 15, "Number ( ) -")]
    fixed = unscramble_cells(table, lines)
    assert fixed.rows == [["52. Phone Number ( ) -"]]


def test_drawn_ellipses_stacked_in_a_list_are_radio_buttons():
    ovals = [(10, 100 + 7 * i, 22, 107 + 7 * i) for i in range(3)]   # a list: they touch
    page = PageContent(1, 612, 792, [_line(30, 100 + 7 * i, "ELECTOR") for i in range(3)], [], ovals=ovals)
    assert drawn_boxes.radio_buttons(page) == ovals
    assert drawn_boxes.inject([page]) == 3 and {w.kind for w in page.widgets} == {"radio"}


def test_a_box_inside_a_line_and_a_question_run_into_its_first_option_are_cut_out():
    from reflow.analyze.drawn_lines import split_drawn_lines
    # "Induction of Labor? Yes [ ] No [ ] Reason": the second box stands inside the line "No Reason"
    q, tail = _line(10, 100, "Induction of Labor? Yes"), _line(100, 100, "No Reason")
    boxes = [_drawn(0, 80, 100), _drawn(1, 109, 100)]
    page = PageContent(1, 612, 792, [q, tail], [], widgets=boxes)
    cuts = split_drawn_lines(page, [q, tail])
    assert [p.text for p in cuts[id(q)]] == ["Induction of Labor?", "Yes"]
    assert [p.text for p in cuts[id(tail)]] == ["No", "Reason"]


def test_a_row_of_drawn_boxes_with_labels_after_them_gives_each_box_its_own_label():
    # "[] not known) EDD: ___ (From [] LMP [] U/S) [] HIV Screening Complete": each label touches
    # the box before it. The words between two boxes are not the next box's label, and the open
    # "(From" runs into the label of the box it leads.
    def row(x0: float, x1: float, text: str) -> Line:
        return Line(1, (x0, 329.4, x1, 338.9), text, 10.1, False, False, "Arial")
    lines = [row(134.9, 210.7, "not known) EDD:"), row(276.6, 303.4, "(From"), row(324.6, 344.8, "LMP"),
             row(368.3, 387.7, "U/S)"), row(419.9, 528.8, "HIV Screening Complete")]
    widgets = [Widget(1, i, "checkbox", (x, 325.4, x + 14.0, 337.2),
                      detected=Detection(DetectionSource.DRAWN, "square"))
               for i, x in enumerate((118.3, 307.9, 351.8, 403.4))]
    page = PageContent(1, 612, 792, lines, [], widgets=widgets)
    plan = plan_forms(page, lines, lines, [])
    [group] = plan.flow
    assert [k.text for k in group.children] == [
        "not known) EDD:", "(From LMP", "U/S)", "HIV Screening Complete"]
    assert plan.consumed == {id(line) for line in lines}
