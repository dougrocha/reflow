"""Paper blanks (analyze.blanks): a run of underscores in a text layer becomes a text field."""

from reflow.analyze import blanks
from reflow.extract.forms import Widget
from reflow.extract.lines import Line
from reflow.extract.pages import PageContent
from reflow.extract.tables.cells import TableData


def line(text, x0=54.0, x1=400.0, top=100.0, **kw):
    return Line(page=1, bbox=(x0, top, x1, top + 11.0), text=text, size=10.0, bold=False, italic=False,
                font="ArialMT", **kw)


def page(*lines, widgets=()):
    return PageContent(number=1, width=612, height=792, lines=list(lines), images=[],
                       widgets=list(widgets))


def texts(p):
    return [l.text for l in p.lines]


def test_a_run_becomes_a_field_and_its_caption_stays():
    p = page(line("Mother’s Name:______________ DOB:________"))
    assert blanks.detect(p, []) == 2
    assert texts(p) == ["Mother’s Name:", "DOB:"]
    assert [w.kind for w in p.widgets] == ["text", "text"]
    first, second = p.widgets
    assert p.lines[0].bbox[2] <= first.bbox[0] + 0.01 and first.bbox[2] <= second.bbox[0]
    assert all(w.detected and w.detected.source == "text" and not w.name for w in p.widgets)


def test_short_runs_and_underscores_inside_words_are_not_blanks():
    p = page(line("Fill in __ the gap", x1=200.0), line("call my_var___name now", top=120.0, x1=250.0))
    assert blanks.detect(p, []) == 0
    assert texts(p) == ["Fill in __ the gap", "call my_var___name now"]


def test_ocr_text_rotated_text_and_table_lines_are_left_alone():
    table = TableData(page=1, bbox=(40.0, 90.0, 500.0, 130.0), rows=[["Name ______"]])
    p = page(line("Name ______", ocr=True), line("Name ______", top=140.0, rotated=True),
             line("Name ______", top=100.0, x1=120.0))
    assert blanks.detect(p, [table]) == 0
    assert all("______" in t for t in texts(p))


def test_a_box_the_pdf_made_for_the_blank_is_kept_and_its_caption_cut_free():
    box = Widget(page=1, index=0, kind="text", bbox=(150.0, 99.0, 250.0, 112.0), name="Member Name")
    p = page(line("Member Name: ____________ Phone:", x1=300.0), widgets=[box])
    assert blanks.detect(p, []) == 0
    assert texts(p) == ["Member Name:", "Phone:"]
    assert box.on_blank and len(p.widgets) == 1


def test_lines_of_blank_under_a_question_are_one_multiline_field():
    p = page(line("What happened? ______________________", x1=400.0),
             line("_" * 40, top=124.0, x0=54.0, x1=400.0),
             line("_" * 40, top=148.0, x0=54.0, x1=400.0))
    assert blanks.detect(p, []) == 1
    assert texts(p) == ["What happened?"]
    [area] = p.widgets
    assert area.multiline and area.bbox[1] == 100.0 and area.bbox[3] == 159.0


def test_a_converted_form_has_inputs_named_by_captions_and_no_pdf_field_to_fill(tmp_path):
    from conftest import make_text_pdf
    from reflow.convert import convert
    from reflow.render.chunks import BLANK_FORM_NOTE, FORM_NOTE, SCAN_FORM_NOTE

    pdf = make_text_pdf(tmp_path / "form.pdf", [[
        (54, 72, 12, "Patient Information", "B"),
        (54, 110, 10, "Name: ______________________ Phone: ______________"),
        (54, 140, 10, "Signature: ________________________________"),
        (54, 200, 10, "Nothing here is a blank."),
    ]])
    convert(pdf, tmp_path / "out")
    html = (tmp_path / "out/index.html").read_text()
    assert "_____" not in html
    assert html.count('data-field-source="blank"') == 3
    for caption in ("Name:", "Phone:", "Signature:"):
        assert f">{caption}</label>" in html
    assert BLANK_FORM_NOTE in html and FORM_NOTE not in html and SCAN_FORM_NOTE not in html
    assert "data-pdf-field" not in html


