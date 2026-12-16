"""Form fields through layout and render: label binding, groups, text conservation, markup."""

import json
import re
from pathlib import Path

import pikepdf
import pytest
from formpdf import make_form_pdf
from testkit import walk_json

from reflow.analyze.forms import plan_forms
from reflow.convert import convert
from reflow.extract.forms import Detection, DetectionSource, Widget
from reflow.extract.lines import Line
from reflow.extract.pages import PageContent
from reflow.extract.tables.cells import TableData
from reflow.model import Node, Role


def _converted(pdf, tmp_path):
    out = tmp_path / "out"
    convert(pdf, out, page_images=False)
    html = (out / "index.html").read_text(encoding="utf-8")
    doc = json.loads((out / "document.json").read_text(encoding="utf-8"))
    return html, doc


@pytest.fixture(scope="module")
def converted_form(tmp_path_factory):
    """The sample form converted once: (html, document.json, manifest.json)."""
    tmp = tmp_path_factory.mktemp("form")
    html, doc = _converted(make_form_pdf(tmp / "form.pdf"), tmp)
    return html, doc, json.loads((tmp / "out" / "manifest.json").read_text())


def test_layout_binds_labels_and_groups_the_radios(converted_form):
    _, doc, _ = converted_form
    nodes = list(walk_json(doc["root"]))
    fields = {n["attrs"]["name"]: n for n in nodes if n["role"] == "field"}
    assert fields["first"]["text"] == "First name"
    assert fields["first"]["attrs"]["tooltip"] == "Applicant first name"
    assert fields["state"]["text"] == "State"
    assert fields["agree"]["text"] == "I agree to the terms"
    [group] = [n for n in nodes if n["role"] == "group"]
    assert group["text"] == "Preferred contact"
    assert [c["text"] for c in group["children"]] == ["Email", "Phone"]
    assert group["attrs"]["radio"]
    assert group["children"][0]["attrs"]["group"] == group["attrs"]["name"]


def test_a_password_field_publishes_neither_its_value_nor_a_value_attribute(tmp_path):
    pdf = make_form_pdf(tmp_path / "pw.pdf", password=True)
    html, doc = _converted(pdf, tmp_path)
    [pw] = [n for n in walk_json(doc["root"]) if n["role"] == "field" and n["attrs"].get("name") == "pw"]
    assert pw["attrs"]["password"] is True
    assert "value" not in pw["attrs"]
    assert pw["text"] == "Password"
    assert "hunter2" not in json.dumps(doc) and "hunter2" not in html
    assert html.count('type="password"') == 1


def test_layout_keeps_every_printed_word_once(converted_form):
    _, doc, _ = converted_form
    texts = [n["text"] for n in walk_json(doc["root"]) if n.get("text") and n["role"] != "doc"
             and n.get("page")]
    words = " ".join(texts).split()
    for printed in ("Applicant", "details", "First", "name", "Notes", "State", "Preferred",
                    "contact", "Email", "Phone", "agree", "terms"):
        assert words.count(printed) == 1, printed


def test_controls_carry_their_pdf_field_name_and_export_value(converted_form):
    """The viewer fills the original PDF from these: field name on every control, the export
    value on checkboxes and radios, and the manifest says the document is fillable."""
    html, doc, manifest = converted_form
    names = {n["attrs"]["name"] for n in walk_json(doc["root"]) if n["role"] == "field"}
    for name in names:
        assert f'data-pdf-field="{name}"' in html
    radios = re.findall(r'<input type="radio"[^>]*>', html)
    assert len(radios) == 2
    assert all('data-pdf-field="' in r for r in radios)
    assert sorted(re.search(r'data-pdf-value="([^"]+)"', r).group(1) for r in radios) == [
        "email", "phone"]
    assert "data-pdf-value" not in re.search(r'<input type="text"[^>]*>', html).group(0)
    assert manifest["fillable"] is True


def _line(text, bbox):
    return Line(1, bbox, text, 10, False, False, "Helvetica")


def _plan(widgets, lines=(), tables=()):
    page = PageContent(1, 612, 792, list(lines), images=[], widgets=widgets)
    return plan_forms(page, lines, lines, tables)


def test_tooltip_names_a_control_before_its_bound_printed_label():
    label = _line("First name", (72, 90, 130, 100))
    widget = Widget(1, 0, "text", (72, 104, 292, 122), name="first",
                    tooltip="Applicant first name")
    [node] = _plan([widget], [label]).flow
    assert node.text == "First name"
    assert node.attrs["aria"] == "Applicant first name"
    assert node.attrs["label"] == "tooltip"


def test_stacked_field_label_does_not_absorb_the_bold_paragraph_above_it():
    continuation = Line(1, (36, 126, 210, 138),
                        "attach hearing evidence to this application.", 8.5, True, False,
                        "Arial-Bold")
    section = Line(1, (36, 140, 225, 153),
                   "1. APPLICANT INFORMATION - PLEASE PRINT", 8.5, True, False,
                   "Arial-Bold")
    label = Line(1, (36, 154, 273, 162),
                 "NAME OF APPLICANT (LAST, FIRST, MIDDLE INITIAL)", 6, False, False,
                 "Arial-Italic")
    widget = Widget(1, 0, "text", (36, 160, 386, 172), name="applicant")

    [node] = _plan([widget], [continuation, section, label]).flow

    assert node.text == label.text


