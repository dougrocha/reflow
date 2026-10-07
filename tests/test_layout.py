from conftest import make_text_pdf
from reflow.analyze.layout import analyze, choose_title, join_lines
from reflow.extract import SOFT_HYPHEN, extract_pages
from reflow.model import Role


def layout(tmp_path, pages):
    return analyze(list(extract_pages(make_text_pdf(tmp_path / "t.pdf", pages))))


def content(nodes):
    return [(n.role, n.text) for n in nodes if n.role != Role.ARTIFACT]


def body(top, text):
    return (72, top, 10, text)


def test_join_lines_rejoins_hyphenated_words():
    assert join_lines(["residual learn" + SOFT_HYPHEN, "ing works"]) == "residual learning works"
    assert join_lines(["one", " two "]) == "one two"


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
    assert choose_title(nodes, None) == "Annual Report"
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
    choose_title(nodes, None)
    assert [n.role for n in nodes if n.role.startswith("h")] == [Role.H1, Role.H2]


def test_metadata_title_leaves_content_headings_below_h1(tmp_path):
    nodes = layout(tmp_path, [[(72, 60, 24, "Cover text", "B"), body(100, "Text.")]])
    assert choose_title(nodes, "Annual Report 2025") == "Annual Report 2025"
    assert [n.role for n in nodes if n.role.startswith("h")] == [Role.H2]


def test_one_off_huge_text_does_not_push_headings_down(tmp_path):
    pages = [[(72, 200, 90, "2026", "B")]] + [
        [(72, 100 + 120 * j, 14, f"Section {i}.{j}", "B"), body(130 + 120 * j, "Text."),
         (72, 160 + 120 * j, 11, f"Item {i}.{j}", "B"), body(180 + 120 * j, "More text.")]
        for i in range(6) for j in range(4)]
    nodes = layout(tmp_path, pages)
    roles = {n.text: n.role for n in nodes if n.role.startswith("h")}
    assert roles["2026"] == Role.H2  # rare style: nearest frequent level
    assert roles["Section 0.0"] == Role.H2 and roles["Item 0.0"] == Role.H3


def test_decorative_text_is_an_artifact(tmp_path):
    nodes = layout(tmp_path, [[body(100, "Address line"), body(115, "____")]])
    assert content(nodes) == [(Role.P, "Address line")]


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


def test_phone_area_codes_are_not_list_markers(tmp_path):
    nodes = layout(tmp_path, [[body(100, "(520) 887-0095 Website: www.example.com")]])
    assert content(nodes) == [(Role.P, "(520) 887-0095 Website: www.example.com")]


def test_sibling_headings_share_a_level():
    from reflow.analyze.layout import fix_heading_levels
    from reflow.model import Node
    nodes = [Node(Role(r), text=t) for r, t in
             [("h2", "Specialty"), ("h3", "City"), ("h5", "Provider A"), ("h5", "Provider B"),
              ("h3", "Next city"), ("h5", "Provider C")]]
    fix_heading_levels(nodes)
    assert [n.role.value for n in nodes] == ["h2", "h3", "h4", "h4", "h3", "h4"]


def test_continued_headings_are_artifacts(tmp_path):
    nodes = layout(tmp_path, [[(72, 100, 14, "CARDIOLOGY (continued)", "B"),
                               body(130, "Dr. Example, 1 Main St")]])
    assert content(nodes) == [(Role.P, "Dr. Example, 1 Main St")]


def test_rule_only_drawings_are_never_figures():
    from reflow.analyze.layout import figure_boxes
    from reflow.extract import Drawing, PageContent
    rules = Drawing((72, 100, 540, 300), paths=12, rules=12)    # booktabs-style table
    chart = Drawing((72, 400, 540, 600), paths=40, rules=10)    # curves and boxes
    page = PageContent(1, 612, 792, lines=[], images=[], drawings=[rules, chart])
    assert figure_boxes(page, []) == [(72, 400, 540, 600)]


def test_tables_replace_their_text_and_take_their_caption(tmp_path):
    from reflow.extract.tables import TableData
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
