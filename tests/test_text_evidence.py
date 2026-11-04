from reflow.analyze.review import queue
from reflow.analyze.text_evidence import (flag_text, ligature_repairs, table_like,
                                          unfinished_reason)
from reflow.extract.chars import _Char
from reflow.extract.lines import Line
from reflow.extract.pages import PageContent
from reflow.extract.text import _dropped_ligature_words, _wide_f
from reflow.model import Document, Node, PageInfo, Role, Source


def _doc(*blocks: Node) -> Document:
    doc = Document(Node(Role.DOC), pages=[PageInfo(1, 612, 792), PageInfo(2, 612, 792)])
    doc.meta["lang"] = "en"
    doc.root.children = list(blocks)
    return doc


def _p(text: str, role: Role = Role.P, **kw) -> Node:
    return Node(role, page=kw.pop("page", 1), text=text, confidence=0.7, **kw)


def test_open_parenthesis_continued_by_the_next_block():
    assert unfinished_reason("You do not certify your TIN when required (see the instructions for",
                             "Part II for details);")
    assert unfinished_reason("You do not certify your TIN when required (see the instructions for",
                             "Part II (again) for details") is None


def test_dangling_ending_needs_a_continuation_start():
    assert unfinished_reason("The partnership must withhold tax on income of the", "foreign partner.")
    assert unfinished_reason("The partnership must withhold tax on income of the",
                             "Payments are due.") is None
    # a cross-reference title is capitalised on both sides of the break
    assert unfinished_reason("Certify that the code is correct. See What Is",
                             "FATCA Reporting, later, for further information.")


def test_finished_or_short_endings_are_left_alone():
    assert unfinished_reason("Certify that you are not subject to backup withholding; or",
                             "claim exemption") is None
    assert unfinished_reason("Send it to the IRS", "and wait") is None
    assert unfinished_reason("Name of the", "applicant") is None   # four words: a label


def test_table_like_numeric_fragments_are_not_broken_sentences():
    row = "Salaries and expenses 1,204 3,455 (12) 4,601 6,002 for the"
    assert table_like(row)
    assert unfinished_reason(row, "of the Department of Commerce") is None
    assert table_like("Administrative provisions ........ 15 and the")
    assert not table_like("The partnership must withhold tax on income of the")


def test_only_prose_blocks_are_checked():
    heading = _p("Section 12 of the Internal Revenue Code and the", Role.H3)
    after = _p("foreign partner pays.")
    assert flag_text(_doc(heading, after))["unfinished-sentence"] == 0


def test_unfinished_block_is_a_review_item_only_when_it_continues_below_in_its_column():
    broken = _p("Claim it when required (see the instructions for", Role.LI,
                bbox=(50, 100, 300, 112))
    rest = _p("Part II for details);", bbox=(50, 114, 300, 126))
    wrap = _p("Payments are due in the next calendar year of the", bbox=(50, 700, 280, 720))
    column = _p("year after filing.", bbox=(320, 90, 560, 110))
    doc = _doc(broken, rest, wrap, column)
    counts = flag_text(doc)
    assert (counts["unfinished-sentence"], counts["dropped-ligature"]) == (1, 0)
    assert flag_text(doc)["unfinished-sentence"] == 0   # idempotent
    items = queue(doc)
    assert [(i["warn"], i["id"] == broken.id) for i in items] == [("unfinished-sentence", True)]


def _chars(text: str, widths: dict[str, float]) -> list[_Char]:
    out, x = [], 0.0
    for i, ch in enumerate(text):
        w = widths.get(ch, 3.0)
        out.append(_Char(ch, x, 0, x + w, 9, 9.0, False, False, "Serif", ch == " ", False,
                         False, None))
        x += w
    return out


def test_wide_f_marks_only_an_f_wider_than_the_fonts_usual_f():
    usual = _chars("of if off often after of fee ", {"f": 3.6})
    chars = usual + _chars("specifcally", {"f": 5.0})
    wide = _wide_f(chars)
    assert len(wide) == 1
    line = [c for c in chars if c.ch != " "][-11:]
    line[0].space_before = True
    assert _dropped_ligature_words(line, wide) == ("specifcally",)


def test_an_intact_fl_ligature_is_not_a_dropped_one():
    # pdfium reads an intact ligature as two characters in the glyph's one box: the "l" of
    # "flexibility" is in the wide "f"'s box. A dropped "i" leaves the next letter in its own box.
    usual = _chars("of if off often after of fee ", {"f": 3.6})
    intact = _chars("flexibility", {"f": 6.0})
    intact[1].x0, intact[1].x1 = intact[0].x0, intact[0].x1
    dropped = _chars("flled", {"f": 6.0})
    chars = usual + intact + dropped
    chars[len(usual)].space_before = chars[len(usual) + len(intact)].space_before = True
    wide = _wide_f(chars)
    assert len(wide) == 2
    assert _dropped_ligature_words(chars[len(usual):len(usual) + len(intact)], wide) == ()
    assert _dropped_ligature_words(chars[len(usual) + len(intact):], wide) == ("flled",)


def test_ordinary_words_with_an_f_pair_are_never_suspects():
    for word in ("halfback", "Afghanistan", "dwarfs", "https://golf.com/fn", "office"):
        chars = _chars(word, {"f": 3.6})
        assert _dropped_ligature_words(chars, _wide_f(chars)) == ()