def test_a_numbered_caption_is_taken_with_the_lines_set_under_its_words():
    # Form W-9, line 1: the second line starts 12 pt right of the number the first one starts with.
    lines = [_line("Go to the site for instructions.", (172, 72, 440, 80)),
             _line("1 Name of entity/individual. (For a disregarded", (62, 98, 573, 105)),
             _line("entity\u2019s name on line 2.)", (74, 107, 148, 114))]
    [node] = _plan([Widget(1, 0, "text", (59, 118, 576, 132), name="f1")], lines).flow
    assert node.text == "1 Name of entity/individual. (For a disregarded entity\u2019s name on line 2.)"


@pytest.mark.parametrize("last, taken", [
    ("code (if any)", "Exemption from Foreign Account Tax Compliance Act (FATCA) reporting code (if any)"),
    ("Code (if any)", "Code (if any)")])   # a caption of its own, under another text
def test_a_caption_left_of_its_box_is_taken_with_the_lines_it_goes_on_from(last, taken):
    lines = [_line("Exemption from Foreign Account Tax", (458, 206, 573, 214)),
             _line("Compliance Act (FATCA) reporting", (458, 215, 565, 223)),
             _line(last, (458, 224, 499, 232))]
    [node] = _plan([Widget(1, 0, "text", (501, 228, 576, 240), name="f1")], lines).flow
    assert node.text == taken


def test_a_centred_line_over_a_wrapped_question_stays_before_it():
    # The question goes into the legend of the boxes at its end, so it no longer keeps the line
    # printed over it in place; that line must not land inside the sentence after the boxes.
    nodes = _analysed(
        [Widget(1, 0, "checkbox", (110, 583, 120, 593), name="a"), Widget(1, 1, "checkbox", (186, 583, 196, 593), name="b")],
        [_line("If you have questions about the appeal process or need help to prepare it,", (115, 531, 497, 543)),
         _line("please call us at 555-0100.", (199, 545, 413, 557)),
         _line("Make sure that everything that shows why you believe we should pay the claim is here,", (54, 570, 532, 582)),
         _line("including:", (54, 583, 100, 595)), _line("Records", (123, 583, 170, 595)),
         _line("Letters. You may", (199, 583, 300, 595)), _line("attach the certification from your doctor.", (54, 596, 431, 608))])
    texts = [n.text for n in nodes if n.text]
    [legend] = [t for t in texts if t.endswith("including:")]
    assert legend.startswith("Make sure that")
    assert max(i for i, t in enumerate(texts) if "please call us" in t) < texts.index(legend)


def test_a_box_at_the_end_of_a_numbered_question_is_named_by_all_of_it():
    lines = [_line("3b If you checked \u201cPartnership\u201d on line 3a,", (62, 246, 434, 254)),
             _line("and you are providing this form to a trust, check", (74, 255, 434, 263)),
             _line("this box if you have any foreign owners . . . . . .", (74, 264, 434, 272))]
    plan = _plan([Widget(1, 0, "checkbox", (441, 263, 449, 271), name="c1")], lines)
    assert plan.flow[0].text == ("3b If you checked \u201cPartnership\u201d on line 3a, and you are providing "
                                 "this form to a trust, check this box if you have any foreign owners")
    assert plan.consumed == {id(line) for line in lines}
    # A sentence with no number before a lone box stays in the text.
    plan = _plan([Widget(1, 0, "checkbox", (441, 263, 449, 271), name="c1")], lines[1:])
    assert plan.consumed == set()


def test_a_checkbox_and_its_followup_field_share_a_printed_label_across_a_gap():
    lines = [_line("Other (see instructions)", (86, 90, 160, 100))]
    widgets = [Widget(1, 0, "checkbox", (72, 90, 80, 100)),
               Widget(1, 1, "text", (210, 90, 300, 102))]
    plan = _plan(widgets, lines)
    assert plan.flow[0].text == "Other (see instructions)"
    assert plan.flow[1].attrs["aria"] == "Other (see instructions)"
    assert plan.consumed == {id(lines[0])}


def test_checkbox_label_is_split_from_its_printed_marker():
    line = _line("\uf06f Prescription drug", (72, 90, 180, 104))
    widget = Widget(1, 0, "checkbox", (72, 92, 82, 102), name="option")

    [node] = _plan([widget], [line]).flow

    assert node.text == "Prescription drug"


def test_inline_checkbox_options_bind_to_each_control_in_order():
    line = _line("\uf06f Spouse \uf06f Relative \uf06f Attorney", (10, 90, 220, 104))
    widgets = [Widget(1, i, "checkbox", (x, 92, x + 10, 102), name="relationship")
               for i, x in enumerate((10, 90, 160))]

    [group] = _plan(widgets, [line]).flow

    assert [node.text for node in group.children] == ["Spouse", "Relative", "Attorney"]


def test_same_row_group_question_wins_over_unrelated_prose_above():
    prose = _line("Definitions and helpful information are at the end of this form.",
                  (36, 134, 354, 150))
    question = _line("What is your request or concern about?", (36, 159, 226, 174))
    option = _line("\uf06f Prescription drug \uf06f Medical care", (244, 159, 444, 174))
    widgets = [Widget(1, i, "checkbox", (x, 162, x + 10, 172), name="request")
               for i, x in enumerate((244, 370))]

    [group] = _plan(widgets, [prose, question, option]).flow

    assert group.text == question.text


