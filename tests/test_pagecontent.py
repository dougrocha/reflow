"""PageContent.from_page reads pdfminer's layout directly; it must give what pdfplumber's dicts give."""

from pathlib import Path

import pdfplumber
import pikepdf
import pytest
from conftest import make_tagged_pdf
from pikepdf import Dictionary, Name

from reflow.extract.pagecontent import PageContent

FW9 = Path(__file__).resolve().parent.parent / "samples" / "fw9.pdf"


def same_content(path: Path, pages: range) -> list[PageContent]:
    found = []
    with pdfplumber.open(path) as plumber:
        for n in pages:
            page = plumber.pages[n - 1]
            lean = PageContent.from_page(page, words=True)
            dicts = PageContent._from_objects(page, True)
            assert lean.chars, f"page {n} has no tagged chars to compare"
            assert (lean.total, lean.chars, lean.graphics, lean.words) == \
                   (dicts.total, dicts.chars, dicts.graphics, dicts.words)
            found.append(lean)
    return found


def reboxed(source: Path, target: Path, **page_keys) -> Path:
    with pikepdf.open(source) as pdf:
        for page in pdf.pages:
            for key, value in page_keys.items():
                page.obj[f"/{key}"] = pikepdf.Array(value) if isinstance(value, list) else value
        pdf.save(target)
    return target


@pytest.fixture(scope="module")
def tagged(tmp_path_factory):
    return make_tagged_pdf(tmp_path_factory.mktemp("lean") / "tagged.pdf")


def test_tagged_chars_and_figure_match_the_dicts(tagged):
    same_content(tagged, range(1, 3))


def test_a_media_box_that_does_not_start_at_the_origin(tagged, tmp_path):
    same_content(reboxed(tagged, tmp_path / "offset.pdf", MediaBox=[10, 20, 622, 812]),
                 range(1, 3))


def test_a_rotated_page(tagged, tmp_path):
    same_content(reboxed(tagged, tmp_path / "turned.pdf", Rotate=90), range(1, 3))


def test_a_real_form():
    same_content(FW9, range(1, 3))


def test_one_marked_content_id_with_rects_and_an_image(tmp_path):
    pdf = pikepdf.new()
    font = pdf.make_indirect(Dictionary(Type=Name.Font, Subtype=Name.Type1,
                                        BaseFont=Name.Helvetica))
    image = pikepdf.Stream(pdf, bytes(100 * 50), Type=Name.XObject, Subtype=Name.Image,
                           Width=100, Height=50, ColorSpace=Name.DeviceGray,
                           BitsPerComponent=8)
    page = pdf.add_blank_page(page_size=(612, 792))
    page.Resources = Dictionary(Font=Dictionary(F1=font), XObject=Dictionary(Im0=image))
    page.Contents = pdf.make_stream(
        b"/P << /MCID 0 >> BDC BT /F1 12 Tf 72 700 Td (Caption) Tj ET EMC\n"
        b"/Figure << /MCID 1 >> BDC 10 10 40 40 re f q 100 0 0 50 72 500 cm /Im0 Do Q "
        b"200 200 30 30 re f EMC\n")
    path = tmp_path / "mixed.pdf"
    pdf.save(path)
    (content,) = same_content(path, range(1, 2))
    assert len(content.graphics[1]) == 3
