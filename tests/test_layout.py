
import pytest
from conftest import make_scan_pdf, make_text_pdf

from reflow.analyze.blocks import Block, join_lines, join_wrapped, visual_lines
from reflow.analyze.layout import analyze
from reflow.extract.lines import SOFT_HYPHEN
from reflow.extract.pages import PageContent, extract_pages
from reflow.model import Node, Role


def layout(tmp_path, pages):
    return analyze(list(extract_pages(make_text_pdf(tmp_path / "t.pdf", pages))))


def publish_title(nodes, meta=None):
    """The title as the pipeline publishes it: chosen by analyze.title, its heading made the H1."""
    from reflow.analyze.evidence import title_apply
    from reflow.analyze.title import choose_title
    choice = choose_title(nodes, meta, None, "doc")
    title_apply(nodes, choice)
    return choice.text


def content(nodes):
    return [(n.role, n.text) for n in nodes if n.role != Role.ARTIFACT]


def body(top, text):
    return (72, top, 10, text)


def test_arabic_fragments_on_one_row_read_right_to_left():
    block = Block([
        _span(421.03, 500.36, 93.96, "ّض للخطر؟", size=24.2),
        _span(493.92, 577.74, 93.96, "هل أنت معر", size=24.2),
    ])
    assert block.text == "هل أنت معرض للخطر؟"


def test_rtl_line_end_hyphens_do_not_join_words():
    assert join_lines(["هل أنت-", "معرض للخطر؟"]) == "هل أنت- معرض للخطر؟"
    assert join_lines(["هل أنت" + SOFT_HYPHEN, "معرض للخطر؟"]) == "هل أنت معرض للخطر؟"
    assert join_lines(["label-", "نص عربي"]) == "label- نص عربي"
    assert join_wrapped("user@example.", "نص عربي") == "user@example. نص عربي"
    assert join_wrapped("هذا مثال على رابط في السطر www.example-", "test.com") == (
        "هذا مثال على رابط في السطر www.example- test.com")
    assert join_lines(["هذا مثال على رابط في السطر www.example.", "com"]) == (
        "هذا مثال على رابط في السطر www.example.com")
    assert visual_lines(["هل أنت" + SOFT_HYPHEN, "معرض للخطر؟"]) == [
        "هل أنت", "معرض للخطر؟"]


def test_line_end_hyphen_joins_a_split_word_only_before_lowercase():
    assert join_lines(["residual learn" + SOFT_HYPHEN, "ing works"]) == "residual learning works"
    assert join_lines(["one", " two "]) == "one two"
    assert join_lines(["your tax both ways on sep" + SOFT_HYPHEN, "arate returns"]) == (
        "your tax both ways on separate returns")
    assert join_lines(["the de-", "pendent care"]) == "the dependent care"
    assert join_lines(["the bottleneck for ResNet" + SOFT_HYPHEN, "34. Right"]) == (
        "the bottleneck for ResNet-34. Right")
    assert join_lines(["a well" + SOFT_HYPHEN, "Known rule"]) == "a well-Known rule"
    assert join_lines(["a well" + SOFT_HYPHEN, "(see below)"]) == "a well- (see below)"
    assert join_lines(["Visit www.arizona" + SOFT_HYPHEN, "urology.com today"]) == (
        "Visit www.arizona-urology.com today")


def test_headings_paragraphs_and_levels(tmp_path):
    pages = [[
        (72, 60, 20, "Annual Report", "B"),
        (72, 100, 14, "Overview", "B"),
        body(125, "The council met twelve times this year and"),
        body(137, "approved the budget."),
        body(160, "Turnout at public hearings doubled."),
        (72, 190, 10, "Next steps", "B"),
        body(210, "Staff will publish the plan in March."),
    ]]
    nodes = layout(tmp_path, pages)
    assert publish_title(nodes) == "Annual Report"
    assert content(nodes) == [
        (Role.H1, "Annual Report"),
        (Role.H2, "Overview"),
        (Role.P, "The council met twelve times this year and approved the budget."),
        (Role.P, "Turnout at public hearings doubled."),
        (Role.H3, "Next steps"),
        (Role.P, "Staff will publish the plan in March."),
    ]


def test_heading_levels_never_skip(tmp_path):
    nodes = layout(tmp_path, [[
        (72, 60, 24, "Title", "B"),
        (72, 100, 12, "Small heading straight after the title", "B"),
        body(125, "Text."),
    ]])
    publish_title(nodes)
    assert [n.role for n in nodes if n.role.startswith("h")] == [Role.H1, Role.H2]


def test_centered_capital_heading_lines_with_open_leading_stay_together(tmp_path):
    nodes = layout(tmp_path, [[
        (154, 100, 9, "TITLE II. COMMENCING AN ACTION; SERVICE OF PROCESS,", "B"),
        (211, 111, 9, "PLEADINGS, MOTIONS, AND ORDERS", "B"),
    ]])
    headings = [n for n in nodes if n.role.startswith("h")]
    assert len(headings) == 1
    assert headings[0].text == (
        "TITLE II. COMMENCING AN ACTION; SERVICE OF PROCESS, PLEADINGS, MOTIONS, AND ORDERS")


def test_a_capital_bullet_line_is_not_joined_to_the_capital_line_above(tmp_path):
    nodes = layout(tmp_path, [[
        body(100, "Reviews"),
        (90, 120, 9, "ORR"),
        (90, 131, 9, "\u2022 FRR"),
        (90, 142, 9, "\u2022 SAR"),
    ]])
    assert [i.text for i in _li_nodes(nodes)] == ["FRR", "SAR"]


def test_metadata_title_leaves_content_headings_below_h1(tmp_path):
    nodes = layout(tmp_path, [[(72, 60, 24, "Cover text", "B"), body(100, "Text.")]])
    assert publish_title(nodes, "Annual Report 2025") == "Annual Report 2025"
    assert [n.role for n in nodes if n.role.startswith("h")] == [Role.H2]


def test_one_off_huge_text_does_not_push_headings_down(tmp_path):
    pages = [[(72, 200, 90, "Welcome", "B")]] + [
        [(72, 100 + 120 * j, 14, f"Section {i}.{j}", "B"), body(130 + 120 * j, "Text."),
         (72, 160 + 120 * j, 11, f"Item {i}.{j}", "B"), body(180 + 120 * j, "More text.")]
        for i in range(6) for j in range(4)]
    nodes = layout(tmp_path, pages)
    roles = {n.text: n.role for n in nodes if n.role.startswith("h")}
    assert roles["Welcome"] == Role.H2  # rare style: nearest frequent level
    assert roles["Section 0.0"] == Role.H2 and roles["Item 0.0"] == Role.H3


def test_two_columns_read_left_then_right(tmp_path):
    left = [(72, 100 + 14 * i, 10, f"left line {i} of the first column") for i in range(8)]
    right = [(320, 100 + 14 * i, 10, f"right line {i} of the second column") for i in range(8)]
    nodes = layout(tmp_path, [left + right])
    text = " ".join(n.text for n in nodes if n.role == Role.P)
    assert text.index("left line 7") < text.index("right line 0")


def test_page_numbers_and_running_headers_are_artifacts(tmp_path):
    pages = [[(72, 30, 9, "City of Example - Budget 2025"),
              body(100, f"Content of page {n}."),
              (300, 760, 9, str(n))] for n in range(1, 6)]
    nodes = layout(tmp_path, pages)
    artifacts = [n.text for n in nodes if n.role == Role.ARTIFACT]
    assert artifacts.count("City of Example - Budget 2025") == 5
    assert {"1", "2", "3", "4", "5"} <= set(artifacts)
    assert [n.text for n in nodes if n.role == Role.P] == [f"Content of page {n}." for n in range(1, 6)]