@pytest.mark.parametrize("header_rows, rows, expected", [
    (1, [["Name", "City"], ["Applicant", ""]], "City"),
    (0, [["", ""], ["Applicant", ""]], "Applicant"),
    (1, [["City", None], ["Applicant", ""]], "City"),
])
def test_a_table_control_uses_its_column_header_before_its_row_label(header_rows, rows, expected):
    table = TableData(1, (0, 0, 300, 80), rows, header_rows=header_rows,
                      grid=[[(0, 0, 150, 30), (150, 0, 300, 30)],
                            [(0, 30, 150, 80), (150, 30, 300, 80)]])
    widget = Widget(1, 0, "text", (160, 55, 290, 75), name="f1_03")
    plan = _plan([widget], tables=[table])
    [node] = plan.cells[(0, 1, 1)]
    assert node.attrs["aria"] == expected
    assert node.attrs["label"] == "cell-header"
    assert plan.tables[0].rows == rows


def test_a_paragraph_in_the_header_row_names_no_control():
    # A page ruled as one table: the first cell holds the form's opening paragraph. Read out as the
    # name of the State box, it is worse than no name, which is listed for review.
    opening = "Consumer-directed accounts: " + "a savings account or a reimbursement arrangement, " * 4
    table = TableData(1, (0, 0, 300, 80), [["Name", opening], ["", ""]],
                      grid=[[(0, 0, 150, 30), (150, 0, 300, 30)], [(0, 30, 150, 80), (150, 30, 300, 80)]])
    plan = _plan([Widget(1, 0, "text", (160, 55, 290, 75), name="STATE")], tables=[table])
    [node] = plan.cells[(0, 1, 1)]
    assert "aria" not in node.attrs and node.attrs["label"] == "none"
    assert [f.code for f in node.facts] == ["label-missing"]


def test_boxes_in_tight_rows_each_take_the_label_of_their_own_row():
    # Four choices 7 pt apart (a Spanish enrollment form, p1): the second label is within reach of
    # the first box and starts a little further left than the first label.
    tops = (627.1, 633.6, 640.8, 647.9)
    labels = [_line(text, (x0, top - 1.7, x0 + 20, top + 5.6)) for text, x0, top in zip(
        ("Add", "Delete", "Change", "Waive"), (44.9, 44.4, 44.4, 44.5), tops, strict=True)]
    widgets = [Widget(1, i, "radio", (32.7, top, 42.8, top + 5.6), name="Mark One", export=str(i))
               for i, top in enumerate(tops)]
    [group] = _plan(widgets, labels).flow
    assert [n.text for n in group.children] == ["Add", "Delete", "Change", "Waive"]


def test_a_missing_control_name_reaches_review_json(tmp_path):
    pdf = make_form_pdf(tmp_path / "missing-label.pdf")
    with pikepdf.open(pdf, allow_overwriting_input=True) as form:
        first = form.Root.AcroForm.Fields[0]
        del first.TU
        first.Rect = [500, 50, 560, 68]
        form.save(pdf)
    html, doc = _converted(pdf, tmp_path)
    [node] = [n for n in walk_json(doc["root"]) if n.get("attrs", {}).get("name") == "first"]
    assert node["attrs"]["label"] == "none"
    assert re.search(r'<input[^>]*id="f1-0"[^>]*aria-label="first"', html)  # falls back to the field name
    review = json.loads((tmp_path / "out" / "review.json").read_text())
    [item] = [i for i in review if i["id"] == node["id"]]
    assert (item["needs"], item["label"]) == ("label", "Form control has no accessible name")


@pytest.mark.parametrize("tips, named", [
    (["Did you enroll in Medicare Part B?"] * 2, True),    # the question, on every box
    (["Yes", "Yes"], False),                                # an option's own name
    (["Part_B_enrolled"] * 2, False),                       # the author's field-name parts
    (["Did you enroll in Medicare Part B?", "Plan start"], False),   # not one question
])
def test_a_group_with_no_printed_question_is_named_by_the_tooltip_its_boxes_share(tips, named):
    widgets = [Widget(1, i, "checkbox", (495 + 37 * i, 195, 504 + 37 * i, 204), name="Check Box11",
                      tooltip=tip, export=option)
               for i, (tip, option) in enumerate(zip(tips, ("Yes", "No"), strict=True))]
    lines = [_line("Yes", (506, 195, 522, 204)), _line("No", (543, 195, 556, 204))]
    [group] = [n for n in _plan(widgets, lines).flow if n.role == Role.GROUP]
    if named:
        assert (group.attrs["aria"], group.attrs["label"]) == (tips[0], "tooltip")
        assert not group.facts
    else:
        assert group.attrs["label"] == "none" and [f.code for f in group.facts] == ["label-missing"]


def test_fw9_classification_boxes_share_the_printed_question(tmp_path):
    html, doc = _converted(Path(__file__).parents[1] / "samples" / "fw9.pdf", tmp_path)
    groups = [n for n in walk_json(doc["root"]) if n["role"] == "group"]
    [group] = [n for n in groups if "federal tax classification" in (n.get("text") or "")]
    assert group["text"] == (
        "3a Check the appropriate box for federal tax classification of the entity/individual "
        "whose name is entered on line 1. Check only one of the following seven boxes.")
    assert len(group["children"]) == 7
    assert [c["text"] for c in group["children"]][:5] == [
        "Individual/sole proprietor", "C corporation", "S corporation", "Partnership", "Trust/estate"]
    assert not any(re.fullmatch(r"[a-z]\d? \d+", label)
                   for label in re.findall(r'aria-label="([^"]*)"', html))
    review = json.loads((tmp_path / "out" / "review.json").read_text())
    reviewed = {i["id"] for i in review if i["needs"] == "label"}
    missing = [n for n in walk_json(doc["root"])
               if n["role"] == "field" and n["attrs"]["label"] == "none"]
    assert missing == []
    assert reviewed == set()
    fields = {n["attrs"]["fid"]: n for n in walk_json(doc["root"]) if n["role"] == "field"}
    for fid, expected in {
        "f1-8": "LLC. Enter the tax classification (C = C corporation, S = S corporation, P = Partnership)",
        "f1-10": "Other (see instructions)",
        "f1-19": "Social security number",
        "f1-20": "Social security number",
        "f1-21": "Employer identification number",
        "f1-22": "Employer identification number",
    }.items():
        assert fields[fid]["attrs"]["aria"] == expected
    whole = ("3b If on line 3a you checked", "foreign partners, owners, or beneficiaries. See instructions")
    assert fields["f1-11"]["text"].startswith(whole[0]) and fields["f1-11"]["text"].endswith(whole[1])


