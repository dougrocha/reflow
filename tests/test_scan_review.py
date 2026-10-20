import pikepdf
import pytest
from PIL import Image, ImageDraw

from conftest import make_pdf
from reflow.analyze.page_integrity import flag_scanned_ink
from reflow.analyze.review import queue
from reflow.analyze.table_evidence import flag_structure
from reflow.extract import Line, extract_pages
from reflow.ingest import ingest
from reflow.model import Document, Node, PageInfo, Role


@pytest.mark.parametrize("recognized", ["none", "noise", "text"])
def test_signature_ink_outside_reliable_ocr_gets_page_warning(tmp_path, recognized):
    path = make_pdf(tmp_path / "signed.pdf", ["scan+text"], lang="en")
    image = Image.new("L", (612, 792), 255)
    draw = ImageDraw.Draw(image)
    draw.line([(300, 230), (310, 200), (315, 235), (325, 215), (330, 230),
               (345, 200), (350, 230), (365, 215), (370, 230), (390, 210)],
              fill=0, width=2)
    # Scanner border and a printed rule must not count as handwriting.
    draw.line((0, 791, 611, 791), fill=0, width=2)
    draw.line((100, 400, 500, 400), fill=0, width=1)
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        raster = pdf.pages[0].Resources.XObject.Im0
        raster.Width, raster.Height = image.size
        raster.write(image.tobytes())
        pdf.save(path)
    doc = ingest(path)
    contents = list(extract_pages(path))
    if recognized != "none":
        contents[0].lines.append(Line(1, (296, 196, 400, 240),
                                      "Sara Smith" if recognized == "text" else "|/?!!",
                                      10, False, False, "OCR"))
    flag_scanned_ink(doc, path, contents)
    flag_scanned_ink(doc, path, contents)
    items = queue(doc)
    if recognized == "text":
        assert items == []
    else:
        assert len(items) == 1
        assert items[0]["page"] == 1 and items[0]["role"] == "page"
        assert items[0]["label"] == "Scanned page with handwriting-like ink"
        assert doc.pages[0].facts[0].data["region_count"] == 1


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