def test_lists(tmp_path):
    nodes = layout(tmp_path, [[
        body(100, "Bring the following:"),
        body(120, "• Photo ID"),
        body(134, "• Proof of address"),
        body(160, "1. Fill in the form"),
        body(174, "2. Sign it"),
    ]])
    lists = [n for n in nodes if n.role == Role.LIST]
    assert [l.attrs["ordered"] for l in lists] == [False, True]
    assert [c.text for c in lists[0].children] == ["Photo ID", "Proof of address"]
    assert [c.attrs["marker"] for c in lists[1].children] == ["1.", "2."]


def test_no_mapped_pua_bullet_survives_in_the_text():
    nodes = analyze([PageContent(1, 612, 792, images=[], lines=[
        _line(72, 100, "Tasks include  planning  review"),
        _line(72, 114, "Unmapped  glyph stays put"),
    ])])
    texts = _texts(nodes)
    assert not any("" in t for t in texts)
    assert any("planning • review" in t for t in texts)
    assert any("Unmapped  glyph stays put" in t for t in texts)


def _texts(nodes):
    out = []
    for n in nodes:
        out += [n.text] if n.text else []
        out += _texts(n.children)
    return out


def test_phone_area_codes_are_not_list_markers(tmp_path):
    nodes = layout(tmp_path, [[body(100, "(520) 887-0095 Website: www.example.com")]])
    assert content(nodes) == [(Role.P, "(520) 887-0095 Website: www.example.com")]


def test_initials_are_not_list_markers(tmp_path):
    nodes = layout(tmp_path, [[
        body(100, "R. M. HAZEN, Director of Engineering"),
        body(112, "E. H. CHAMBERLIN, Executive Officer"),
        body(124, "Ordinary paragraph text follows the names."),
    ]])
    assert not [n for n in nodes if n.role == Role.LI]
    assert "E. H. CHAMBERLIN" in nodes[1].text


def test_letters_in_sequence_make_a_list(tmp_path):
    nodes = layout(tmp_path, [[
        body(100, "a. You can claim it"),
        body(112, "b. You must include it"),
    ]])
    lists = [n for n in nodes if n.role == Role.LIST]
    assert [c.attrs["marker"] for c in lists[0].children] == ["a.", "b."]


def test_section_numbers_in_separate_blocks_are_not_a_list(tmp_path):
    nodes = layout(tmp_path, [[
        body(100, "1. UNITS"),
        body(120, "Some prose describing the units at some length here."),
        body(140, "Further prose about the units, a paragraph of its own."),
        body(200, "2. SYMBOLS"),
        body(220, "More prose describing the symbols at some length."),
    ]])
    assert not [n for n in nodes if n.role == Role.LI]
    assert [n.text for n in nodes if n.role == Role.P][0] == "1. UNITS"


def test_wrapped_lines_of_a_list_item_stay_in_the_item(tmp_path):
    nodes = layout(tmp_path, [[
        (60, 100, 10, "1. Your tax rate is generally higher than on a"),
        (72, 112, 10, "joint return."),
        (60, 124, 10, "2. Your exemption amount is half that allowed"),
        (72, 136, 10, "on a joint return."),
    ]])
    lists = [n for n in nodes if n.role == Role.LIST]
    assert [n.role for n in nodes] == [Role.LIST]
    assert [c.text for c in lists[0].children] == [
        "Your tax rate is generally higher than on a joint return.",
        "Your exemption amount is half that allowed on a joint return."]


def test_a_line_at_the_marker_ends_the_list(tmp_path):
    nodes = layout(tmp_path, [[
        (60, 100, 10, "1. Certification instructions. You must cross out"),
        (72, 112, 10, "item 2 above."),
        (60, 124, 10, "Braille-Ready File (BRF). Go to the IRS site for more."),
    ]])
    assert [n.role for n in nodes] == [Role.LIST, Role.P]
    assert [c.text for c in nodes[0].children] == [
        "Certification instructions. You must cross out item 2 above."]
    assert nodes[1].text.startswith("Braille-Ready File (BRF).")


def test_an_indented_paragraph_after_a_bullet_item_is_not_part_of_it(tmp_path):
    nodes = layout(tmp_path, [[
        (60, 100, 10, "• First bullet that wraps"),
        (72, 112, 10, "onto a second line."),
        (60, 124, 10, "• Second bullet."),
        (66, 140, 10, "An indented paragraph after the list."),
        (60, 152, 10, "Its wrapped line returns to the margin."),
    ]])
    lists = [n for n in nodes if n.role == Role.LIST]
    assert [c.text for c in lists[0].children] == [
        "First bullet that wraps onto a second line.", "Second bullet."]
    assert [n.text for n in nodes if n.role == Role.P] == [
        "An indented paragraph after the list. Its wrapped line returns to the margin."]


def test_number_finishing_a_hyphenated_word_is_not_a_marker(tmp_path):
    nodes = layout(tmp_path, [[
        body(100, "The bottleneck block is shown for ResNet-"),
        body(112, "34. Right: a bottleneck block for ResNet-50."),
    ]])
    assert [n.role for n in nodes] == [Role.P]
    assert "34. Right" in nodes[0].text


def test_worksheet_line_numbers_are_list_items_not_headings(tmp_path):
    # A worksheet: bold line numbers down the margin, text beside each, and an amount on the right.
    nodes = layout(tmp_path, [[
        (45, 100, 9, "1", "B"), (64, 100, 9, "Deductions for qualified tips and loan interest."),
        (64, 112, 9, "a Qualified tips. If your income is low, enter"),
        (480, 112, 9, "1a $"),
        (45, 130, 9, "2", "B"), (64, 130, 9, "Add lines 1a and 1b. Enter the result here"),
        (480, 130, 9, "2 $"),
        (45, 150, 9, "3", "B"), (64, 150, 9, "Seniors age 65 or older. Enter the amount here"),
        (45, 170, 9, "4", "B"), (64, 170, 9, "Add lines 2 and 3. Enter the result here"),
        (480, 170, 9, "4 $"),
    ]])
    assert [n.role for n in nodes] == [Role.LIST]
    items = nodes[0].children
    assert [c.attrs["marker"] for c in items] == ["1", "2", "3", "4"]
    assert nodes[0].attrs["ordered"] is True
    assert items[0].text.startswith("Deductions for qualified tips") and "1a $" in items[0].text
    assert items[1].text == "Add lines 1a and 1b. Enter the result here 2 $"


def test_a_table_column_of_numbers_is_not_a_worksheet(tmp_path):
    # Rows of a table: a label, then a middle column of 1, 2, 3 with another cell well to its right.
    nodes = layout(tmp_path, [[
        (64, 100, 9, "Collected obligations for the year"), (200, 100, 9, "1"), (260, 100, 9, "7"),
        (64, 120, 9, "Uncollected balance brought forward"), (200, 120, 9, "2"), (260, 120, 9, "8"),
        (64, 140, 9, "Net budget authority for the year"), (200, 140, 9, "3"), (260, 140, 9, "9"),
    ]])
    assert not any(n.role == Role.LIST for n in nodes)