def _scanned(index, kind, box):
    return Widget(1, index, kind, box, name=f"s{index}", detected=Detection(DetectionSource.RULES, "square"))


def test_a_scanned_checkbox_takes_the_words_centred_over_it():
    # A scanned form sets its options side by side, each label over its square; the words far
    # left on the squares' row ("1 2 3 4", another question's) named both.
    lines = [_line("1 2 3 4", (250, 490, 300, 500)), _line("Once", (342, 475, 367, 485)),
             _line("More than", (438, 464, 485, 474)), _line("once", (450, 475, 473, 485))]
    boxes = [_scanned(0, "checkbox", (349, 489, 360, 500)), _scanned(1, "checkbox", (456, 489, 467, 500))]
    nodes = [n for top in _plan(boxes, lines).flow for n in top.walk() if n.role == Role.FIELD]
    assert [n.text for n in nodes] == ["Once", "More than once"]


def test_the_label_of_the_box_above_does_not_name_the_scanned_box_under_it():
    lines = [_line("Widowed", (91, 100, 125, 108))]
    boxes = [_scanned(0, "checkbox", (80, 100, 88, 108)), _scanned(1, "checkbox", (104, 112, 112, 120))]
    nodes = {n.attrs["fid"]: n for top in _plan(boxes, lines).flow for n in top.walk() if n.role == Role.FIELD}
    assert nodes["f1-0"].text == "Widowed"
    assert not nodes["f1-1"].text and "Widowed" not in nodes["f1-1"].attrs.get("aria", "")


def test_a_scanned_blank_takes_the_short_label_of_the_cell_left_of_it():
    # "Issuing Authority" on a scanned Form I-9 stops 60 pt short of the blank, in a cell of its own.
    lines = [_line("Issuing Authority", (28, 453, 78, 463))]
    blank = _scanned(0, "text", (126, 450, 264, 468))
    [node] = _plan([blank], lines).flow
    assert node.attrs["aria"] == "Issuing Authority"
    # Past another blank on the row the words are that blank's, not this one's.
    nodes = _plan([blank, _scanned(1, "text", (278, 450, 320, 467))], lines).flow
    assert "Issuing Authority" not in (nodes[1].text or "", nodes[1].attrs.get("aria"))


def test_a_caption_that_belongs_to_the_next_row_is_not_taken_by_the_field_above():
    lines = [_line("Phone", (72, 118, 110, 128))]
    widgets = [Widget(1, 0, "text", (72, 100, 292, 114), name="a"),
               Widget(1, 1, "text", (72, 130, 292, 144), name="b")]
    first = _plan(widgets, lines).flow[0]
    assert first.attrs.get("aria") != "Phone"


def test_a_bold_caps_title_whose_box_glyph_overlaps_the_field_above_still_names_its_group():
    title = Line(1, (36, 535, 128, 555.25), "PROPERTY TYPE ☑", 10, True, False, "Helvetica")
    lines = [title, _line("Single family", (50, 556, 120, 566)), _line("Condominium", (50, 570, 120, 580))]
    widgets = [Widget(1, 0, "text", (35, 522, 382, 536), name="address"),
               Widget(1, 1, "checkbox", (36.7, 555.1, 44, 563.4), name="a"),
               Widget(1, 2, "checkbox", (36.7, 569.2, 44, 577.4), name="b")]
    [group] = [n for n in _plan(widgets, lines).flow if n.role == Role.GROUP]
    assert group.attrs["aria"] == "PROPERTY TYPE"  # the heading stays in the page; the legend names the group


# -- worksheet rows: entry text, leader dots, line number, box ---------------------------------


def _worksheet_row(entry_lines, number, top=100.0, box=(504, 0, 576, 0)):
    """The lines of one worksheet entry (wrapping, top to bottom), the line number printed
    beside the last of them, and the answer box on that row."""
    lines = [_line(text, (65 if i == 0 else 80, top + 11 * i, 400, top + 11 * i + 10))
             for i, text in enumerate(entry_lines)]
    last = lines[-1].bbox
    lines.append(_line(number, (489, last[1], 498, last[3])))
    return lines, Widget(1, 0, "text", (box[0], last[1] - 1, box[2], last[3] + 1))


def test_a_line_number_beside_the_box_is_not_the_caption_of_a_worksheet_row():
    lines, widget = _worksheet_row(["Add lines 3a and 3b. Enter the result here"], "4")
    [node] = _plan([widget], lines).flow
    assert node.text == "Add lines 3a and 3b. Enter the result here"
    assert node.attrs["label"] == "printed"


