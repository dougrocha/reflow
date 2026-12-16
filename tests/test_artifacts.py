"""Which margin lines are page furniture (artifact_reasons), built from synthetic lines."""

import math

from reflow.analyze.artifacts import artifact_reasons
from reflow.extract.lines import Line
from reflow.extract.pages import PageContent

WIDTH, HEIGHT = 612.0, 792.0
BODY = 10.0


def line(page, top, text, *, x0=72.0, width=200.0, size=BODY, bold=False):
    return Line(page=page, bbox=(x0, top, x0 + width, top + size * 1.2), text=text, size=size,
                bold=bold, italic=False, font="Helvetica")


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


def test_true_running_header_is_dropped():
    def build(n):
        return [line(n, 20, "Annual Report 2025", size=9), line(n, 300, "Body text of the report.")]
    pages = document(40, build)
    assert reason_of(pages, "Annual Report 2025") == [
        "running header or footer, repeats on 40 pages"] * 40


def part_pages(heads):
    """One page per head, "Rule 8" for 8: the head in the top margin, body text under it."""
    return document(len(heads), lambda n: [line(n, 74, f"{heads[n - 1]}", size=9, bold=True),
                                           line(n, 300, "Body text of the part.")])


def test_the_running_head_of_numbered_parts_is_dropped_whatever_its_number():
    # The Federal Rules print the page's rule at its top. A long rule repeats it, and the
    # supplemental rules at the back start again from 1.
    numbers = [8, 9, 9, 10, 11, 12, 12, 13, "16.1", 17, 17, 18, 23, 26, 26, 26, 27, 30, 45, 81, 1, 2]
    heads = [f"Rule {n}" for n in numbers]
    pages = part_pages(heads)
    for head in heads:
        assert set(reason_of(pages, head)) == {"running header or footer, repeats on 22 pages"}, head


def test_section_titles_that_appear_once_each_are_kept():
    # A code of conduct opens each page with its section's title: "SECTION 1" … "SECTION 13".
    heads = [f"SECTION {n}" for n in range(1, 14)]
    pages = part_pages(heads)
    assert [reason_of(pages, head) for head in heads] == [[None]] * 13


def test_suite_numbers_at_the_top_of_a_directorys_columns_are_kept():
    # Suites repeat, in no order: parts of addresses, not of the document.
    suites = [f"Suite {n}" for n in (100, 210, 5, 100, 320, 110, 2, 210, 400, 5, 150, 120, 330, 7, 300, 100)]
    pages = part_pages(suites)
    assert all(reason_of(pages, suite) == [None] * suites.count(suite) for suite in suites)


def test_true_page_number_is_dropped():
    # A folio alone on its row, at the bottom of each page, following the page index.
    def build(n):
        return [line(n, 300, "Body text of the report."), line(n, 760, str(n), size=8)]
    pages = document(40, build)
    assert reason_of(pages, "7") == ["page number"]
    assert reason_of(pages, "40") == ["page number"]


WATERMARK = "Page Proof Pending Publication"


def drawn(page, top, text, *, x0=150.0, width=300.0, size=21.7, ink=1.0, angle=0.0):
    """A line with the text's drawn look: ink (1 black, 0.15 a transparent watermark) and the
    baseline angle in radians. rotated means the angle is off the horizontal."""
    rotated = min(angle, 2 * math.pi - angle) > 0.05
    return Line(page=page, bbox=(x0, top, x0 + width, top + size * 1.2), text=text, size=size,
                bold=False, italic=False, font="Helvetica", rotated=rotated, angle=angle,
                ink=ink)


def test_faint_watermark_repeated_on_every_page_is_an_artifact():
    def build(n):
        return [line(n, 300, "Body text of the opinion."),
                drawn(n, 380, WATERMARK, ink=0.15)]
    pages = document(20, build)
    assert reason_of(pages, WATERMARK) == ["watermark: faint text repeated on 20 pages"] * 20
    assert reason_of(pages, "Body text of the opinion.") == [None] * 20


def numbered_page(*, right=False, x0=None):
    x0 = (570 if right else 36) if x0 is None else x0
    labels = ["1", "2", "N", "4", "5", "6", "O", "8", "9", "10", "11", "18"]
    numbers = [line(1, 120 + i * 40, text, x0=x0, width=12) for i, text in enumerate(labels)]
    body = [line(1, 120 + i * 40, "The legislative text on this line.",
                 x0=90, width=430) for i in range(len(labels))]
    page = PageContent(1, WIDTH, HEIGHT, numbers + body, [])
    return page, numbers, body


def test_margin_line_numbers_and_ocr_single_glyphs_are_artifacts_on_either_edge():
    for right in (False, True):
        page, numbers, body = numbered_page(right=right)
        reasons = artifact_reasons([page], BODY)
        assert [reasons.get(id(l)) for l in numbers] == ["margin line numbering"] * 12
        assert [reasons.get(id(l)) for l in body] == [None] * 12


def test_a_bold_form_title_on_every_page_keeps_its_first_appearance():
    # A form's title block is bold and heading-sized on every page; on page 1 it is the title.
    def build(n):
        return [line(n, 38, "Practitioner Data Form", size=14, bold=True),
                line(n, 300, "Body text of the form.")]
    pages = document(12, build)
    assert reason_of(pages, "Practitioner Data Form") == [None] + [
        "running header or footer, repeats on 12 pages"] * 11


# da-legislation pp4-12: a legal-size scan whose text area starts a quarter of the way down,
# and whose registration moves the running head by up to 3.5 pt from page to page.
SCAN_HEAD_TOPS = [257.2, 260.7, 258.0, 260.7, 257.2]


def scan_page(n, *, ocr=True, title_top=None):
    """A double-spaced legal-size page: "H.B. No. 40" heads its text, body lines follow at a
    23 pt pitch, "89R34727 AMF-D" ends it."""
    def at(top, text, width=432.0):
        return Line(page=n, bbox=(108.0, top, 108.0 + width, top + 11.4), text=text, size=11.0,
                    bold=False, italic=False, font="GlyphLessFont", ocr=ocr)
    head = SCAN_HEAD_TOPS[(n - 1) % len(SCAN_HEAD_TOPS)]
    lines = [at(head, "H.B. No. 40", width=60.0)]
    lines += [at(350.0 + 23.0 * i, "court, each party or the party's attorney shall include")
              for i in range(24)]
    if title_top is not None:
        lines.append(at(title_top, "SECTION 6. Civil Practice and Remedies Code", width=250.0))
    lines.append(at(933.0 - (head - 257.2), "89R34727 AMF-D", width=90.0))
    return PageContent(number=n, width=612.0, height=1008.0, lines=lines, images=[])


def test_a_scans_running_head_a_quarter_down_the_page_is_dropped():
    pages = [scan_page(n) for n in range(1, 6)]
    reasons = artifact_reasons(pages, body=11.0)
    for text in ("H.B. No. 40", "89R34727 AMF-D"):
        assert [reasons.get(id(l)) for p in pages for l in p.lines if l.text == text] == [
            "running header or footer, repeats on 5 pages"] * 5


def test_a_scans_section_title_repeating_at_different_heights_stays_text():
    # The title opens the text on each page (so it is in the scan's margin band), but at a
    # different height each time: a repeated title, not a running head.
    pages = [scan_page(n, title_top=270.0 + 10.0 * n) for n in range(1, 6)]
    reasons = artifact_reasons(pages, body=11.0)
    title = "SECTION 6. Civil Practice and Remedies Code"
    assert [reasons.get(id(l)) for p in pages for l in p.lines if l.text == title] == [None] * 5
