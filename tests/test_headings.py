"""Which blocks are headings: fragments, bullets, index entries, single characters, folios."""

import pytest

from reflow.analyze.blocks import Block
from reflow.analyze.headings import (
    heading_decision,
    join_wrapped_headings,
)
from reflow.analyze.layout import analyze
from reflow.extract.lines import Line
from reflow.extract.pages import PageContent
from reflow.model import Role


def line(top, text, *, size=10.0, bold=False, x0=72.0, width=200.0):
    return Line(page=1, bbox=(x0, top, x0 + width, top + 10), text=text, size=size,
                bold=bold, italic=False, font="Helvetica")


def roles_on_a_page(*lines):
    """The roles analyze gives the lines of one page, artifacts left out."""
    page = PageContent(1, 612, 792, list(lines), [])
    return [(n.role, n.text) for n in analyze([page]) if n.role != Role.ARTIFACT]


def heading(blocks, index=0, body=10.0):
    return heading_decision(blocks[index], body, blocks)[0]


def test_a_bold_lead_in_split_mid_word_is_not_a_heading():
    # p17 p130: "Getting tax forms and publica" + "tions. Go to IRS.gov/Forms ..."
    lead = Block([line(100, "Getting tax forms and publica", bold=True)])
    rest = Block([line(112, "tions. Go to IRS.gov/Forms to view, download, or print.")])
    blocks = [lead, rest]
    assert heading(blocks) is None
    assert heading_decision(lead, 10.0, blocks)[1] == (
        "the next line goes on in lowercase: a run-in lead or a split sentence")


def test_a_short_bold_line_with_body_text_under_it_is_a_heading():
    # provider guide p2: "Types of audits" (11 pt, 15.8 tall) over a full-width paragraph whose
    # line box overlaps it by leading alone.
    title = Block([Line(page=1, bbox=(72.0, 233.5, 152.8, 249.3), text="Types of audits",
                        size=11.0, bold=True, italic=False, font="Helvetica")])
    body = Block([Line(page=1, bbox=(72.0, 246.3, 516.7, 261.3),
                       text="Under the terms of the provider's contract, AZ Blue may audit.",
                       size=11.0, bold=False, italic=False, font="Helvetica")])

    assert heading([title, body], body=11.0) == (11.0, True)


def test_a_list_bullet_keeps_its_same_baseline_body_text():
    from collections import Counter

    from reflow.analyze.blocks import marker_of
    from reflow.analyze.lists import list_items

    item_line = line(100, "• No tax on car loan interest.", x0=100)
    item = Block([item_line], marker=marker_of(item_line.text))
    body = Block([line(108, "If you paid qualified loan interest.", x0=110)])
    blocks = list_items([item, body], Counter({(100, 10.0): 2}))

    assert len(blocks) == 1
    assert blocks[0].item
    assert "If you paid qualified loan interest." in blocks[0].text


@pytest.mark.parametrize("text", [
    "Section 1 - Project Description",
    "SECTION 2 – Scope of Work",
    "Section 3 — Requirements",
    "Section 4: Evaluation",
])
def test_numbered_section_heading_is_not_emitted_as_the_document_title(text):
    body = [line(130 + 12 * i, "Proposals are scored on the criteria in this section.") for i in range(6)]

    assert roles_on_a_page(line(100, text, size=15.0), *body)[0] == (Role.H2, text)


def test_overlapping_small_brand_text_does_not_split_a_wrapped_display_title():
    title = Block([Line(1, (35.46, 104, 288.51, 151.44), "How accident", 39, True, False,
                        "Univers-Bold")])
    brand = Block([Line(1, (499.5, 111, 585.54, 142), "ACCIDENT INSURANCE", 14, True, False,
                        "Univers-Bold")])
    continuation = Block([Line(1, (35.46, 145, 548.24, 192.43),
                              "insurance can help enhance", 39, True, False, "Univers-Bold")])

    joined = join_wrapped_headings([title, brand, continuation], body=9)

    assert [block.text for block in joined] == [
        "How accident insurance can help enhance", "ACCIDENT INSURANCE"]