def test_a_wrapped_entry_stops_at_the_sentence_that_ends_before_it():
    before = _line("Seniors age 65 or older. If your income is under $75,000:", (65, 89, 400, 99))
    lines, widget = _worksheet_row(["a Enter $6,000 if you are age 65 or older"], "3a")
    [node] = _plan([widget], [before, *lines]).flow
    assert node.text == "a Enter $6,000 if you are age 65 or older"
    assert node.text.count("Seniors") == 0


# -- printed check boxes: the text layer holds a "■" for each box, the widget is the box ----------


def _analysed(widgets, lines, tables=()):
    from reflow.analyze.layout import analyze
    nodes = analyze([PageContent(1, 612, 792, list(lines), images=[], widgets=widgets)])
    return [n for top in nodes for n in top.walk()]


def _yes_no_boxes(top, first=0):
    return [Widget(1, first + i, "checkbox", (x, top + 1, x + 9, top + 11), name=f"q{first}")
            for i, x in enumerate((495, 524))]


def test_a_question_printed_before_its_boxes_stays_in_the_text_and_names_them():
    # "Have you ...? . . . . ■ Yes ■ No": one text run holds the question, its leader dots and
    # both options. The options label the boxes; the question must not leave with them.
    question = "1. Have you been diagnosed with ESRD, or any other kidney disease that may require dialysis?"
    line = _line(f"{question} . . . . . . . . . . . ■ Yes ■ No", (29, 150, 560, 165))
    nodes = _analysed(_yes_no_boxes(151), [line])
    [group] = [n for n in nodes if n.role == Role.GROUP]
    assert group.text == question  # the group's legend, so the question is still on the page
    assert [c.text for c in group.children] == ["Yes", "No"]
    assert "label-missing" not in {f.code for n in nodes for f in n.facts}


def test_an_option_row_in_a_table_cell_leaves_no_box_glyph_in_the_cell():
    table = TableData(1, (30, 130, 570, 170), [["Are you an Arizona resident? ■ Yes ■ No"]],
                      grid=[[(30, 130, 570, 170)]])
    line = _line("Are you an Arizona resident? ■ Yes ■ No", (40, 140, 254, 155))
    boxes = [Widget(1, i, "checkbox", (x, 141, x + 9, 151), name="resident")
             for i, x in enumerate((196, 225))]
    plan = _plan(boxes, [line], [table])
    assert "■" not in plan.tables[0].rows[0][0]
    assert plan.tables[0].rows[0][0].startswith("Are you an Arizona resident?")


@pytest.mark.parametrize("text", [
    "I agree • I understand that consent is optional",
    "Authorise □ account access",
])
def test_a_marker_inside_the_label_of_a_single_checkbox_keeps_the_whole_label(text):
    # No other box stands on the line, so the marker is printed text and not a box's place.
    box = Widget(1, 0, "checkbox", (72, 100, 82, 110), name="consent")
    nodes = _analysed([box], [_line(text, (86, 99, 340, 112))])
    [field] = [n for n in nodes if n.role == Role.FIELD]
    assert field.text == text
    assert field.attrs["label"] == "printed"
    # Every printed word is still somewhere in the output.
    printed = " ".join(n.text for n in nodes if n.text)
    assert all(word in printed for word in text.split())


def _printed_words(text):
    return re.findall(r"[^\s•◦▪▫●○■□\uf000-\uf8ff]+", text)


def _output_words(nodes):
    """Every word the output holds, as many times as it holds it: texts and accessible names."""
    return sorted(w for n in nodes for t in (n.text, n.attrs.get("aria")) if t
                  for w in _printed_words(t))


PER_CHAR = 5.0  # the runs below are 5 pt a character from x=86, so a box can stand on a glyph


def _run_with_boxes(text, at, detected=False, first=True):
    """A run printed right of a box at x=72 (unless not `first`), with a box on each of the
    characters `at`."""
    def box(i, x):
        return Widget(1, i, "checkbox", (x, 100, x + 9, 110), name="" if detected else "q",
                      detected=Detection(DetectionSource.RULES, "square") if detected else None)
    xs = ([72.0] if first else []) + [86 + PER_CHAR * i - 2 for i in at]
    run = Line(1, (86, 99, 86 + PER_CHAR * len(text), 112), text, 10, False, False,
               "OCR" if detected else "Helvetica", ocr=detected)
    return [box(i, x) for i, x in enumerate(xs)], run


@pytest.mark.parametrize("text, at, detected, labels", [
    # The first box's label stops where the next boxes' own labels start.
    ("Male ■ Female", [5], False, ["Male", "Female"]),
    ("Yes ■ No ■ N/A", [4, 9], False, ["Yes", "No", "N/A"]),
    # A marker or box count that does not match the run's parts gives the later boxes no
    # label of their own, so the first keeps the whole run.
    ("Yes • see note ■ No", [15], False, None),
    # A scan's labels-first run with a box left of it: each word labels the box after it, and
    # the box on the left takes none of them a second time.
    ("A □ B □", [2, 6], True, [None, "A", "B"]),
])
def test_every_word_of_a_checkbox_run_is_in_the_output_once(text, at, detected, labels):
    boxes, run = _run_with_boxes(text, at, detected)
    nodes = _analysed(boxes, [run])
    assert _output_words(nodes) == sorted(_printed_words(text))
    if labels is not None:
        assert [n.text for n in nodes if n.role == Role.FIELD] == labels