def test_a_right_column_field_stays_in_its_column():
    """Two columns read one after the other: a field at the top of the right column goes after
    the whole left column, not after the left column's line on its row."""
    from reflow.analyze.form_place import place_flow
    from reflow.model import Node, Role
    first, last = (Node(Role.P, page=1, bbox=b, text=t) for b, t in
                   (((40, 100, 300, 111), "left first"), ((40, 200, 300, 211), "left last")))
    below = Node(Role.P, page=1, bbox=(320, 150, 580, 161), text="right below")
    right = Node(Role.FIELD, page=1, bbox=(320, 100, 580, 111), attrs={"kind": "text"})
    assert place_flow([first, last, below], [right]) == [first, last, right, below]


def _node(role, bbox, text=None):
    from reflow.model import Node
    return Node(role, page=1, bbox=bbox, text=text, attrs={"kind": "text"} if text is None else {})


def test_fields_under_a_box_that_is_read_after_their_row_stay_with_it():
    """Form W-9: box 4 stands beside lines 3a to 5, and is read after them. Its two fields are on
    the rows of line 3a's own boxes, and go under the words of box 4, in order."""
    from reflow.analyze.form_place import place_flow
    from reflow.model import Role
    note, line_3b = _node(Role.P, (86, 204, 444, 227), "Note:"), _node(Role.P, (62, 246, 434, 272), "3b")
    box_4, applies = _node(Role.P, (458, 158, 567, 183), "4 Exemptions"), _node(Role.P, (465, 251, 565, 268), "(Applies")
    llc, payee = _node(Role.FIELD, (418, 192, 446, 203)), _node(Role.FIELD, (544, 192, 576, 204))
    other, fatca = _node(Role.FIELD, (162, 228, 446, 240)), _node(Role.FIELD, (501, 228, 576, 240))
    assert place_flow([note, line_3b, box_4, applies], [llc, payee, other, fatca]) == [
        llc, note, other, line_3b, box_4, payee, fatca, applies]


def test_fields_under_different_words_of_one_row_stay_side_by_side():
    """The words over the second field are read after the first field, but nothing below the row
    is read between them: it is one row, not a column of its own."""
    from reflow.analyze.form_place import place_flow
    from reflow.model import Role
    left, right = _node(Role.P, (72, 493, 228, 508), "Patient"), _node(Role.P, (400, 493, 550, 508), "Guardian")
    a, b, c = (_node(Role.FIELD, (x, 520, x + 150, 535)) for x in (72, 400, 560))
    assert place_flow([left, right], [a, b, c]) == [left, a, b, c, right]


def test_a_heading_is_read_before_the_boxes_right_of_it_and_after_the_box_it_touches():
    """Form W-9: "Part I" heads the number boxes at the right, and its line box reaches one point
    into box 7 over it."""
    from reflow.analyze.form_place import place_flow
    from reflow.model import Role
    part, enter = _node(Role.H3, (41, 347, 262, 359), "Part I"), _node(Role.P, (36, 364, 402, 411), "Enter your TIN")
    account, ssn = _node(Role.FIELD, (59, 334, 576, 348)), _node(Role.FIELD, (418, 372, 461, 396))
    assert place_flow([part, enter], [account, ssn]) == [account, part, ssn, enter]


def test_a_line_over_a_label_is_read_before_the_boxes_that_took_it():
    """A centred line stands over a two-line question whose boxes are at the left of its second
    line: no part of the line is over the boxes, so only the label's own box tells the order."""
    from reflow.analyze.form_place import place_flow
    from reflow.model import Role
    help_line, phone = _node(Role.P, (115, 531, 497, 544), "If you have questions"), _node(Role.P, (199, 545, 413, 558), "please call")
    attach, boxes = _node(Role.P, (54, 596, 431, 609), "attach the certification"), _node(Role.GROUP, (94, 583, 196, 595))
    label = {id(boxes): (54, 570, 532, 595)}
    assert place_flow([help_line, phone, attach], [boxes], (), label) == [help_line, phone, boxes, attach]