def test_continued_context_at_page_start_becomes_one_breadcrumb(tmp_path):
    nodes = layout(tmp_path, [[
        (72, 100, 14, "NON-PHYSICIANS (continued)", "B"),
        (72, 130, 14, "FAMILY NURSE", "B"),
        (72, 146, 14, "PRACTITIONER", "B"),
        (90, 162, 14, "(continued)", "B"),
        (72, 190, 12, "Gilbert (continued)", "B"),
        (72, 220, 10, "Hobbs, Michael T, FNP (M)", "B"),
        body(232, "6343 S Higley Rd"),
        body(244, "Gilbert, AZ 85298"),
        body(256, "Website: www.nextcare.com"),
        (72, 400, 12, "Mesa (continued)", "B"),
        (72, 430, 10, "Smith, Ann, FNP (F)", "B"),
    ]])
    nodes = [n for n in nodes if n.role != Role.ARTIFACT]
    assert nodes[0].text == ("Continued: Non-Physicians › Family Nurse Practitioner › "
                             "Gilbert")
    assert nodes[0].attrs["context"] is True
    assert nodes[0].attrs["trail"] == ["Non-Physicians", "Family Nurse Practitioner",
                                       "Gilbert"]
    assert nodes[1].role.startswith("h")
    later = [n for n in nodes[1:] if n.attrs.get("context")]
    assert [n.text for n in later] == ["Continued: Mesa"]


def test_tables_replace_their_text_and_take_their_caption(tmp_path):
    from reflow.extract.tables.cells import TableData
    pages = list(extract_pages(make_text_pdf(tmp_path / "t.pdf", [[
        body(80, "Table 1. Revenue by year."),
        body(100, "Year"), (200, 100, 10, "Revenue"),
        body(114, "2024"), (200, 114, 10, "$10"),
        body(150, "After the table."),
    ]])))
    table = TableData(1, (60, 95, 300, 130), [["Year", "Revenue"], ["2024", "$10"], ["Total", None]])
    nodes = analyze(pages, {1: [table]})
    assert [n.role for n in nodes if n.role != Role.ARTIFACT] == [Role.TABLE, Role.P]
    t = nodes[0]
    assert t.children[0].role == Role.CAPTION and t.children[0].text == "Table 1. Revenue by year."
    header, row, total = t.children[1:]
    assert [c.role for c in header.children] == [Role.TH, Role.TH]
    assert [c.text for c in row.children] == ["2024", "$10"]
    assert total.children[0].attrs["colspan"] == 2


def _line(x0, top, text, size=10.0):
    from reflow.extract.lines import Line
    return Line(1, (x0, top, x0 + 6 * len(text), top + size * 1.2), text, size, False, False, "Helvetica")


# --- icon legends ----------------------------------------------------------------------

OK, NO = "ok-key", "no-key"


def _icon(key, x0, top, side=11.0):
    from reflow.extract.images import Icon
    return Icon((x0, top, x0 + side, top + side), key)


def _directory_page(number, providers, legend=True):
    """A directory page: bold provider names, each followed by an icon on its right and
    an address below, and a footer legend "[ok] Accepting New Patients [no] Not ..."."""
    from reflow.extract.lines import Line
    from reflow.extract.pages import PageContent
    lines, icons = [], []
    for i, (name, key) in enumerate(providers):
        top = 100 + 60 * i
        lines.append(Line(number, (40, top, 40 + 6 * len(name), top + 12), name, 11, True,
                          False, "Helvetica"))
        lines.append(Line(number, (40, top + 13, 160, top + 25), "6343 S Higley Rd", 11,
                          False, False, "Helvetica"))
        icons.append(_icon(key, 40 + 6 * len(name) + 1, top))
    if legend:
        lines.append(Line(number, (166, 744, 283, 756), "Accepting New Patients", 11, False,
                          False, "Helvetica"))
        lines.append(Line(number, (311, 744, 447, 756), "Not Accepting New Patients", 11,
                          False, False, "Helvetica"))
        icons += [_icon(OK, 152, 744), _icon(NO, 297, 744)]
    return PageContent(number, 612, 792, lines, images=[i.bbox for i in icons], icons=icons)


def _directory():
    return [_directory_page(1, [("Hasley, Patricia, ANP (F)", OK), ("Dyer, Kim, FNP (F)", NO)]),
            _directory_page(2, [("Hobbs, Michael T, FNP (M)", OK)]),
            _directory_page(3, [("Ibe, Geoff R, FNP (M)", NO), ("Huston, Amy, FNP (F)", OK)])]


def test_legend_icons_mark_the_text_beside_them():
    nodes = analyze(_directory())
    status = {n.text: n.attrs.get("status") for n in nodes
              if n.role != Role.ARTIFACT and "Higley" not in n.text}
    assert status == {
        "Hasley, Patricia, ANP (F)": "Accepting New Patients",
        "Dyer, Kim, FNP (F)": "Not Accepting New Patients",
        "Hobbs, Michael T, FNP (M)": "Accepting New Patients",
        "Ibe, Geoff R, FNP (M)": "Not Accepting New Patients",
        "Huston, Amy, FNP (F)": "Accepting New Patients",
    }
    # Each provider carries the meaning, so the legend needn't repeat on every page.
    legend = [n for n in nodes if "Accepting New Patients" in (n.text or "")]
    assert len(legend) == 6 and all(n.role == Role.ARTIFACT for n in legend)
    assert not any(n.role == Role.FIGURE for n in nodes)  # icons are never figures


def test_section_title_repeated_on_some_of_its_pages_is_content(tmp_path):
    # An 18pt section title on every third page of a 60-page document: 10 copies, under a
    # quarter of the pages and under half of its 28-page span. A count alone does not make
    # running text, so each copy stays and the first is the section's heading.
    pages = [[body(100, f"Listing {n}.")] for n in range(60)]
    for n in range(10, 40, 3):
        pages[n].insert(0, (72, 25, 18, "Hospitals and Laboratories", "B"))
    nodes = layout(tmp_path, pages)
    titles = [n for n in nodes if n.text == "Hospitals and Laboratories"]
    assert [n.role == Role.ARTIFACT for n in titles] == [False] * 10
    assert titles[0].page == 11 and titles[0].role.startswith("h")


def test_names_in_separate_columns_are_still_headings(tmp_path):
    # Bold provider names that line up across the columns of a directory page.
    cols = (40, 220, 400)
    items = []
    for i, name in enumerate(["Teekamdas, Roma, MD", "Tontsch, Chandra, MD", "Vanood, Sophia, MD"]):
        x = cols[i]
        items += [(x, 100, 11, name, "B"), (x, 114, 11, "4530 E Muirwood Dr"),
                  (x, 127, 11, "Phoenix, AZ 85048")]
    for row in range(4):  # enough lines per column for a clean column split
        items += [(x, 160 + 13 * row, 11, f"Language: English {row}") for x in cols]
    nodes = layout(tmp_path, [items])
    headings = [n.text for n in nodes if n.role.startswith("h")]
    assert headings == ["Teekamdas, Roma, MD", "Tontsch, Chandra, MD", "Vanood, Sophia, MD"]


@pytest.mark.parametrize("number", [3, 88, 118])
def test_a_bold_numbered_question_is_a_heading_though_it_ends_with_a_period(tmp_path, number):
    # The USCIS civics test prints 128 of them, each over its answers.
    question = f"{number}. Name one example of an American innovation."
    nodes = layout(tmp_path, [[body(80, "Answers are listed under each question of the test."),
                               (72, 130, 10, question, "B"), body(150, "Light bulb"), body(165, "Skyscrapers")]])
    assert [n.text for n in nodes if n.role.startswith("h")] == [question]


def test_addresses_at_the_top_of_columns_are_not_running_headers(tmp_path):
    # Different addresses with the same shape at the top margin on many pages.
    pages = [[(72, 40, 10, f"{4100 + n} N {100 + n}th Ave, Ste {n}"), body(120, "Listing.")]
             for n in range(15)]
    nodes = layout(tmp_path, pages)
    assert not any(n.role == Role.ARTIFACT and "Ave" in (n.text or "") for n in nodes)