def test_a_box_glyph_read_out_of_order_does_not_give_its_label_to_the_next_box():
    # "Q? [box] Yes [box] No", whose text layer holds both box glyphs before "Yes": "Q? ■",
    # "■ Yes", "No" (the Medicare supplement application, page 3). The second box ends where
    # "■ Yes" ends, with no room for "Yes" after it, so "Yes" is still the first box's.
    question = "Have you used tobacco products in the past 12 months?"
    lines = [_line(f"{question} ■", (39.5, 628.8, 327.2, 643.2)),
             _line("■ Yes", (329.9, 628.8, 364.2, 643.2)),
             _line("No", (367.6, 628.8, 381.6, 643.2))]
    boxes = [Widget(1, i, "checkbox", (x, 631.5, x + 9.5, 641.2), name="Check Box9", tooltip=question)
             for i, x in enumerate((317.8, 354.7))]
    nodes = _analysed(boxes, lines)
    [group] = [n for n in nodes if n.role == Role.GROUP]
    assert group.text == question
    assert [c.text for c in group.children] == ["Yes", "No"]
    assert _output_words(nodes) == sorted(_printed_words(" ".join(line.text for line in lines)))


@pytest.mark.parametrize("text, at, options", [
    ("Yes ■ No ■", [4, 9], ["Yes", "No"]),
])
def test_a_native_row_that_prints_each_label_before_its_box_gives_no_box_the_next_ones_label(
        text, at, options):
    # An AcroForm row with nothing after its last box prints each label before its box: "Yes"
    # is the first box's, not a question, so cutting the run there would name the first box "No".
    boxes, run = _run_with_boxes(text, at, first=False)
    nodes = _analysed(boxes, [run])
    fields = {n.attrs["fid"]: n for n in nodes if n.role == Role.FIELD}
    assert len(fields) == len(options)
    for box, option in zip(boxes, options):
        field = fields[f"f1-{box.index}"]
        # Its own option, or no name and a review flag, but never another box's option.
        assert field.text in (None, option)
        assert {field.text, field.attrs.get("aria")} & (set(options) - {option}) == set()
        assert field.text or "label-missing" in {f.code for f in field.facts}
    assert _output_words(nodes) == sorted(_printed_words(text))


@pytest.mark.parametrize("text, at, after", [
    ("Yes ■ No ■", [4, 9], "Date"),
])
def test_unrelated_words_right_of_a_labels_first_row_do_not_cut_it(text, at, after):
    # Words printed just right of the last box are not its label when they belong to another
    # field, and a head that does not read as a question ("Yes", "Sex: Male") is an option.
    boxes, run = _run_with_boxes(text, at, first=False)
    x0 = boxes[-1].bbox[2] + 8
    other = _line(after, (x0, 99, x0 + PER_CHAR * len(after), 112))
    nodes = _analysed(boxes, [run, other])
    first = next(n for n in nodes if n.role == Role.FIELD and n.attrs["fid"] == "f1-0")
    assert first.text is None and "label-missing" in {f.code for f in first.facts}
    assert not any(n.role == Role.GROUP and n.text for n in nodes)
    assert _output_words(nodes) == sorted(_printed_words(f"{text} {after}"))


def test_an_option_letter_is_not_cut_out_of_a_word_in_its_cell():
    table = TableData(1, (30, 130, 570, 170), [["Available throughout Arizona Plan: ■ A ■ D \uf0a8"]],
                      grid=[[(30, 130, 570, 170)]])
    lines = [_line("A ■", (77, 140, 102, 155)), _line("D", (106, 140, 114, 155))]
    boxes = [Widget(1, i, "checkbox", (x, 141, x + 9, 151), name="plan")
             for i, x in enumerate((65, 93))]
    plan = plan_forms(PageContent(1, 612, 792, lines, images=[], widgets=boxes),
                      lines, [], [table])
    assert plan.tables[0].rows[0][0] == "Available throughout Arizona Plan: \uf0a8"


def _contract_rows(tooltip):
    """A row label beside two rows: a shaded caption cell, and the text box's own cell under it
    (the group contract form's PERSON AUTHORIZED TO SIGN CONTRACT *)."""
    table = TableData(1, (0, 0, 400, 40), [["PERSON AUTHORIZED *", "Name and title"], [None, ""]],
                      method="ruled",
                      grid=[[(0, 0, 100, 40), (100, 0, 400, 15)], [None, (100, 15, 400, 40)]])
    widget = Widget(1, 0, "text", (102, 18, 398, 38), name="rep", tooltip=tooltip)
    [node] = _plan([widget], tables=[table]).cells[(0, 1, 1)]
    return node


def test_a_field_name_tooltip_gives_way_to_the_caption_over_its_box():
    # Group contract form p1: the tooltip "Name and title ..._Row" joins the author's field-name
    # parts; the shaded cell over the box prints the caption.
    node = _contract_rows("Name and title_Row")
    assert node.attrs["aria"] == "Name and title"
    assert node.attrs["label"] == "printed-nearby"
    assert node.attrs["tooltip"] == "Name and title_Row"  # kept, as the control's title


def test_a_row_label_reaching_down_from_the_header_rows_ends_them():
    # Group contract form p1: the table's first row was read as its header row, but its row
    # label spans the field rows under it; HTML lets no rowspan cross from the head to the body.
    from reflow.analyze.table_nodes import table_node

    table = TableData(1, (0, 0, 400, 40), [["PERSON AUTHORIZED *", "Name and title"], [None, ""]],
                      method="ruled", header_rows=1,
                      grid=[[(0, 0, 100, 40), (100, 0, 400, 15)], [None, (100, 15, 400, 40)]])
    node = table_node(table)
    assert node.attrs["header_rows"] == 0
    assert node.children[0].children[0].role == Role.TD
    assert node.children[0].children[0].attrs["rowspan"] == 2


