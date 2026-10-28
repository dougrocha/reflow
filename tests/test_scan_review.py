from contextlib import closing

import pikepdf
import pypdfium2 as pdfium
import pytest
from pikepdf import Name
from PIL import Image, ImageDraw

from conftest import make_pdf
from reflow.analyze.page_integrity import flag_scanned_ink
from reflow.analyze.review import queue
from reflow.analyze.table_evidence import flag_structure
from reflow.extract import Line, extract_pages
from reflow.extract.scan import scan_page
from reflow.ingest import ingest
from reflow.model import Document, Node, PageInfo, Role


def _scanned(tmp_path, draw_page):
    """A one-page scan (a page-size raster under the line "Hello accessible world") whose
    pixels `draw_page(ImageDraw)` draws, and its ingested document."""
    path = make_pdf(tmp_path / "signed.pdf", ["scan+text"], lang="en")
    image = Image.new("RGB", (612, 792), "white")
    draw_page(ImageDraw.Draw(image))
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        raster = pdf.pages[0].Resources.XObject.Im0
        raster.Width, raster.Height = image.size
        raster.ColorSpace = Name.DeviceRGB
        raster.write(image.tobytes())
        pdf.save(path)
    return path, ingest(path)


def _contents(path, extra=()):
    """The extracted pages with `extra` lines added to page 1's text layer, which is then scanned
    again, as extraction would have scanned it with those lines."""
    contents = list(extract_pages(path))
    page = contents[0]
    page.lines.extend(extra)
    with pdfium.PdfDocument(str(path)) as pdf, closing(pdf[0]) as pdf_page:
        page.scan = scan_page(pdf_page, page.lines, None, page.images,
                              [d.bbox for d in page.drawings if d.only_rules])
    return contents


def _signature(draw):
    draw.line([(300, 230), (310, 200), (315, 235), (325, 215), (330, 230),
               (345, 200), (350, 230), (365, 215), (370, 230), (390, 210)],
              fill="black", width=2)
    # Scanner border and a printed rule must not count as handwriting.
    draw.line((0, 791, 611, 791), fill="black", width=2)
    draw.line((100, 400, 500, 400), fill="black", width=1)


@pytest.mark.parametrize("recognized", ["none", "noise", "text"])
def test_signature_ink_outside_reliable_ocr_gets_page_warning(tmp_path, recognized):
    path, doc = _scanned(tmp_path, _signature)
    extra = []
    if recognized != "none":
        extra = [Line(1, (296, 196, 400, 240), "Sara Smith" if recognized == "text" else "|/?!!",
                      10, False, False, "OCR")]
    contents = _contents(path, extra)
    flag_scanned_ink(doc, contents)
    flag_scanned_ink(doc, contents)
    items = queue(doc)
    if recognized == "text":
        assert items == []
    else:
        assert len(items) == 1
        assert items[0]["page"] == 1 and items[0]["role"] == "page"
        assert items[0]["label"] == "Scanned page with handwriting-like ink"
        assert doc.pages[0].facts[0].data["region_count"] == 1


def _header_rule(draw):
    draw.line((56, 104, 552, 104), fill="black", width=1)   # 496 of 612 pt: 81% of the width


def _logo(draw):
    draw.rectangle((40, 40, 160, 110), fill="black")         # a dense block with a white mark
    draw.ellipse((70, 50, 130, 100), fill="white")
    draw.ellipse((85, 62, 115, 88), fill=(30, 60, 140))


def _map(draw):
    for x in range(100, 501, 40):                            # thin streets
        draw.line((x, 300, x + 30, 600), fill="black", width=1)
    for y in range(300, 601, 50):
        draw.line((100, y, 530, y + 10), fill="black", width=1)


MAP_LABELS = [Line(1, (150, 330, 230, 342), "CROSBY STREET", 9, False, False, "OCR", ocr=True),
              Line(1, (300, 420, 380, 432), "Gletzen Road", 9, False, False, "OCR", ocr=True),
              Line(1, (200, 520, 290, 532), "Cemetery Lane", 9, False, False, "OCR", ocr=True)]


@pytest.mark.parametrize("draw_page, extra", [(_header_rule, []), (_logo, []), (_map, MAP_LABELS)],
                         ids=["81%-wide rule", "dense logo", "printed map"])
def test_rules_logos_and_printed_maps_are_not_handwriting(tmp_path, draw_page, extra):
    path, doc = _scanned(tmp_path, draw_page)
    contents = _contents(path, extra)
    assert contents[0].scan.status == "scanned"
    flag_scanned_ink(doc, contents)
    assert not [f for f in doc.pages[0].facts if f.code == "handwriting-like-ink"]


@pytest.mark.parametrize("length, flagged", [(199, False), (200, True), (3500, True)])
def test_giant_single_cell_table_is_flagged_but_small_note_is_not(length, flagged):
    cell = Node(Role.TD, page=1, text="x" * length)
    table = Node(Role.TABLE, page=1, children=[Node(Role.TR, page=1, children=[cell])])
    doc = Document(Node(Role.DOC, children=[table]), [PageInfo(1, 612, 792)], {"lang": "en"})
    flag_structure(doc.root)
    items = queue(doc)
    assert [i["label"] for i in items] == (["Table that is one giant cell"] if flagged else [])


def test_calendar_months_in_one_cell_are_flagged_even_with_other_notes():
    calendar = "J U L Y " + " ".join(str(day) for day in range(1, 32))
    cells = [Node(Role.TH, page=1, text=calendar * 12),
             Node(Role.TD, page=1, text="Dates to remember"),
             Node(Role.TD, page=1, text="School holidays and contact information.")]
    table = Node(Role.TABLE, page=1, children=[Node(Role.TR, page=1, children=cells)])
    doc = Document(Node(Role.DOC, children=[table]), [PageInfo(1, 612, 792)], {"lang": "en"})
    flag_structure(doc.root)
    assert [i["label"] for i in queue(doc) if i["role"] == "table"] == [
        "Table that is one giant cell"]


def test_long_prose_cells_are_not_flattened_calendars():
    cells = [Node(Role.TD, page=1, text="An ordinary explanatory note. " * 50),
             Node(Role.TD, page=1, text="Another note.")]
    table = Node(Role.TABLE, page=1, children=[Node(Role.TR, page=1, children=cells)])
    root = Node(Role.DOC, children=[table])
    flag_structure(root)
    assert "warn" not in table.attrs