def test_index_entries_bold_and_smaller_than_body_are_not_headings():
    # p17 p138: "Passive activity:" and "Payment of estimated tax 43" at 7.5 pt in an index
    body = Block([line(100, "A paragraph of ordinary body text, at the usual size.")])
    colon = Block([line(120, "Passive activity:", size=7.5, bold=True)])
    refs = Block([line(140, "Payment of estimated tax 43", size=7.5, bold=True)])
    assert heading([body, colon, refs], index=1) is None
    assert heading([body, colon, refs], index=2) is None


def test_a_section_label_ending_in_a_colon_stays_a_heading():
    # budget p5: "Detailed Budget Estimates by Agency:" and "Other Materials:" are labels of a
    # table of contents; their entries have no page numbers in the text, so nothing indexes them.
    label = Block([line(100, "Detailed Budget Estimates by Agency:", size=10.0, bold=True)])
    entry = Block([line(116, "Explanation of Estimates ........", size=10.0, x0=99.0)])
    assert heading([label, entry]) == (10.0, True)


def test_single_characters_and_symbols_are_never_headings():
    # naca p2 and p6 ("w", "u", "V") and p17's index letters ("C", "D")
    for text in ("w", "u", "V", "C", "•", "–"):
        block = Block([line(100, text, size=14.0, bold=True)])
        assert heading([block]) is None, text


def joined(blocks, body=8.0, ruled=()):
    from reflow.analyze.headings import join_wrapped_headings
    return join_wrapped_headings(blocks, body, ruled)


def test_a_name_wrapped_onto_a_second_line_in_the_same_style_is_one_heading():
    # pima p445: "Felix Tacoronte, Carmen L, MD" over "(F)", both bold
    name = Block([line(100, "Felix Tacoronte, Carmen L, MD", size=10.0, bold=True, width=120)])
    rest = Block([line(112, "(F)", size=10.0, bold=True, width=20)])
    blocks = joined([name, rest], body=8.0)
    assert len(blocks) == 1
    assert blocks[0].text == "Felix Tacoronte, Carmen L, MD (F)"
    assert heading(blocks, body=8.0) == (10.0, True)


def test_a_short_label_inside_a_ruled_form_area_is_not_a_heading():
    # fw9 p1: "Sign" and "Here" in the signature box, "or" between two boxes
    box = (35.0, 575.2, 577.0, 600.9)
    sign = Block([line(576.6, "Sign", size=10.0, bold=True, x0=36.0, width=21.0)])
    here = Block([line(588.0, "Here", size=10.0, bold=True, x0=36.0, width=23.0)])
    signature = Block([line(577.0, "Signature of", size=7.0, x0=70.0, width=50.0),
                       line(584.0, "U.S. person  Date", size=7.0, x0=70.0, width=80.0)])
    blocks = [sign, here, signature]
    assert heading([sign]) == (10.0, True)
    for label in (sign, here):  # they share their column, so neither is a banner
        assert heading_decision(label, 8.0, blocks, [box])[0] is None
    assert "ruled form area" in heading_decision(sign, 8.0, blocks, [box])[1]


def test_a_bold_kicker_in_the_corner_beside_a_much_larger_title_is_not_a_heading():
    # az-accident-insurance-flyer p1: "EMPLOYER" at the right edge, on the rows of the headline's
    # first line, which is 2.8 times its size; the headline's box reaches under it.
    def at(text, box, size):
        return Line(page=1, bbox=box, text=text, size=size, bold=True, italic=False,
                    font="Helvetica")

    kicker = Block([at("EMPLOYER", (503.2, 96.9, 581.9, 114.0), 14.0)])
    title = Block([at("How accident", (35.5, 103.9, 288.5, 151.4), 39.0),
                   at("insurance can help enhance", (35.5, 144.9, 548.2, 192.4), 39.0)])
    assert heading([title, kicker], body=10.0, index=1) is None
    assert heading([title, kicker], body=10.0) == (39.0, True)