def test_dropped_ligature_is_reported_once_per_page_with_the_repairs():
    a = _p("The rule has specifcally been confned.", bbox=(50, 100, 300, 112))
    b = _p("A second specifc note.", bbox=(50, 120, 300, 132))
    c = _p("Another confned note.", page=2)
    ocr = _p("Scanned confned text", page=2, source=Source.OCR)
    doc = _doc(a, b, c, ocr)

    def line(page, words, box):
        return Line(page, box, "", 9.0, False, False, "Serif", ligature_words=words)

    pages = [PageContent(1, 612, 792, [line(1, ("specifcally", "confned"), (50, 100, 300, 112)),
                                       line(1, ("specifc",), (50, 120, 300, 132))], []),
             PageContent(2, 612, 792, [line(2, ("confned",), (50, 100, 300, 112))], [])]
    assert flag_text(doc, pages)["dropped-ligature"] == 2
    assert [f.code for f in a.facts] == ["dropped-ligature"]
    assert b.facts == [] and ocr.facts == []
    assert "specifcally (for specifically or speciflcally)" in a.facts[0].detail
    assert {(i["severity"], i["label"]) for i in queue(doc)} == {
        ("error", "Words missing the letters of a fi ligature")}
    assert ligature_repairs("confned") == ["confined", "conflned"]


def test_without_measured_geometry_no_word_is_called_a_dropped_ligature():
    node = _p("Afghanistan halfback dwarfs specifcally")
    assert flag_text(_doc(node), [])["dropped-ligature"] == 0


def _table(*rows: list[str]) -> Node:
    return Node(Role.TABLE, page=1, children=[
        Node(Role.TR, page=1, children=[Node(Role.TD, page=1, text=t) for t in row])
        for row in rows])


def test_literal_bullets_count_only_glyphs_that_open_an_item():
    from reflow.analyze.text_evidence import literal_bullets
    assert literal_bullets("Incorrect examples: \u2022 Contracted with BCBS. \u2022 We are Blue.") == 2
    assert literal_bullets("\u2022 Single item") == 1
    assert literal_bullets("No bullets here, only a dot. And a point.") == 0
    assert literal_bullets("trailing bullet \u2022") == 0


def test_literal_bullets_in_cells_and_paragraphs_are_flagged_but_lists_are_not():
    cell = _p("Correct examples: \u2022 one \u2022 two", Role.TD)
    clean = _p("Correct examples", Role.TD)
    item = _p("Contracted with Blue Cross", Role.LI)
    doc = _doc(_p("Intro text here."), Node(Role.TABLE, page=1, children=[
        Node(Role.TR, page=1, children=[cell, clean])]), item)
    assert flag_text(doc)["literal-bullets"] == 1
    assert [f.code for f in cell.facts] == ["literal-bullets"] and item.facts == []


def test_empty_header_row_needs_a_whole_row_of_empty_cells_above_content():
    from reflow.analyze.text_evidence import empty_header_row
    assert empty_header_row(_table(["", "", ""], ["Correct", "x", "y"]))
    assert not empty_header_row(_table(["", "Name"], ["a", "b"]))   # a blank corner is fine
    assert not empty_header_row(_table(["", ""], ["", ""]))          # nothing to head
    assert not empty_header_row(_table(["", ""]))                    # one row
    doc = _doc(_table(["", ""], ["a", "b"]))
    assert flag_text(doc)["empty-header-row"] == 1
    assert [i["warn"] for i in queue(doc)] == ["empty-header-row"]


def _list(*markers: str, page: int = 1) -> Node:
    return Node(Role.LIST, page=page, attrs={"ordered": True}, children=[
        Node(Role.LI, page=page, text=f"item {m}", attrs={"marker": m}) for m in markers])


def test_a_list_whose_numbering_runs_on_from_the_list_above_is_flagged_once():
    first = _list("(a)")
    second = _list("(b)", "(c)")
    field = Node(Role.FIELD, page=1)
    doc = _doc(first, field, second)
    assert flag_text(doc)["split-list"] == 1
    assert flag_text(doc)["split-list"] == 0   # idempotent
    assert [f.code for f in second.children[0].facts] == ["split-list"]
    assert second.children[1].facts == [] and first.children[0].facts == []
    assert [i["warn"] for i in queue(doc)] == ["split-list"]


def test_lists_that_start_over_or_sit_apart_are_not_one_split_list():
    assert flag_text(_doc(_list("(a)", "(b)"), _list("(a)")))["split-list"] == 0   # starts over
    assert flag_text(_doc(_list("1."), _list("3.")))["split-list"] == 0            # a gap
    assert flag_text(_doc(_list("1."), _p("Notes, then more steps."), _list("2.")))["split-list"] == 0
    assert flag_text(_doc(_list("1."), _list("2.", page=2)))["split-list"] == 0    # next page
    bullets = Node(Role.LIST, page=1, attrs={"ordered": False}, children=[
        Node(Role.LI, page=1, text="x", attrs={"marker": "•"})])
    assert flag_text(_doc(bullets, bullets))["split-list"] == 0


def test_a_word_ending_its_line_in_a_hyphen_is_found_run_on_into_the_next():
    from reflow.analyze.text_evidence import _find
    assert _find("Soun C.14L-61 x", "C.14L-", 0) == 5      # the kept layer's line-end word (#147)
    assert _find("Soun C.14L61 x", "C.14L", 0) == -1       # otherwise a word stays whole