def test_a_sentence_that_mentions_a_table_or_figure_is_not_a_caption(tmp_path):
    nodes = layout(tmp_path, [[
        body(100, "Table 3 shows that all three options are better than the plain one."),
        body(130, "Fig. 6 (middle) shows the behaviors of the deeper networks."),
        body(160, "Table 4. Error rates of the single-model results."),
        body(190, "Table 6-1. Rules for the sale of property."),
    ]])
    assert [n.role for n in nodes] == [Role.P, Role.P, Role.CAPTION, Role.CAPTION]


def test_the_title_of_an_equation_is_its_caption_though_it_is_set_as_a_heading(tmp_path):
    # The EPA inventory titles 92 formulas so, at 12 pt over 10 pt text.
    nodes = layout(tmp_path, [[body(100, "The method of the guidelines is used for every mine in the country."),
                               (72, 130, 12, "Equation 3-1: Estimating Fugitive Emissions", "B"),
                               body(160, "Total = emissions from drained and vented mines"),
                               body(190, "Equation 3 gives the total of the emissions of every mine.")]])
    assert [n.role for n in nodes] == [Role.P, Role.CAPTION, Role.P, Role.P]


def test_the_figures_of_small_tables_do_not_set_the_body_size(tmp_path):
    # Census P60-273: tables of 7 pt figures hold more characters than the 9 pt prose, which must
    # not read as headings. Prose set smaller than a page's figures (a calendar's days) does not
    # lower the size either.
    from reflow.analyze.headings import body_size
    prose = [body(100 + 14 * i, "The median income of households did not change by a significant amount.") for i in range(6)]
    small = [(72, 250 + 9 * i, 7, "12,345 67,890 23,456 78,901 34,567 89,012 45,678 90,123 56,789 01,234 67,890 12,345")
             for i in range(40)]
    large = [(72, 250 + 18 * i, 14, "1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20") for i in range(25)]
    for name, figures, size in (("small", small, 10), ("large", large, 14)):
        pdf = make_text_pdf(tmp_path / f"{name}.pdf", [[*prose, *figures]])
        assert body_size(list(extract_pages(pdf))) == size


def test_join_wrapped_rejoins_urls_and_emails_and_leaves_prose_spaced():
    assert join_wrapped("www.example.", "com") == "www.example.com"
    assert join_wrapped("www.banner.", "health.com") == "www.banner.health.com"
    assert join_wrapped("https://example.com/", "path/to/resource") == "https://example.com/path/to/resource"
    assert join_wrapped("www.", "arizona-urology.com") == "www.arizona-urology.com"
    assert join_wrapped("user@example.", "com") == "user@example.com"
    for first, second in [("Dr.", "Smith"), ("Ste.", "100"), ("e.g.", "this"), ("U.S.", "government"),
                          ("www.example.", "Com"), ("http://example.", "Org")]:
        assert join_wrapped(first, second) == f"{first} {second}"   # not a URL run-on
    assert join_wrapped("", "test") == "test"
    assert join_wrapped("test", "") == "test"
    assert join_wrapped("", "") == ""
    assert join_lines(["Visit www.banner.", "health.com or Dr.", "Smith"]) == (
        "Visit www.banner.health.com or Dr. Smith")


def test_address_blocks_keep_their_lines(tmp_path):
    nodes = layout(tmp_path, [[
        (72, 100, 10, "Ibe, Geoff R, FNP (M)", "B"),
        body(112, "3126 S Higley Rd, Ste 109"),
        body(124, "Gilbert, AZ 85295"),
        body(136, "(480) 827-5780"),
        body(148, "Website: www.bannerhealth."),
        body(160, "com"),
        body(172, "Languages: English, Spanish"),
    ]])
    address = [n for n in nodes if n.role == Role.P][0]
    assert address.attrs["lines"] == ["3126 S Higley Rd, Ste 109", "Gilbert, AZ 85295",
                                      "(480) 827-5780", "Website: www.bannerhealth.com",
                                      "Languages: English, Spanish"]
    assert address.text == " ".join(address.attrs["lines"])


# --- reading order: gutters ---------------------------------------------------------------

def _span(x0, x1, top, text, size=10.0):
    from reflow.extract.lines import Line
    return Line(1, (x0, top, x1, top + size * 1.2), text, size, False, False, "Helvetica")


def _order(lines):
    from reflow.analyze.columns import xy_cut
    ordered, _ = xy_cut(lines, 10.0 * 1.2)
    return [l.text for l in ordered]


def test_narrow_gutter_separates_two_columns():
    # A 6 pt gutter at 10 pt type (0.6 em): narrower than 8 pt, so the text on both sides must
    # be prose for it to count as a gutter.
    left = [_span(40, 190, 100 + 12 * i, f"left column line {i} of prose") for i in range(6)]
    right = [_span(196, 340, 100 + 12 * i, f"right column line {i} of prose") for i in range(6)]
    assert _order(left + right) == ([f"left column line {i} of prose" for i in range(6)]
                                    + [f"right column line {i} of prose" for i in range(6)])


def test_heading_across_the_gutter_splits_the_columns():
    # Two columns; a heading across both sits between their third and fourth lines.
    tops = [100 + 12 * i for i in range(3)] + [136 + 12 * i for i in range(4)]
    left = [_span(40, 290, t, f"left column line {i} of prose") for i, t in enumerate(tops)]
    right = [_span(306, 540, t, f"right column line {i} of prose") for i, t in enumerate(tops)]
    heading = _span(40, 540, 128, "Full width heading")
    assert _order(left + right + [heading]) == (
        [f"left column line {i} of prose" for i in range(3)]
        + [f"right column line {i} of prose" for i in range(3)] + ["Full width heading"]
        + [f"left column line {i} of prose" for i in range(3, 7)]
        + [f"right column line {i} of prose" for i in range(3, 7)])


def test_a_banner_wrapped_over_two_lines_is_one_breadcrumb(tmp_path):
    # maricopa p2258: the banner "PSYCHIATRIC NURSE / PRACTITIONER (continued)" wraps onto two
    # lines, and "Phoenix (continued)" is a second banner under it.
    nodes = layout(tmp_path, [[
        (72, 100, 14, "PSYCHIATRIC NURSE", "B"),
        (72, 116, 14, "PRACTITIONER (continued)", "B"),
        (72, 140, 12, "Phoenix (continued)", "B"),
        (72, 170, 10, "Smith, Ann, FNP (F)", "B"),
        body(182, "1 Main St, Phoenix, AZ 85004. Office hours are Monday through Friday."),
        body(194, "Accepting new patients under most plans, including the Blue plans."),
    ]])
    nodes = [n for n in nodes if n.role != Role.ARTIFACT]
    assert nodes[0].text == "Continued: Psychiatric Nurse Practitioner › Phoenix"
    assert nodes[0].attrs["trail"] == ["Psychiatric Nurse Practitioner", "Phoenix"]
    assert nodes[1].role.startswith("h") and nodes[1].text == "Smith, Ann, FNP (F)"


def test_a_title_across_a_form_header_stays_one_unit_beside_the_columns():
    # A form header: a column of small labels on the left, a box on the right, and a two-line
    # title in the middle, set larger. The title reads as one unit, never woven into the labels.
    labels = [_span(40, 150, 34 + 12 * i, f"label {i}", 8) for i in range(5)]
    box = [_span(470, 560, 40 + 12 * i, f"box line {i}", 8) for i in range(4)]
    title = [_span(200, 440, 36, "Request for Taxpayer", 14),
             _span(180, 460, 54, "Identification Number", 14)]
    left = [_span(40, 290, 110 + 12 * i, f"left column line {i} of prose", 8) for i in range(6)]
    right = [_span(306, 560, 110 + 12 * i, f"right column line {i} of prose", 8) for i in range(6)]
    text = _order(labels + box + title + left + right)
    at = text.index("Request for Taxpayer")
    assert text[at + 1] == "Identification Number"
    assert not any(t.startswith(("label", "box line")) for t in text[at:at + 2])
    assert text.index("left column line 0 of prose") > at + 1
    assert sorted(text) == sorted(t.text for t in labels + box + title + left + right)


