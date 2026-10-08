"""Which blocks are headings: fragments, bullets, index entries, single characters, folios."""

from reflow.analyze.layout import Block, heading_decision
from reflow.extract import Line


def line(top, text, *, size=10.0, bold=False, x0=72.0, width=200.0):
    return Line(page=1, bbox=(x0, top, x0 + width, top + 10), text=text, size=size,
                bold=bold, italic=False, font="Helvetica")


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


def test_a_heading_followed_by_a_sentence_is_still_a_heading():
    title = Block([line(100, "Getting Tax Forms", bold=True)])
    body = Block([line(112, "The IRS publishes forms and publications every year.")])
    assert heading([title, body]) == (10.0, True)


def test_a_block_ending_in_a_hyphenated_split_is_not_a_heading():
    lead = Block([line(100, "Standard deduc-", bold=True)])
    rest = Block([line(112, "tion amounts for 2025", bold=False)])
    assert heading([lead, rest]) is None


def test_a_bullet_line_is_never_a_heading():
    # p17 p94: "• Schedule 1, Additional Income ..." at 10.5 pt, italic
    bullet = Block([line(100, "• Schedule 1, Additional Income and Adjustments to Income;",
                         size=10.5)])
    assert heading([bullet]) is None


def test_index_entries_bold_and_smaller_than_body_are_not_headings():
    # p17 p138: "Passive activity:" and "Payment of estimated tax 43" at 7.5 pt in an index
    body = Block([line(100, "A paragraph of ordinary body text, at the usual size.")])
    colon = Block([line(120, "Passive activity:", size=7.5, bold=True)])
    refs = Block([line(140, "Payment of estimated tax 43", size=7.5, bold=True)])
    assert heading([body, colon, refs], index=1) is None
    assert heading([body, colon, refs], index=2) is None


def test_bold_label_ending_in_a_colon_is_not_a_heading():
    label = Block([line(100, "Payments you receive will be subject to backup withholding if:",
                        bold=True)])
    assert heading([label]) is None


def test_single_characters_and_symbols_are_never_headings():
    # naca p2 and p6 ("w", "u", "V") and p17's index letters ("C", "D")
    for text in ("w", "u", "V", "C", "•", "–"):
        block = Block([line(100, text, size=14.0, bold=True)])
        assert heading([block]) is None, text


def test_a_lone_roman_numeral_is_never_a_heading():
    # budget-appendix p5: the folio "i" became an h4
    for text in ("i", "ii", "iv.", "IX"):
        block = Block([line(100, text, size=14.0, bold=True)])
        assert heading([block]) is None, text


def test_roman_letters_inside_words_are_still_headings():
    # Words that happen to be spelled with roman letters are not numerals.
    for text in ("Civil Procedure", "Mild", "Dim"):
        block = Block([line(100, text, size=14.0, bold=True)])
        assert heading([block]) == (14.0, True), text


def test_a_style_gets_the_same_level_in_a_small_and_a_large_directory():
    # pima (12 plan-name headings) and maricopa (96) have the same styles in the same order.
    # Their provider names must get the same level, whatever the size of the directory.
    from collections import Counter

    from reflow.analyze.layout import heading_levels
    pima = Counter({(18.0, True): 12, (14.0, True): 250, (12.0, True): 313,
                    (11.0, False): 4827})
    maricopa = Counter({(18.0, True): 96, (14.0, True): 689, (12.0, True): 1451,
                        (11.0, False): 25531})
    small, large = heading_levels(pima), heading_levels(maricopa)
    assert small[(11.0, False)] == large[(11.0, False)]
    assert small[(14.0, True)] == large[(14.0, True)]
    assert small[(12.0, True)] == large[(12.0, True)]


def test_a_capitalised_section_title_slightly_below_body_size_is_a_heading():
    # naca p4: "TECHNICAL COMMITTEES" is set at 9.8 pt under 10.3 pt body text
    title = Block([line(100, "TECHNICAL COMMITTEES", size=9.8, bold=True)])
    body = Block([line(120, "A paragraph of ordinary body text, at the usual size.", size=10.3)])
    assert heading([title, body], body=10.3) == (9.8, True)


def test_a_mixed_case_bold_entry_below_body_size_is_not_a_heading():
    # p17 p138: an index entry set in bold at 7.5 pt under 8 pt body text
    entry = Block([line(100, "Privacy Act and Paperwork", size=7.5, bold=True)])
    body = Block([line(120, "A paragraph of ordinary body text, at the usual size.", size=8.0)])
    assert heading([entry, body], body=8.0) is None
