"""A glyph drawn again in (nearly) the same place is read once (reflow.extract.redraws): by
pdfium for the page's lines, and by pdfminer for link words and tag text (issue #323)."""

from pathlib import Path

import pdfplumber
import pikepdf
import pypdfium2 as pdfium
import pytest
from conftest import make_text_pdf

from reflow.extract.pagecontent import PlumberPage
from reflow.extract.text import page_lines

# Forty lines in one page: pdfium drops a copy only when it follows what it repeats closely,
# so a page drawn whole a second time gets through it.
DENSE = [[(72, 72 + 14 * k, 11, f"Line {k} of the dense page holds words such as office and "
           f"filing.") for k in range(40)]]


@pytest.fixture(scope="module")
def pages(tmp_path_factory):
    folder = tmp_path_factory.mktemp("redraws")
    clean = make_text_pdf(folder / "clean.pdf", DENSE)
    made = {"clean": clean}
    with pikepdf.open(clean) as pdf:
        page = pdf.pages[0]
        body = page.Contents.read_bytes()
        copy = body.replace(b" Td", b" Td 0.3 0 Td")
        page.Contents = pdf.make_stream(b"q " + body + b" Q " + copy)
        pdf.save(folder / "fake-bold.pdf")
        made["fake-bold"] = folder / "fake-bold.pdf"
    return made


def _lines(path: Path) -> list[str]:
    with pdfium.PdfDocument(path) as doc:
        return [line.text for line in page_lines(doc[0], 1)]


def _words(path: Path) -> list[str]:
    with pdfplumber.open(path) as plumber:
        return [w[0] for w in PlumberPage.from_page(plumber.pages[0], words=True).words]


def test_a_page_drawn_twice_reads_once(pages):
    assert _lines(pages["fake-bold"]) == _lines(pages["clean"])
    assert _words(pages["fake-bold"]) == _words(pages["clean"])


def _one_page(path: Path, content: bytes) -> Path:
    pdf = pikepdf.new()
    page = pdf.add_blank_page(page_size=(612, 792))
    page.Resources = pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=pdf.make_indirect(
        pikepdf.Dictionary(Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1,
                           BaseFont=pikepdf.Name.Helvetica))))
    page.Contents = pdf.make_stream(content)
    pdf.save(path)
    return path


HEADING = b"BT /F1 12 Tf 72 700 Td (Heading) Tj ET"


def _content(path: Path) -> PlumberPage:
    with pdfplumber.open(path) as plumber:
        return PlumberPage.from_page(plumber.pages[0], words=True)


def test_an_artifact_copy_drawn_first_keeps_the_tagged_text(tmp_path):
    content = _content(_one_page(tmp_path / "artifact-first.pdf", b"/Artifact BMC " + HEADING
                                 + b" EMC /H1 <</MCID 0>> BDC " + HEADING + b" EMC"))
    assert content.summary([0])[1] == "Heading"
    assert [w[0] for w in content.words] == ["Heading"]