def test_a_control_in_a_merged_cell_stays_in_its_row_under_a_caption():
    # A control whose cell is not a cell of the rows goes in its row's first cell. With a
    # caption before the rows, it went in the row above (and was lost from the first row).
    from reflow.analyze.table_nodes import table_node

    def control(name):
        return Node(Role.FIELD, page=1, text=name)

    table = TableData(1, (0, 0, 400, 40), [["Name", "Date"], ["Signed", ""]], method="ruled",
                      header_rows=0, caption="Signatures")
    node = table_node(table, {(0, 7): [control("first")], (1, 7): [control("second")]})
    caption, first, second = node.children
    assert caption.role == Role.CAPTION and not caption.children
    assert [f.text for f in first.children[0].children] == ["first"]
    assert [f.text for f in second.children[0].children] == ["second"]


def _row_ends(table):
    """The column each row of a table node ends at, laid out as a browser lays it out: a cell
    takes the first column that the cells reaching down from the rows above leave free."""
    held, ends = {}, []
    for tr in (c for c in table.children if c.role == Role.TR):
        taken = set(held)
        end = max(taken, default=-1) + 1
        held = {c: n - 1 for c, n in held.items() if n > 1}
        col = 0
        for cell in tr.children:
            while col in taken:
                col += 1
            for c in range(col, col + cell.attrs.get("colspan", 1)):
                if cell.attrs.get("rowspan", 1) > 1:
                    held[c] = cell.attrs["rowspan"] - 1
            col += cell.attrs.get("colspan", 1)
            end = max(end, col)
        ends.append(end)
    return ends


def _attestation(inner=""):
    """Form I-9 p1, the citizenship question: a row label, the question's cell beside it, and
    inside that cell the ruled square of a check box (`inner` is the text read in the square:
    none, but for a test)."""
    rows = [["I attest", "Check one of these", None, None],
            [None, None, inner, None],
            [None, "", "", "until"]]
    grid = [[(0, 0, 100, 50), (100, 0, 400, 30), None, None],
            [None, None, (110, 20, 120, 30), None],
            [None, (100, 30, 110, 50), (110, 30, 120, 50), (120, 30, 400, 50)]]
    return TableData(1, (0, 0, 400, 50), rows, method="ruled", header_rows=0, grid=grid)


def test_a_box_drawn_inside_a_larger_cell_is_part_of_that_cell():
    # Form I-9 p1: the square of the first check box made a cell of its own inside the cell of
    # its question, which HTML cannot say. The question's cell spanned its rows all the same, so
    # the square and the cells after it were pushed out past the table's last column (rows of
    # 15 to 46 columns in a grid of 29), and the choices were set in a column 109 px wide.
    from reflow.analyze.table_nodes import table_node

    choices, date = Node(Role.FIELD, page=1, text="choices"), Node(Role.FIELD, page=1, text="date")
    node = table_node(_attestation(), {(1, 2): [choices], (1, 3): [date]})
    first, last = node.children
    label, question = first.children
    assert [c.text for c in question.children] == ["choices", "date"]
    assert (label.attrs["rowspan"], question.attrs["colspan"]) == (2, 3)
    # The square's row has no cell of its own left: it is not a row of the table.
    assert "rowspan" not in question.attrs and node.attrs["rows"] == 2
    assert [c.text for c in last.children] == ["", "", "until"]
    assert _row_ends(node) == [4, 4]


def _texts(node):
    return [[c.text for c in tr.children] for tr in node.children]


def test_a_box_with_text_inside_a_larger_cell_stays_a_cell():
    # Publication 17 p33: the lines of a worksheet lay in one tall box, and only as a part of its
    # text. Nobody could move from line to line, or pair a line with its amount.
    from reflow.analyze.table_nodes import table_node

    rows = [["4. Savings 5. Add lines 2 to 4 6. Lodging", None, "4."], [None, "Add lines 2 to 4", "5."],
            [None, None, "6."]]
    grid = [[(0, 0, 300, 60), None, (300, 0, 400, 20)], [None, (50, 20, 300, 40), (300, 20, 400, 40)],
            [None, None, (300, 40, 400, 60)]]
    amount = Node(Role.FIELD, page=1, text="amount")
    node = table_node(TableData(1, (0, 0, 400, 60), rows, method="ruled", header_rows=0, grid=grid),
                      {(1, 1): [amount]})
    # The larger cell keeps the column that is free of them, and says their text no more.
    assert _texts(node) == [["4. Savings 5. 6. Lodging", "", "4."], ["Add lines 2 to 4", "5."], ["", "6."]]
    assert node.children[0].children[0].attrs["rowspan"] == 3
    assert node.children[1].children[0].children == [amount]
    assert _row_ends(node) == [3, 3, 3]


def test_column_headers_in_the_box_of_the_header_over_them_stay_cells():
    # EPA inventory p84: the box of "Approach 2" reached down over two of the column headers
    # under it. They became part of its text, and it, a cell from the head into the body, left
    # the table without a header row.
    from reflow.analyze.table_nodes import table_node

    rows = [["", "Approach 2", None], ["Gas", "Level", "Trend"], ["CO2", "1", "2"]]
    grid = [[(0, 0, 100, 40), (100, 0, 300, 40), None],
            [(0, 12, 100, 40), (100, 12, 200, 40), (200, 12, 300, 40)],
            [(0, 40, 100, 60), (100, 40, 200, 60), (200, 40, 300, 60)]]
    node = table_node(TableData(1, (0, 0, 300, 60), rows, method="ruled", header_rows=1, grid=grid))
    assert _texts(node) == [["", "Approach 2"], ["Gas", "Level", "Trend"], ["CO2", "1", "2"]]
    assert node.attrs["header_rows"] == 1 and node.children[0].children[1].role == Role.TH
    assert _row_ends(node) == [3, 3, 3]