def test_a_caption_line_is_never_a_heading_even_at_heading_size():
    # census p60: "Table A-1. Summary" set bold at 14 pt; epa and nasa: "Table ES-1:" and
    # "Figure D-1." at heading size became h4-h6.
    for text in ("Figure 3. Population by region", "Table A-1. Summary of results",
                 "Table ES-1: Emissions by sector", "Figure D-1. Site map",
                 "Fig. 2: Trends", "Table D-1 Requirements Verification Matrix",
                 "Figure 4-A. Do You Have To Pay Estimated Tax?"):
        block = Block([line(100, text, size=14.0, bold=True)])
        assert heading([block]) is None, text
        assert "caption" in heading_decision(block, 10.0, [block])[1], text


def test_a_centred_title_whose_second_line_starts_with_a_stray_dash_is_one_heading():
    # naca p1: the text layer puts "- " before the second line of a centred title; the page has none
    first = Block([line(100, "EFFECT OF CENTRIFUGAL FORCE ON THE ELASTIC", size=15.6, x0=124.45, width=399.4)])
    second = Block([line(108, "- CURVE OF A VIBRATING CANTILEVER BEAM", size=15.6, x0=148.14, width=352.1)])
    blocks = joined([first, second], body=10.3)
    assert len(blocks) == 1
    assert blocks[0].text == "EFFECT OF CENTRIFUGAL FORCE ON THE ELASTIC CURVE OF A VIBRATING CANTILEVER BEAM"
    assert heading(blocks, body=10.3) == (15.6, False)


@pytest.mark.parametrize("text", [
    "LINE 11", "LINE33", "J. LI N E 24a", "LINE 25 LINE 28 LINE 33",
    "Insured\u2019s name (LINE 4)", "ID number (LINE 1a)"])
def test_the_label_of_a_line_of_a_form_is_text_not_a_heading(text):
    # az-claim-form-instruction-booklet p3 and p4: the red "LINE 11" labels beside the
    # picture of a claim form and in the list under it, bold and set large, as OCR reads them
    label = Block([line(100, text, size=14.0, bold=True)])
    body = Block([line(130, "Your diagnosis, found on the statement from your provider.", size=10.0)])
    assert heading([label, body]) is None
    assert "label of a line of a form" in heading_decision(label, 10.0, [label, body])[1]


def test_a_chapter_numeral_set_above_its_title_is_one_heading():
    # p17 p94: "10." set alone in display type, over "Standard Deduction" at the same left edge
    numeral = Block([line(100, "10.", size=18.0, bold=True, x0=42.0, width=20)])
    title = Block([line(123, "Standard Deduction", size=18.0, bold=True, x0=42.0, width=150)])
    blocks = joined([numeral, title], body=8.0)
    assert len(blocks) == 1
    assert blocks[0].text == "10. Standard Deduction"
    assert heading(blocks, body=8.0) == (18.0, True)


# --- stacked titles, bold sentences, index letters ---------------------------------------------------------------------

# A scan's body line read at a larger size (da-legislation p15: a 21.6 pt box among 11 pt lines,
# too tall for rhythm.snap_ocr_sizes). Body text 10 pt, x 72 to 540; the candidate is 13.8 pt.
LONG_LINE = "The party filing the motion is entitled to recover costs and fees"


def _page(candidate, *, ocr=True):
    def body(top, text):
        return Block([Line(page=15, bbox=(72.0, top, 540.0, top + 10), text=text, size=10.0,
                           bold=False, italic=False, font="GlyphLessFont", ocr=ocr)])
    return [body(80, "Section 4. Section 30.020, Civil Practice and Remedies Code, is amended"),
            body(120, "Under the rules of the court the clerk keeps the record of each motion."),
            candidate,
            body(200, "Section 5. The changes in law made by this Act apply to an action filed.")]


