"""The boxes of a page do not depend on what the process read or rendered before it (issue #69).

A font that is not embedded and has no stock name is drawn with one of pdfium's two generic
multiple-master faces, which every document of the process shares, and a render leaves the
face's coordinates where its last glyph put them. The advance of a character is read from the
face when the page's content is parsed, so the right edge of a box depended on which pages the
worker had rendered since it started: ids, which hash the box, changed between `--jobs 3` runs.

The pages here use such fonts (no /Widths, so pdfium reads the advances from its face) and every
fourth page is a picture, which extraction renders. A run reads other chunks first, in a pool of
one worker, the way a pool's worker does."""

import pikepdf
import pytest
from pikepdf import Dictionary, Name

from reflow.extract import pdfiumstate
from reflow.extract.parallel import extract_chunk, make_pool

PAGES = 8
WORDS = ("the of and to in is that for it as with was on be by at this from or an are not have "
         "had which his but all can their one more said would there each she how time them").split()


def _font(pdf, name: str, flags: int):
    desc = pdf.make_indirect(Dictionary(
        Type=Name.FontDescriptor, FontName=Name("/" + name), Flags=flags,
        FontBBox=[-100, -200, 1100, 900], ItalicAngle=0, Ascent=900, Descent=-200,
        CapHeight=700, StemV=80))
    return pdf.make_indirect(Dictionary(
        Type=Name.Font, Subtype=Name.TrueType, BaseFont=Name("/" + name),
        Encoding=Name.WinAnsiEncoding, FontDescriptor=desc))


def _text(page: int, line: int) -> str:
    """Words and made-up tokens, so a page meets character codes that no page before it did."""
    return " ".join(
        WORDS[(page * 7 + line * 3 + k * 5) % len(WORDS)] if k % 3 else
        "".join(chr(65 + (page * 11 + line * 5 + k * 3 + j * 7) % 58) for j in range(4))
        for k in range(8))


@pytest.fixture(scope="module")
def generic_pdf(tmp_path_factory):
    pdf = pikepdf.new()
    fonts = Dictionary(F1=_font(pdf, "ZzzSerif", 34), F2=_font(pdf, "ZzzSerif-Bold", 34 | 0x40000),
                       F3=_font(pdf, "ZzzSans", 32))
    image = pikepdf.Stream(pdf, bytes([200, 210, 220] * 64 * 64), Type=Name.XObject,
                           Subtype=Name.Image, Width=64, Height=64,
                           ColorSpace=Name.DeviceRGB, BitsPerComponent=8)
    for p in range(1, PAGES + 1):
        ops, resources = [], Dictionary(Font=fonts)
        if p % 4 == 0:   # a picture over the page: extraction renders it (extract.scan)
            resources.XObject = Dictionary(Im1=image)
            ops.append("q 612 0 0 792 0 0 cm /Im1 Do Q")
        for line in range(20):
            ops.append(f"BT /{('F1', 'F1', 'F2', 'F3')[line % 4]} {9 + line % 3} Tf "
                        f"54 {740 - 24 * line} Td ({_text(p, line)}) Tj ET")
        pdf.pages.append(pikepdf.Page(pdf.make_indirect(Dictionary(
            Type=Name.Page, MediaBox=[0, 0, 612, 792], Resources=resources,
            Contents=pdf.make_stream("\n".join(ops).encode())))))
    path = tmp_path_factory.mktemp("generic") / "generic.pdf"
    pdf.save(path)
    return path


def _boxes(pages):
    return {p.number: [(line.text, line.bbox) for line in p.lines] for p in pages}


def _run(path, *chunks):
    """What a pool's one worker gives for the last of these chunks after reading the others."""
    pool = make_pool(1)
    try:
        results = [pool.submit(extract_chunk, path, first, last).result()
                   for first, last in chunks]
    finally:
        pool.shutdown()
    return _boxes(results[-1][0])


@pytest.mark.slow
def test_a_chunks_boxes_do_not_depend_on_the_chunks_the_worker_read_before(generic_pdf):
    alone = _run(generic_pdf, (5, 8))
    after = _run(generic_pdf, (1, 4), (5, 8))
    assert after[6] and alone[6]
    assert after == alone


@pytest.mark.slow
def test_a_pages_boxes_do_not_depend_on_the_pages_rendered_before_it_in_the_chunk(generic_pdf):
    alone = _run(generic_pdf, (5, 8))
    # Page 4 is a picture: the chunk renders it first, and pages 5 to 8 are read after
    chunk = _run(generic_pdf, (4, 8))
    assert {n: chunk[n] for n in (5, 6, 7, 8)} == alone


@pytest.mark.slow
def test_a_worker_starts_pdfium_over_when_nothing_is_open():
    pool = make_pool(1)
    try:
        assert pool.submit(pdfiumstate.fresh_start).result() is True
    finally:
        pool.shutdown()


def test_pdfium_is_left_alone_while_a_document_is_open(generic_pdf):
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(generic_pdf)
    try:
        assert pdfiumstate.fresh_start(lock=_Held()) is False
        assert len(doc) == PAGES   # still usable
    finally:
        doc.close()


class _Held:
    """A stand-in for the process's pdfium lock."""
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False
