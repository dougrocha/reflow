"""Which margin lines are page furniture (artifact_reasons), built from synthetic lines."""

from reflow.analyze.layout import artifact_reasons
from reflow.extract import Line, PageContent

WIDTH, HEIGHT = 612.0, 792.0
BODY = 10.0


def line(page, top, text, *, x0=72.0, width=200.0, size=BODY):
    return Line(page=page, bbox=(x0, top, x0 + width, top + size * 1.2), text=text, size=size,
                bold=False, italic=False, font="Helvetica")


def document(n_pages, build):
    """build(n) → the lines of page n (1-based); every page is HEIGHT points tall."""
    return [PageContent(number=n, width=WIDTH, height=HEIGHT, lines=build(n), images=[])
            for n in range(1, n_pages + 1)]


def reason_of(pages, text, page_number=None):
    reasons = artifact_reasons(pages, body=BODY)
    return [reasons.get(id(l)) for p in pages for l in p.lines
            if l.text == text and (page_number is None or p.number == page_number)]


def test_column_top_address_is_content_not_running_header():
    # The clinic address heads the second column on 30 of 40 pages, in the top band, and the
    # listing continues directly under it. Its count alone must not make it a header.
    def build(n):
        lines = [line(n, 300, "Body text of the listing.")]
        if n <= 30:
            lines.append(line(n, 68, "20950 N Tatum Blvd, Ste 190", x0=221, width=145, size=11))
            lines.append(line(n, 80.6, "Phoenix, AZ 85050", x0=221, width=145, size=11))
        return lines
    pages = document(40, build)
    assert reason_of(pages, "20950 N Tatum Blvd, Ste 190") == [None] * 30


def test_table_row_in_the_bottom_band_is_content():
    # Rows of a table in the bottom band, 8 points apart. The middle row repeats on 30 of
    # 40 pages at the same height, but the rows above and below it are text of the same stack.
    def build(n):
        lines = [line(n, 300, "Body text of the report.")]
        if n <= 30:
            lines.append(line(n, 716, "Budget authority, gross", size=7))
            lines.append(line(n, 724, "Outlays from discretionary balances", size=7))
            lines.append(line(n, 732, "Outlays, net", size=7))
        return lines
    pages = document(40, build)
    assert reason_of(pages, "Outlays from discretionary balances") == [None] * 30
    assert reason_of(pages, "Budget authority, gross") == [None] * 30


def test_true_running_header_is_dropped():
    def build(n):
        return [line(n, 20, "Annual Report 2025", size=9), line(n, 300, "Body text of the report.")]
    pages = document(40, build)
    assert reason_of(pages, "Annual Report 2025") == [
        "running header or footer, repeats on 40 pages"] * 40


def test_running_footer_a_few_points_under_body_text_is_dropped():
    # A footer printed close under the last body line is still furniture: the gap is wider
    # than half a font size, and the body above is not in the footer's column.
    def build(n):
        return [line(n, 300, "Body text of the report."),
                line(n, 690, "The last line of the body text.", size=8),
                line(n, 750, "Publication 17 (2025)", size=8)]
    pages = document(40, build)
    assert reason_of(pages, "Publication 17 (2025)") == [
        "running header or footer, repeats on 40 pages"] * 40


def test_true_page_number_is_dropped():
    # A folio alone on its row, at the bottom of each page, following the page index.
    def build(n):
        return [line(n, 300, "Body text of the report."), line(n, 760, str(n), size=8)]
    pages = document(40, build)
    assert reason_of(pages, "7") == ["page number"]
    assert reason_of(pages, "40") == ["page number"]


def test_number_in_the_text_is_content():
    # "501" sits in the bottom band of one page only, in a row of its own: a publication
    # number, not a folio. It does not follow the page index, so it stays.
    def build(n):
        lines = [line(n, 300, "Body text of the report."), line(n, 760, str(n), size=8)]
        if n == 20:
            lines.append(line(n, 704, "501", x0=300, size=8))
        return lines
    pages = document(40, build)
    assert reason_of(pages, "501", page_number=20) == [None]


def test_table_row_figure_in_the_bottom_band_is_content():
    # A budget row in the bottom band: its figure equals the page number and follows the page
    # index on the neighbouring pages, but the row also carries a label, so it is a figure.
    def build(n):
        label = "4000 Budget authority, line " + "".join("abcdefghij"[int(d)] for d in str(n))
        return [line(n, 300, "Body text of the report."),
                line(n, 723, label, x0=36, width=180, size=7),
                line(n, 723, str(n), x0=573, width=12, size=7)]
    pages = document(40, build)
    figures = [l for p in pages for l in p.lines if l.text.isdigit() and l.top == 723]
    reasons = artifact_reasons(pages, body=BODY)
    assert [reasons.get(id(l)) for l in figures] == [None] * 40


def test_folio_beside_a_running_footer_is_dropped():
    # The footer's text repeats in place, so it is furniture: the folio beside it is alone on
    # its row and still a page number.
    def build(n):
        return [line(n, 300, "Body text of the report."),
                line(n, 760, "Publication 17 (2025)", x0=72, width=150, size=8),
                line(n, 760, str(n), x0=540, width=12, size=8)]
    pages = document(40, build)
    assert reason_of(pages, "7") == ["page number"]
    assert reason_of(pages, "Publication 17 (2025)") == [
        "running header or footer, repeats on 40 pages"] * 40


def test_folio_beside_a_words_only_running_head_is_dropped():
    # A page's own running head ("Federal Funds—Continued", its words vary from page to page)
    # sits on the folio's row: words without figures are furniture, not a table row.
    def build(n):
        head = "Section " + "".join("abcdefghij"[int(d)] for d in str(n)) + " continued"
        return [line(n, 300, "Body text of the report."),
                line(n, 34, head, x0=36, width=200, size=9),
                line(n, 34, str(n), x0=573, width=12, size=11)]
    pages = document(40, build)
    assert reason_of(pages, "7") == ["page number"]