def test_a_hyphen_at_a_line_end_does_not_join_the_line_of_another_column():
    # "afford-" ends a line of the left column; the next line in reading order is in the right
    # column. The word is not rejoined across the columns.
    from reflow.analyze.breaks import make_blocks
    left = _span(40, 290, 100, "help make afford-", 10)
    right = _span(306, 540, 100, "rural homes for people", 10)
    blocks = make_blocks([left, right])
    assert [[l.text for l in b.lines] for b in blocks] == [["help make afford-"],
                                                          ["rural homes for people"]]


# --- form rows and rotated margin text -----------------------------------------------------


def _page(number, lines):
    from reflow.extract.pages import PageContent
    return PageContent(number, 612.0, 792.0, lines, images=[], drawings=[])


def _rotated(number, x0, top, text):
    from reflow.extract.lines import Line
    return Line(number, (x0, top, x0 + 9.0, top + 9.0 * len(text) * 0.5), text, 8.0, False,
                False, "Helvetica", rotated=True, turn=1)


def test_rotated_side_tab_repeated_on_every_page_is_furniture():
    from reflow.analyze.artifacts import artifact_reasons
    pages = [_page(n, [_rotated(n, 20, 300, "Pima County"), _span(72, 100, 100, f"body {n}")])
             for n in range(1, 5)]
    tabs = [l for p in pages for l in p.lines if l.rotated]
    reasons = artifact_reasons(pages)
    assert [reasons[id(l)] for l in tabs] == ["rotated text (margin stamp)"] * 4


def test_rotated_instruction_on_one_page_is_content_read_in_its_place():
    from reflow.analyze.artifacts import artifact_reasons
    from reflow.analyze.layout import analyze
    stamp = _rotated(1, 34, 154, "Print or type. See Specific Instructions on page 3.")
    page = _page(1, [_span(72, 300, 100, "1 Name of entity"), stamp,
                     _span(72, 300, 200, "3a Check the appropriate box")])
    assert id(stamp) not in artifact_reasons([page])
    text = [n.text for n in analyze([page]) if n.role != Role.ARTIFACT]
    instruction = text.index("Print or type. See Specific Instructions on page 3.")
    assert text.index("1 Name of entity") < instruction < text.index("3a Check the appropriate box")


def test_a_block_of_rotated_rows_repeating_on_every_page_is_content():
    # A sideways table printed the same way on several pages: its rows are a block, not a stamp,
    # so none is dropped, and the rows read in their turned order (here, left to right).
    from reflow.analyze.artifacts import artifact_reasons
    from reflow.analyze.layout import analyze
    pages = []
    for n in range(1, 5):
        rows = [_rotated(n, 100 + 12 * i, 150, f"row {i} of the table") for i in range(8)]
        pages.append(_page(n, rows))
    assert artifact_reasons(pages) == {}
    text = " ".join(x.text for x in analyze(pages[:1]) if x.role != Role.ARTIFACT)
    assert text == " ".join(f"row {i} of the table" for i in range(8))


def test_a_running_footer_turned_on_landscape_pages_is_still_furniture():
    # census: 10 portrait pages print the footer at the same height; 3 landscape pages, read as
    # displayed, carry it sideways mid-way down the edge. Both kinds are page furniture.
    from reflow.analyze.artifacts import artifact_reasons
    footer = "Income and Poverty in the United States: 2020"
    pages = [_page(n, [_span(72, 300, 100, f"body {n}"), _span(400, 560, 746, f"{footer} {n}")])
             for n in range(1, 11)]
    for n in range(11, 14):
        page = _page(n, [_span(72, 300, 100, f"body {n}"), _rotated(n, 760, 336, f"{footer} {n}")])
        page.width, page.height = 792.0, 612.0
        pages.append(page)
    footers = [l for p in pages for l in p.lines if l.text.startswith(footer)]
    reasons = artifact_reasons(pages)
    assert all(id(l) in reasons for l in footers)
    assert all(reasons[id(l)].startswith("running header or footer") for l in footers
               if not l.rotated)


def _index(entries):
    """An index page: (x, top, text) entries at 8 pt, enough of them end in page numbers."""
    return [(x, top, 8, text) for x, top, text in entries]


def test_index_sub_entries_nest_under_their_main_entry(tmp_path):
    # Main entries at x=72, sub-entries indented under them (p17 p138).
    entries = [(72, 100, "Passive activity:"), (84, 110, "Losses 23"),
               (72, 120, "Patents:"), (84, 130, "Royalties 72"), (84, 140, "Infringement 74"),
               (72, 150, "Pass-through entities 102")]
    entries += [(72, 160 + 10 * k, f"Entry number {k} {40 + k}") for k in range(6)]
    nodes = layout(tmp_path, [_index(entries)])
    (index,) = [n for n in nodes if n.role == Role.LIST]
    assert [c.text for c in index.children][:3] == ["Passive activity:", "Patents:",
                                                    "Pass-through entities 102"]
    passive, patents = index.children[0], index.children[1]
    assert [c.text for c in passive.children[0].children] == ["Losses 23"]
    assert [c.text for c in patents.children[0].children] == ["Royalties 72", "Infringement 74"]


def test_a_wrapped_index_entry_is_one_item(tmp_path):
    # p17 p138: "Decedent's unrecovered" / "investment in 14" is one entry at the hanging indent.
    entries = [(72, 100, "Decedent's unrecovered"), (84, 110, "investment in 14"),
               (72, 120, "Benefits from previous"), (84, 130, "employer's plan 80")]
    entries += [(72, 140 + 10 * k, f"Entry number {k} {40 + k}") for k in range(8)]
    nodes = layout(tmp_path, [_index(entries)])
    (index,) = [n for n in nodes if n.role == Role.LIST]
    assert index.children[0].text == "Decedent's unrecovered investment in 14"
    assert index.children[1].text == "Benefits from previous employer's plan 80"


def _long(text: str) -> str:
    """Pads a legal item's first line to the column edge, so the layout sees it fill the line."""
    return text + " " + "word " * max(0, 44 - len(text.split()))


def test_legal_enumerations_nest_by_level(tmp_path):
    # Rule 26(a)(1)(A) and (B): (a) > (1) > (A) > (i), with (B) a sibling of (A) and (i)-(ii)
    # under (A). Each level indents further, and the wrapped lines of (i) return to the margin.
    nodes = layout(tmp_path, [[
        (156, 100, 9, "(a) Required disclosures."),
        (174, 112, 9, "(1) Initial disclosure."),
        (192, 124, 9, _long("(A) In general. Except as exempted a party must provide")),
        (183, 136, 9, "to the other parties the following information:"),
        (210, 148, 9, _long("(i) the name and address of each individual likely to")),
        (201, 160, 9, "have discoverable information, and the subjects of it;"),
        (210, 172, 9, _long("(ii) a copy of all documents and tangible things")),
        (192, 184, 9, _long("(B) Proceedings exempt from initial disclosure. The following")),
        (210, 196, 9, _long("(i) an action for review on an administrative record;")),
    ]])
    (top,) = [n for n in nodes if n.role == Role.LIST]
    (a,) = top.children
    assert a.attrs["marker"] == "(a)" and a.text == "Required disclosures."
    (one,) = [c for c in a.children if c.role == Role.LIST]
    (lvl1,) = one.children
    assert lvl1.attrs["marker"] == "(1)"
    (lst1,) = [c for c in lvl1.children if c.role == Role.LIST]
    assert [c.attrs["marker"] for c in lst1.children] == ["(A)", "(B)"]
    a_item, b_item = lst1.children
    assert a_item.text.endswith("to the other parties the following information:")
    (sub_a,) = [c for c in a_item.children if c.role == Role.LIST]
    assert [c.attrs["marker"] for c in sub_a.children] == ["(i)", "(ii)"]
    assert sub_a.children[0].text.endswith("have discoverable information, and the subjects of it;")
    (sub_b,) = [c for c in b_item.children if c.role == Role.LIST]
    assert [c.attrs["marker"] for c in sub_b.children] == ["(i)"]