def _candidate(text, *, ocr=True, size=13.8, bold=False, x1=538.0, top=150.0, lines=1):
    return Block([Line(page=15, bbox=(72.0, top + i * 1.5 * size, x1, top + i * 1.5 * size + size),
                       text=text, size=size, bold=bold, italic=False, font="GlyphLessFont",
                       ocr=ocr) for i in range(lines)])


def test_a_long_ocr_line_that_fills_its_column_is_not_a_heading():
    cand = _candidate(LONG_LINE)
    blocks = _page(cand)

    style, why = heading_decision(cand, 10.0, blocks)
    assert style is None
    assert why == "OCR body text: eight or more words that run to the column's edge"


def test_an_ocr_display_title_stays_a_heading():
    # Bold, two lines, twice the body size: the display-title exemption overrides the veto.
    cand = _candidate("Conference Committee Report on the House Bill and Senate", size=20.0,
                      bold=True, lines=2)

    assert heading(_page(cand), 2) == (20.0, True)


def scanned(top, text, stroke, **kw):
    return Line(page=1, bbox=(72.0, top, 400.0, top + 10), text=text, size=10.0, bold=False,
                italic=False, font="GlyphLessFont", ocr=True, stroke=stroke, **kw)


PARAGRAPH = [scanned(130 + i * 12, text, 1.0) for i, text in enumerate([
    "Management is unaware of any conditions that could significantly",
    "impact the financial position of the District or any other factor"])]


@pytest.mark.parametrize("text,stroke", [
    ("conditions affecting current financial position", 2.1),   # fails ocr_gate: lowercase
    ("Management is unaware of any such conditions.", 2.1),     # a sentence
    ("By signing the filled-out form, you:", 2.1),               # a lead-in to a list
    ("Request Info", 2.1),                                        # under 12 letters
    ("Conditions Affecting Current Financial Position", 1.4),    # regular weight
])
def test_a_heavy_ocr_line_that_reads_as_text_or_is_light_is_not_a_heading(text, stroke):
    head = Block([scanned(100, text, stroke)])
    assert heading([head, Block(PARAGRAPH)]) is None


def test_a_section_number_line_that_holds_the_title_is_a_heading():
    # legislation p34: OCR reads the justified row as two lines, and the added section's
    # body, opened by its printed label, sits beside the title on the same row.
    title = Block([line(745, "Sec. 25A.00111.", size=11.0, x0=124, width=80),
                   line(745, "JUDGE'S EXPENSES; OFFICIAL DUTIES.", size=11.0, x0=215, width=270)])
    body = Block([line(745, "(a) A business court judge", size=11.0, x0=495, width=50)])
    assert heading([title, body], body=11.0) == (11.0, False)


def test_a_section_number_line_that_opens_an_amendment_sentence_is_not_a_heading():
    # legislation p5 and p24: the SECTION line holds no title.
    opener = Block([line(300, "SECTION 6. Section 30.015(a), Civil Practice and Remedies",
                         size=11.0, x0=124, width=420),
                    line(323, "Code, is amended to read as follows:", size=11.0, x0=78, width=250)])
    assert heading([opener], body=11.0) is None


def test_a_section_title_wrapped_onto_the_next_row_is_one_heading():
    # legislation p30: the title runs to the row's end, and its last word is the next row,
    # beside the body's printed label.
    top = Block([line(792, "Sec. 25A.0041.", x0=123, width=80),
                 line(792, "RULES RELATED TO JURISDICTIONAL", x0=215, width=330)])
    tail = Block([line(815, "DETERMINATION.", x0=79, width=98)])
    body = Block([line(815, "(a) The supreme court by rule shall", x0=190, width=355)])
    blocks = join_wrapped_headings([top, tail, body], 11.0)
    assert [b.text for b in blocks][0] == "Sec. 25A.0041. RULES RELATED TO JURISDICTIONAL DETERMINATION."
    assert heading(blocks, body=11.0) == (10.0, False)


# --- demoted_by_twin: a name the row-grid rule kept from a column of headings ---------------

