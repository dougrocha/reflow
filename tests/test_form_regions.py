"""Region routing for the form repair pass: which gaps in a page's text are worth reading
again, found from the page's rules and unread ink, never from fixed coordinates."""

import pytest
from PIL import Image, ImageDraw

from reflow.analyze import form_regions as fr
from reflow.analyze import scan_rules as sr
from reflow.model import Document, Fact, Node, PageInfo, PageKind, Role, Source

S = sr.SCALE


class Page:
    """A white US Letter page at the rules' resolution, drawn in points."""

    def __init__(self):
        self.image = Image.new("L", (round(612 * S), round(792 * S)), 255)
        self.draw = ImageDraw.Draw(self.image)

    def box(self, x0, y0, x1, y1):
        self.draw.rectangle([round(x0 * S), round(y0 * S), round(x1 * S), round(y1 * S)], fill=0)

    def hline(self, x0, x1, y):
        self.box(x0, y, x1, y + 0.6)

    def vline(self, x, y0, y1):
        self.box(x, y0, x + 0.6, y1)

    def word(self, x, y, letters=5, h=5.0):
        """Letter-sized pieces of ink in a row, as a printed word is."""
        for i in range(letters):
            self.box(x + i * 3.5, y, x + i * 3.5 + 2.4, y + h)
        return (x, y, x + letters * 3.5, y + h)

    def survey(self):
        return sr.survey(self.image, [], 1)


def ruled_row(page, top=320.0, bottom=345.0, walls=(20, 120, 220, 320, 420, 520, 590)):
    page.hline(walls[0], walls[-1], top)
    page.hline(walls[0], walls[-1], bottom)
    for x in walls:
        page.vline(x, top, bottom)


def test_unread_labels_in_a_ruled_row_route_the_whole_row():
    page = Page()
    ruled_row(page)
    for x in (30, 130, 230, 330):
        page.word(x, 326)
        page.word(x + 25, 326, 4)
        page.word(x, 334, 6)
    regions, skips = fr.route_page(1, (612, 792), fr.Origin.OCR, page.survey(), [])
    assert skips == []
    [region] = regions
    assert region.task is fr.Task.FIELDS
    x0, y0, x1, y1 = region.bbox
    # From the left wall to the right wall and rule to rule, even past the last unread cell.
    assert x0 <= 20 and x1 >= 590 and y0 <= 320 and y1 >= 345 and y1 - y0 < 35
    assert region.columns == 6
    assert "ruled row" in region.reason


def test_text_the_layer_holds_is_not_a_gap():
    page = Page()
    ruled_row(page)
    texts = [fr.Text(page.word(x, 326), "Label") for x in (30, 130, 230, 330)]
    texts += [fr.Text(page.word(x, 334, 6), "Labels") for x in (30, 130, 230, 330)]
    assert fr.route_page(1, (612, 792), fr.Origin.OCR, page.survey(), texts) == ([], [])


def test_unruled_unread_lines_are_text_and_keep_the_read_words_they_cut():
    page = Page()
    for y in (500, 508):
        page.word(100, y, 6)
        page.word(125, y, 5)
    read = fr.Text((80, 498, 104, 505), "Note:")
    [region], _ = fr.route_page(1, (612, 792), fr.Origin.OCR, page.survey(), [read])
    assert region.task is fr.Task.TEXT and region.columns == 0
    assert region.bbox[0] <= 80 and region.known == ("Note:",)


def test_field_numbers_and_the_gaps_in_their_run():
    texts = [fr.Text((10, 10 * n, 30, 10 * n + 5), f"{n}. ") for n in (1, 2, 3, 4, 5, 9)]
    texts.append(fr.Text((40, 60, 70, 65), "9a. "))
    found = fr.field_ids(texts)
    assert [f for f, _ in found] == ["1", "2", "3", "4", "5", "9", "9a"]
    missing = fr.missing_fields(found)
    assert [f for f, _ in missing] == ["6", "7", "8"]
    assert missing[0][1][1] == 50 and missing[0][1][3] == 95   # between 5's box and 9's
    assert fr.missing_fields(found[:3]) == []    # too short a run to say anything


def test_born_digital_text_is_never_routed():
    doc = Document(Node(Role.DOC), [PageInfo(1, 612, 792), PageInfo(2, 612, 792)])
    def read(number):
        raise AssertionError("a born-digital page is never read")

    routing = fr.route(doc, read)
    assert routing.regions == ()
    assert [s.reason for s in routing.skipped] == ["native-text", "native-text"]



def _doc_with(nodes):
    info = PageInfo(1, 612, 792, kind=PageKind.SCANNED)
    info.facts.append(Fact("ocr-page", Source.OCR, "text recognized by ocrmypdf"))
    return Document(Node(Role.DOC, children=nodes), [info])


def _read(page):
    return lambda number: fr.PageRead((612, 792), [], page.image)


def test_an_unread_figure_is_not_a_picture_to_mask():
    page = Page()
    for y in (500, 508):
        page.word(100, y, 6)
        page.word(125, y, 5)
    box = (95.0, 495.0, 150.0, 515.0)
    unread = Node(Role.FIGURE, page=1, bbox=box, attrs={"unread": True})
    assert len(fr.route(_doc_with([unread]), _read(page)).regions) == 1
    picture = Node(Role.FIGURE, page=1, bbox=box)
    assert fr.route(_doc_with([picture]), _read(page)).regions == ()


def _two_rows_and(outside):
    page = Page()
    for y in (300, 315, 330):
        page.hline(20, 420, y)
    for x in (20, 220, 420):
        page.vline(x, 300, 330)
    for y in (304, 319):
        page.word(385, y, 8, h=7)
    outside(page)
    regions, _ = fr.route_page(1, (612, 792), fr.Origin.OCR, page.survey(), [])
    return sorted(r.task for r in regions)


@pytest.mark.parametrize("outside", [
    lambda page: page.word(424, 311, 8, h=7),      # text just right of the table, level with both rows
    lambda page: page.word(424, 308, 8, h=13.5),   # taller: level with both rows' letters at once
])
def test_ink_beside_a_table_does_not_join_its_rows(outside):
    assert _two_rows_and(outside) == [fr.Task.FIELDS, fr.Task.FIELDS, fr.Task.TEXT]