def _li_nodes(nodes):
    found = []
    for n in nodes:
        if n.role == Role.LI:
            found.append(n)
        found += _li_nodes(n.children)
    return found


def test_a_legal_run_continues_across_a_page_break(tmp_path):
    # "(a)" ends one page and "(b)" starts the next: one run, so both are list items with
    # their labels kept as markers, not two paragraphs.
    nodes = layout(tmp_path, [
        [(156, 600, 9, _long("(a) Real party in interest. A party must bring the action in"))],
        [(156, 100, 9, _long("(b) Capacity. A party may sue as the representative of others"))],
    ])
    items = _li_nodes(nodes)
    assert [i.attrs["marker"] for i in items] == ["(a)", "(b)"]
    assert items[1].text.startswith("Capacity.")


def test_a_roman_run_is_numerals_and_a_letter_run_is_letters(tmp_path):
    # "(i)" after "(h)" is a letter; "(i)" before "(ii)", and "(v)" after "(iv)", are numerals.
    letters = layout(tmp_path, [[
        body(100, "(g) first letter item here"),
        body(112, "(h) second letter item here"),
        body(124, "(i) third letter item here"),
        body(136, "(j) fourth letter item here"),
    ]])
    (lst,) = [n for n in letters if n.role == Role.LIST]
    assert [c.attrs["marker"] for c in lst.children] == ["(g)", "(h)", "(i)", "(j)"]
    (tmp_path / "r").mkdir()
    romans = layout(tmp_path / "r", [[
        body(100, "(iii) first numeral item here"),
        body(112, "(iv) second numeral item here"),
        body(124, "(v) third numeral item here"),
        body(136, "(vi) fourth numeral item here"),
    ]])
    (lst,) = [n for n in romans if n.role == Role.LIST]
    assert [c.attrs["marker"] for c in lst.children] == ["(iii)", "(iv)", "(v)", "(vi)"]


def test_a_bare_number_continues_the_sentence_above_it(tmp_path):
    # p17 p25: "See chapter 1 of Pub." / "519." is one sentence, not an orphan number.
    nodes = layout(tmp_path, [[
        body(100, "for the entire tax year. See chapter 1 of Pub."),
        body(112, "519."),
    ]])
    assert [n.text for n in nodes] == ["for the entire tax year. See chapter 1 of Pub. 519."]


def test_a_short_last_line_ends_the_paragraph(tmp_path):
    # p17 p25: "...the return." is set short; "Nonresident alien..." starts a new paragraph.
    nodes = layout(tmp_path, [[
        body(100, "This is a long line of body text that runs across the full width of the column here."),
        body(112, "Short last line ends here."),
        body(124, "Nonresident alien starts the next paragraph and runs on."),
    ]])
    assert [n.text for n in nodes] == [
        "This is a long line of body text that runs across the full width of the column here. "
        "Short last line ends here.",
        "Nonresident alien starts the next paragraph and runs on."]


def test_a_title_on_an_index_like_page_stays_a_heading(tmp_path):
    # pima / maricopa: a contents page whose entries end in page numbers still has its title
    # set larger than the entries, and a bold line without a page number is not an entry.
    entries = [(72, 100, 16, "Table of Contents"), (72, 120, 8, "Passive activity: Losses 23")]
    entries += [(72, 130 + 10 * k, 8, f"Entry number {k} {40 + k}") for k in range(12)]
    nodes = layout(tmp_path, [entries])
    assert [n.text for n in nodes if n.role.startswith("h")] == ["Table of Contents"]


def test_a_table_atop_the_right_column_follows_the_left_column():
    # Budget p473: a page heading across both columns, then the left column's text; the right
    # column opens with a schedule continued from the page before. The table belongs after the
    # left column, not between the page heading and the left column's first paragraph.
    from reflow.analyze.placement import attach_tables
    from reflow.extract.tables.cells import TableData
    from reflow.model import Node
    heading = Node(Role.H2, page=1, bbox=(200, 40, 410, 56), text="DEPARTMENT OF HOMELAND SECURITY")
    left = [Node(Role.P, page=1, bbox=(36, 70 + 40 * i, 300, 100 + 40 * i), text=f"Left {i}")
            for i in range(3)]
    right = Node(Role.P, page=1, bbox=(312, 300, 576, 330), text="Right column text")
    table = TableData(1, (312, 70, 576, 280), [["3200", "Obligated balance", "185", "98", "75"]] * 3,
                      method="aligned", header_rows=0)
    nodes = attach_tables([heading, *left, right], [table])
    assert [n.text if n.role != Role.TABLE else "table" for n in nodes] == [
        heading.text, "Left 0", "Left 1", "Left 2", "table", "Right column text"]


def test_a_line_no_table_cell_holds_stays_in_the_text(tmp_path):
    # The text-loss guard: the grid's cells hold "Year" and "Revenue" only; the line
    # "Note: unaudited" lies inside the table's box and in no cell, so it must not vanish.
    from reflow.extract.tables.cells import TableData
    pages = list(extract_pages(make_text_pdf(tmp_path / "t.pdf", [[
        body(100, "Year"), (200, 100, 10, "Revenue"),
        body(114, "2024"), (200, 114, 10, "$10"),
        body(128, "Note: unaudited"),
    ]])))
    grid = [[(60, 95, 190, 110), (190, 95, 300, 110)],
            [(60, 110, 190, 124), (190, 110, 300, 124)]]
    table = TableData(1, (60, 95, 300, 140), [["Year", "Revenue"], ["2024", "$10"]],
                      method="ruled", grid=grid)
    nodes = analyze(pages, {1: [table]})
    kept = [n for n in nodes if n.role == Role.P]
    assert [n.text for n in kept] == ["Note: unaudited"]
    assert "kept in the text" in kept[0].attrs["why"][-1]
    assert nodes[0].role == Role.TABLE
    assert [c.text for tr in nodes[0].children for c in tr.children] == ["Year", "Revenue", "2024", "$10"]


def test_a_wrapped_page_reference_does_not_lead_a_list(tmp_path):
    # SCOTUS p6: "582 U. S. 449," / "462. Moreover, ..." is a citation's page wrapped to the start
    # of a line. The indented "(d)" and "(1)" items below don't make "462." the head of a list.
    nodes = layout(tmp_path, [[
        (72, 100, 10, "See Trinity Lutheran Church v. Comer, 582 U. S. 449,"),
        (72, 112, 10, "462. Moreover, the burden here is of the same character."),
        (90, 128, 10, "(d) Having concluded that the parents are likely to succeed,"),
        (108, 140, 10, "the Court turns to the remaining factors here."),
        (108, 156, 10, "(1) In most circumstances, the government is free to act,"),
        (126, 168, 10, "though not where it burdens the parents' exercise."),
    ]])
    heads = [n.children[0].attrs.get("marker") for n in nodes if n.role == Role.LIST]
    assert "462." not in heads
    assert any(n.role == Role.P and "462. Moreover" in (n.text or "") for n in nodes)