def test_a_text_a_larger_cell_holds_more_than_once_is_left_in_it():
    # Which of the two is the inner box's cannot be told: nothing is dropped.
    from reflow.analyze.table_nodes import table_node

    table = _attestation(inner="(see page 2)")
    table.rows[0][1] = "Check one (see page 2) or none (see page 2)"
    node = table_node(table)
    assert node.children[0].children[1].text == "Check one (see page 2) or none (see page 2)"
    assert "(see page 2)" in _texts(node)[1]
    assert _row_ends(node) == [4, 4, 4]


def test_a_merged_place_is_found_under_a_box_that_runs_over_later_columns():
    # Form I-9 p1: the narrowest box that starts in the second column is a wide answer box,
    # whose middle lies two columns on. Measured there, the places under the row label were
    # under no cell, and each of its rows got an empty cell of two columns in front.
    from reflow.analyze.table_nodes import table_node

    rows = [["Label", None, "B"], [None, None, "C"], ["D", "E", None]]
    grid = [[(0, 0, 100, 40), None, (100, 0, 200, 20)],
            [None, None, (100, 20, 200, 40)],
            [(0, 40, 50, 60), (50, 40, 200, 60), None]]
    node = table_node(TableData(1, (0, 0, 200, 60), rows, method="ruled", header_rows=0, grid=grid))
    assert [[c.text for c in tr.children] for tr in node.children] == [["Label", "B"], ["C"], ["D", "E"]]
    label = node.children[0].children[0]
    assert (label.attrs["colspan"], label.attrs["rowspan"]) == (2, 2)
    assert _row_ends(node) == [3, 3, 3]


def test_a_cell_that_reaches_down_does_not_take_the_empty_places_beside_it():
    # Census P60-273 p49: "Shares of household income" is two rows of the grid deep, and the
    # headers beside it start half way down, under a title printed in no box. The places under
    # no box joined the cell on their left: "Shares" then covered their columns in its second
    # row too, and the headers that are there were pushed out past the table's last column.
    from reflow.analyze.table_nodes import table_node

    rows = [["Shares", None, None], [None, "Gini", None], ["Lowest", None, "e=0.25"]]
    grid = [[(0, 0, 100, 20), None, None],
            [None, (100, 10, 150, 40), None],
            [(0, 20, 100, 40), None, (150, 20, 200, 40)]]
    node = table_node(TableData(1, (0, 0, 200, 40), rows, method="ruled", header_rows=0, grid=grid))
    assert [[c.text for c in tr.children] for tr in node.children] == [
        ["Shares", ""], ["Gini", ""], ["Lowest", "e=0.25"]]
    shares, beside = node.children[0].children
    assert shares.attrs.get("rowspan") == 2 and "colspan" not in shares.attrs
    assert beside.attrs["colspan"] == 2
    assert _row_ends(node) == [3, 3, 3]


def test_a_merged_place_past_a_cell_from_above_does_not_join_the_cell_before_it():
    # Census P60-273 p64: "Below poverty" took the place after the "Total" that reaches down
    # beside it, and so ran over that "Total".
    from reflow.analyze.table_nodes import table_node

    rows = [["All", None, "Total", None], ["Below", None, None, None], ["1", "2", "3", "4"]]
    grid = [[(0, 0, 100, 10), None, (100, 0, 150, 20), None],
            [(0, 10, 100, 20), None, None, None],
            [(0, 20, 50, 30), (50, 20, 100, 30), (100, 20, 150, 30), (150, 20, 200, 30)]]
    node = table_node(TableData(1, (0, 0, 200, 30), rows, method="ruled", header_rows=0, grid=grid))
    assert _texts(node) == [["All", "Total", ""], ["Below", ""], ["1", "2", "3", "4"]]
    assert node.children[1].children[0].attrs["colspan"] == 2
    assert _row_ends(node) == [4, 4, 4]


def _names(plan):
    """The printed label (or aria name) of every check box the plan placed, in order."""
    boxes = [k for n in plan.flow for k in ([n] if n.role == Role.FIELD else n.children)]
    return [k.text or k.attrs.get("aria") for k in boxes]


def test_a_row_of_numbers_names_the_boxes_over_it_one_number_each():
    """The missing-teeth chart: a number printed over each of 16 boxes."""
    line = _line(" ".join(str(n) for n in range(1, 5)), (28, 100, 108, 108))
    boxes = [Widget(1, k, "checkbox", (23 + 25 * k, 98, 36 + 25 * k, 110), name=str(31 + k)) for k in range(4)]
    assert _names(_plan(boxes, [line])) == ["1", "2", "3", "4"]


def test_a_hint_under_a_caption_names_the_box_with_both():
    lines = [_line("MEDICARE", (33, 96, 70, 104)), _line("(N.º de Medicare)", (33, 111, 70, 118)),
             _line("MEDICAID", (85, 96, 115, 104)), _line("(N.º de Medicaid)", (85, 111, 121, 118))]
    boxes = [Widget(1, 0, "checkbox", (20, 107, 30, 117), name="a"),
             Widget(1, 1, "checkbox", (72, 107, 82, 117), name="b")]
    assert _names(_plan(boxes, lines)) == ["MEDICARE (N.º de Medicare)", "MEDICAID (N.º de Medicaid)"]


