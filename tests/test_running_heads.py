"""A running head printed at two heights in one document: each height is judged on its own."""

from reflow.analyze.artifacts import artifact_reasons
from reflow.extract.lines import Line
from reflow.extract.pages import PageContent

WIDTH, HEIGHT = 612.0, 792.0
BODY = 11.0
DISTRICT = "San Mateo County Mosquito and Vector Control District"
NOTES = "Notes to Basic Financial Statements"
YEAR = "For the year ended June 30, 2023"


def _line(page, top, text, *, size=BODY, bold=False):
    return Line(page=page, bbox=(72.0, top, 400.0, top + size * 1.2), text=text, size=size,
                bold=bold, italic=False, font="Arial")


def _report(n: int) -> list[Line]:
    """An audit's page n of 40: pages 2-28 open with a three-row bold head (the district, the
    notes, the year), pages 29-40 (a statistical section, laid out apart) print the district
    alone lower down."""
    body = [_line(n, 300, f"Text of page {n}."), _line(n, 330, "More text of the page.")]
    if 2 <= n <= 28:
        return [_line(n, 36.2, DISTRICT, size=14, bold=True),
                _line(n, 53.1, NOTES, size=12, bold=True),
                _line(n, 67.5, YEAR, size=12, bold=True)] + body
    if n >= 29:
        return [_line(n, 56.5, DISTRICT, size=12, bold=True)] + body
    return body


def test_a_running_head_at_two_heights_is_furniture_at_each():
    pages = [PageContent(number=n, width=WIDTH, height=HEIGHT, lines=_report(n), images=[])
             for n in range(1, 41)]
    reasons = artifact_reasons(pages, body=BODY)
    why = {(p.number, line.text): reasons.get(id(line)) for p in pages for line in p.lines}

    # Past each height's first page (the section's title, kept once), every row is furniture.
    for n in range(3, 29):
        for text in (DISTRICT, NOTES, YEAR):
            assert why[(n, text)] and why[(n, text)].startswith("running header"), (n, text)
    for n in range(30, 41):
        assert why[(n, DISTRICT)] and why[(n, DISTRICT)].startswith("running header"), n
    assert why[(10, "Text of page 10.")] is None