def test_chained_labels_open_the_outer_item_with_the_inner_nested(tmp_path):
    nodes = layout(tmp_path, [[
        body(100, "(a)(1) The first rule applies."),
        body(112, "(2) The second rule applies."),
        body(124, "(b) The third rule applies."),
        body(136, "(c)(1) The fourth rule applies."),
    ]])
    (lst,) = [n for n in nodes if n.role == Role.LIST]
    assert [c.attrs["marker"] for c in lst.children] == ["(a)", "(b)", "(c)"]
    assert lst.children[0].text == ""
    inner = [c for c in lst.children[0].children if c.role == Role.LIST][0]
    assert [(c.attrs["marker"], c.text) for c in inner.children] == [
        ("(1)", "The first rule applies."), ("(2)", "The second rule applies.")]
    assert [c.attrs["marker"] for c in lst.children[2].children[0].children] == ["(1)"]


def test_a_worksheet_answer_stays_with_its_lettered_row(tmp_path):
    nodes = layout(tmp_path, [[
        (72, 100, 10, "A. Enter the total amount from box 5"),
        (84, 112, 10, "of all your forms. ......"),
        (300, 112, 10, "A. $1,500"),
        (72, 130, 10, "Note: A note stops the row."),
        (72, 148, 10, "B. Multiply line A by 50%"),
        (300, 148, 10, "B."),
        (340, 148, 10, "750"),
        (72, 166, 10, "C. Add lines A and B ......"),
        (300, 166, 10, "C. $2,250"),
    ]])
    texts = [n.text for n in nodes if n.role == Role.P]
    assert any("of all your forms. ...... $1,500" in t for t in texts)
    assert any(t.startswith("B. Multiply line A by 50%") and t.endswith("750") for t in texts)
    assert any(t.startswith("C. Add") and t.endswith("$2,250") for t in texts)
    assert "Note: A note stops the row." in texts


# --- month grids ---------------------------------------------------------------------------

def _calendar_page(**kw):
    from calendarpage import _line as cal_line
    from calendarpage import month_lines
    lines = (month_lines(2024, 7, 40, 100, **kw) + month_lines(2024, 8, 270, 100)
             + [cal_line(40, 300, 220, 310, "COLOR KEY: green is a holiday", 9.0)])
    return PageContent(1, 612, 792, images=[], lines=lines)


def _months(nodes):
    return [n for n in nodes if n.role == Role.TABLE]


def test_each_printed_month_is_a_table_with_a_caption_and_every_line_has_one_owner():
    page = _calendar_page()
    nodes = analyze([page])
    months = _months(nodes)
    assert [m.children[0].text for m in months] == ["JULY 2024", "AUGUST 2024"]
    assert all(m.children[0].role == Role.CAPTION for m in months)
    owners = {}
    for m in months:
        for cell in (c for tr in m.children[1:] for c in tr.children if c.text):
            owners.setdefault(cell.text, []).append(m.children[0].text)
    assert owners["01"] == ["JULY 2024", "AUGUST 2024"] and owners["31"] == ["JULY 2024", "AUGUST 2024"]
    flow = [n.text for n in nodes if n.role not in (Role.TABLE,)]
    assert flow == ["COLOR KEY: green is a holiday"]
    # 7 letters + 31 + 7 + 31 days leave the flow once, as cells; the key stays once, as text
    texts = [c.text for m in months for tr in m.children[1:] for c in tr.children if c.text]
    assert len(texts) == 2 * 7 + 31 + 31


HEAVY_PAGE = [(100, "Conditions Affecting the District", True),
              (130, "Management is unaware of any conditions that could"),
              (146, "significantly impact the financial position of the"),
              (162, "District or any other factors that would matter")]


# OCR words read inside a picture of a scanned page move into the figure as its label nodes.
SCAN_BOX = (0.0, 0.0, 612.0, 792.0)
PHOTO_BOX = (100.0, 300.0, 400.0, 500.0)


def _scan_line(bbox, text, ocr=True):
    from reflow.extract.lines import Line
    return Line(1, bbox, text, 10.0, False, False, "GlyphLessFont", ocr=ocr)


def _photo_page(lines, image=SCAN_BOX):
    from reflow.extract.scan import InkRegion, PageScan, ScannedObject
    scan = PageScan("scanned", (ScannedObject(image, "text", (), 0.05),),
                    (InkRegion(PHOTO_BOX, "picture"),))
    return PageContent(1, 612, 792, lines, [image], scan=scan)


def _flow_text(nodes):
    return [n.text for top in nodes if top.role != Role.FIGURE for n in top.walk() if n.text]


def test_ocr_lines_inside_a_picture_become_its_label_nodes():
    letter = _scan_line((72, 100, 500, 112), "Honorable President and Members of the Board")
    noise = [_scan_line((150, 350, 220, 362), "T2 — -"),
             _scan_line((360, 420, 430, 432), "d L >"),   # crosses the right edge, centre inside
             _scan_line((392, 460, 470, 472), "M E")]     # centre outside: stays in the flow
    nodes = analyze([_photo_page([letter, *noise])])

    [figure] = [n for n in nodes if n.role == Role.FIGURE]
    labels = [c for c in figure.children if c.attrs.get("figure_label")]
    assert [(c.text, c.bbox) for c in labels] == [("T2 — -", noise[0].bbox), ("d L >", noise[1].bbox)]
    assert all(c.role == Role.P and c.source.value == "ocr" for c in labels)
    assert "ocr-in-picture" in {f.code for f in figure.facts}
    flow = " ".join(_flow_text(nodes))
    assert "T2" not in flow and "d L >" not in flow
    assert "Honorable President" in flow and "M E" in flow


def test_live_lines_inside_a_scanned_picture_stay_in_the_flow():
    # A born-digital page: a large image under live text. (A page-size raster would make every
    # line on the page an OCR line, see layout._prepare.)
    title = _scan_line((150, 380, 350, 400), "Annual Report 2024", ocr=False)
    nodes = analyze([_photo_page([title], (0.0, 0.0, 612.0, 600.0))])
    [figure] = [n for n in nodes if n.role == Role.FIGURE]
    assert not [c for c in figure.children if c.attrs.get("figure_label")]
    assert "ocr-in-picture" not in {f.code for f in figure.facts}
    assert "Annual Report 2024" in _flow_text(nodes)


# Unread figures: a pen region of the page scan is a crop with reflow's note, no alt to write.
def _unread_page(lines, regions, objects=None, words=None):
    from reflow.extract.scan import PageScan, ScannedObject
    objects = objects or (ScannedObject(SCAN_BOX, "text", (), 0.05),)
    return PageContent(1, 612, 792, lines, [o.bbox for o in objects],
                       scan=PageScan("scanned", tuple(objects), tuple(regions)), words=words)


PEN_BOX = (300.0, 200.0, 420.0, 240.0)
LETTER = [_scan_line((72, 100, 500, 112), "Honorable President and Members of the Board"),
          _scan_line((72, 300, 500, 312), "Respectfully submitted to the Board this day.")]


@pytest.mark.parametrize("share, kind, code, handwritten", [
    (0.95, "handwriting", "unread-handwriting", True), (None, "unread-text", "unread-text", False)])
def test_an_unread_figure_says_what_reflow_knows(share, kind, code, handwritten):
    from reflow.analyze.review import queue
    from reflow.extract.scan import InkRegion
    from reflow.model import Document, PageInfo
    nodes = analyze([_unread_page(LETTER, [InkRegion(PEN_BOX, "pen", share)])])
    [figure] = [n for n in nodes if n.role == Role.FIGURE]
    assert figure.attrs["unread"] is True and figure.attrs["kind"] == kind
    assert figure.attrs["handwritten"] is handwritten
    assert figure.attrs["alt"] == ("Handwriting, not transcribed." if handwritten
                                   else "Writing that OCR could not read, not transcribed.")
    assert "needs" not in figure.attrs
    doc = Document(Node(Role.DOC, children=nodes), [PageInfo(1, 612, 792)], {"lang": "en"})
    [item] = [i for i in queue(doc) if i["id"] == figure.id]
    codes = {f.code for f in figure.facts}
    assert code in codes and "alt-missing" not in codes
    assert item["targets"] == [{"code": code, "box": list(figure.bbox)}]


