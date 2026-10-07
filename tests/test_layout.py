from conftest import make_text_pdf
from reflow.analyze.layout import analyze, join_lines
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
    nodes = layout(tmp_path, [[
        (72, 60, 20, "Annual Report", "B"),
        (72, 100, 14, "Overview", "B"),
        body(125, "The council met twelve times this year and"),
        body(137, "approved the budget."),
        body(160, "Turnout at public hearings doubled."),
        (72, 190, 10, "Next steps", "B"),
        body(210, "Staff will publish the plan in March."),
    ]])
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
    assert [n.role for n in nodes if n.role.startswith("h")] == [Role.H1, Role.H2]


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