# Signatures: a pen region on a short line or a ruling is a signature crop placed before it.


def test_a_bold_line_on_a_scan_is_a_heading_flagged_for_review(tmp_path):
    pdf = make_scan_pdf(tmp_path / "s.pdf", [HEAVY_PAGE])
    info: dict = {}
    nodes = [n for n in analyze(list(extract_pages(pdf)), info=info) if n.role != Role.ARTIFACT]
    assert info["levels"] == {}   # not ranked: an ink heading moves no other heading's level
    head, *rest = nodes
    assert head.role.value.startswith("h") and head.text == "Conditions Affecting the District"
    [fact] = [f for f in head.facts if f.code == "heading-from-ink"]
    assert fact.data["stroke"] >= 1.5 and fact.data["underlined"] is False
    assert head.confidence <= 0.5
    assert [n.role for n in rest] == [Role.P]
    assert not [f for f in rest[0].facts if f.code == "heading-from-ink"]


# --- form section bars ------------------------------------------------------------

def _form_table():
    """A two-column form table: a bold bar over each half, regular field labels under them, and
    a bar the grid cut into three cells."""
    from reflow.extract.lines import Line
    from reflow.extract.tables.cells import TableData

    def line(x0, top, text, bold=False, width=200):
        return Line(1, (x0, top, x0 + width, top + 9), text, 7.0, bold, False,
                    "Arial-Black" if bold else "ArialMT")
    rows = [["HEADER INFOR", "mAT", "ION", None],
            ["PATIENT INFORMATION", None, "1. Name", None],
            ["2. Date of Birth", None, "3. Gender", None]]
    grid = [[(10, 10, 50, 22), (50, 10, 70, 22), (70, 10, 90, 22), (90, 10, 300, 22)],
            [(10, 22, 300, 34), None, (300, 22, 600, 34), None],
            [(10, 34, 300, 46), None, (300, 34, 600, 46), None]]
    lines = [line(12, 11, "HEADER INFORMATION", bold=True, width=70),
             line(12, 23, "Patient Information", bold=True), line(302, 23, "1. Name"),
             line(12, 35, "2. Date of Birth"), line(302, 35, "3. Gender")]
    return TableData(1, (10, 10, 600, 46), rows, grid=grid), lines


def test_a_bold_bar_of_a_form_table_is_a_heading_in_its_cell():
    from reflow.analyze.table_nodes import mark_section_bars, table_node
    table, lines = _form_table()
    gender = Node(Role.FIELD, page=1, text="3. Gender")
    mark_section_bars([table], {(0, 2, 2): [gender]}, lines)
    node = table_node(table)
    first, second = node.children[0].children, node.children[1].children
    assert [c.text for c in first] == ["", "", ""] and first[0].children[0].text == "HEADER INFORMATION"
    bar = second[0].children[0]
    # The heading takes the text of its line: the cells' reader may lose the case.
    assert bar.role == Role.H2 and bar.text == "Patient Information" and second[0].text == ""
    assert bar.bbox == lines[1].bbox
    assert second[1].text == "1. Name" and not second[1].children


def _table_headings(*rows):
    """The headings in a three-column data table with no control, and its node. "*" sets a text in
    bold; a row that starts with (text, n) starts with a bold cell over n columns."""
    from reflow.analyze.table_nodes import mark_section_bars, table_node
    from reflow.extract.lines import Line
    from reflow.extract.tables.cells import TableData
    grid, cells, lines = [], [], []
    for i, row in enumerate(rows):
        top = 10 + 12 * i
        boxes = [(10 + 100 * j, top, 110 + 100 * j, top + 12) for j in range(3)]
        if isinstance(row[0], tuple):
            (text, over), *rest = row
            boxes[:over] = [(10, top, 10 + 100 * over, top + 12)] + [None] * (over - 1)
            row = ["*" + text] + [None] * (over - 1) + rest
        grid.append(boxes)
        cells.append([t and t.lstrip("*") for t in row])
        lines += [Line(1, (b[0] + 2, top + 1, b[0] + 60, top + 10), t.lstrip("*"), 9.0, t[0] == "*",
                       False, "Arial-Bold" if t[0] == "*" else "Arial")
                  for t, b in zip(row, boxes, strict=True) if t]
    table = TableData(1, (10, 10, 310, 10 + 12 * len(rows)), cells, grid=grid)
    mark_section_bars([table], {}, lines)
    node = table_node(table)
    return [n.text for n in node.walk() if n.role == Role.H2], node


def test_a_data_tables_headings_are_the_titles_over_its_rows():
    # A rate sheet: the table's title, and the title of a group of its rows.
    heads, _ = _table_headings([("STANDARD RATES", 3)], ["Age", "Male", "Female"], [("Tobacco use", 3)],
                               ["65", "120.10", "110.50"], ["66", "125.30", "115.20"])
    assert heads == ["STANDARD RATES", "Tobacco use"]


def test_a_number_a_narrow_label_and_a_closing_row_of_a_data_table_stay_cells():
    # A tax table's range (Pub 17 p115), a label over two of three columns, and a total under the rows.
    heads, node = _table_headings(["If", "Single", "Married"], [("12,000", 3)], ["12,050", "1,205", "1,205"],
                                  [("Plan D", 2), "Plan F"], ["12,100", "1,210", "1,210"], [("Total", 3)])
    assert heads == []
    assert [tr.children[0].text for tr in node.children] == ["If", "12,000", "12,050", "Plan D", "12,100", "Total"]


def test_a_bold_data_row_keeps_its_cells():
    # A table of roles, "1 | General" beside its check marks. The marks are not in the page's lines,
    # so the row's one line read as a bar the grid had cut, and the marks were lost with the cells.
    from reflow.analyze.table_nodes import mark_section_bars, table_node
    from reflow.extract.lines import Line
    from reflow.extract.tables.cells import TableData
    grid = [[(10 + 100 * j, 10 + 12 * i, 110 + 100 * j, 22 + 12 * i) for j in range(3)] for i in range(3)]
    rows = [["No", "Role", "Claims"], ["1", "General", "✓"], ["2", "Office", "✓"]]
    lines = [Line(1, (12, 11, 300, 20), "No Role Claims", 9.0, False, False, "Arial"),
             Line(1, (12, 23, 160, 32), "1 General", 9.0, True, False, "Arial-Bold"),
             Line(1, (12, 35, 160, 44), "2 Office", 9.0, True, False, "Arial-Bold")]
    for fields in ({}, {(0, 0, 2): [Node(Role.FIELD, page=1, text="Claims")]}):  # a data table, a form's
        table = TableData(1, (10, 10, 310, 46), rows, grid=grid)
        mark_section_bars([table], fields, lines)
        node = table_node(table)
        assert [[td.text for td in tr.children] for tr in node.children[1:]] == rows[1:]


def test_a_data_tables_title_sits_one_level_under_its_section():
    from reflow.analyze.sections import level_table_titles
    _, table = _table_headings([("STANDARD RATES", 3)], ["65", "120.10", "110.50"], ["66", "125.30", "115.20"])
    _, first = _table_headings([("BLUE RATES", 3)], ["65", "120.10", "110.50"], ["66", "125.30", "115.20"])
    level_table_titles([first, Node(Role.H4, page=1, text="Non-tobacco use"), table])
    assert [n.role for t in (first, table) for n in t.walk() if (n.text or "").endswith("RATES")] == [Role.H2, Role.H5]
