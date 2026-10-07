"""Synthetic PDF fixtures built with pikepdf, so tests don't depend on binary files."""

from pathlib import Path

import pikepdf
import pytest
from pikepdf import Dictionary, Name

LETTER = (612, 792)


def make_pdf(path: Path, pages: list[str], *, title=None, lang=None, tagged=False,
             password=None) -> Path:
    """Each entry in `pages` is "text", "scan", "scan+text" or "empty"."""
    pdf = pikepdf.new()
    font = pdf.make_indirect(Dictionary(Type=Name.Font, Subtype=Name.Type1,
                                        BaseFont=Name.Helvetica))
    image = pikepdf.Stream(pdf, bytes(100 * 100), Type=Name.XObject, Subtype=Name.Image,
                           Width=100, Height=100, ColorSpace=Name.DeviceGray,
                           BitsPerComponent=8)
    for kind in pages:
        page = pdf.add_blank_page(page_size=LETTER)
        page.Resources = Dictionary(Font=Dictionary(F1=font),
                                    XObject=Dictionary(Im0=image))
        ops = b""
        if kind.startswith("scan"):
            ops += b"q 612 0 0 792 0 0 cm /Im0 Do Q\n"
        if kind in ("text", "scan+text"):
            ops += b"BT /F1 12 Tf 72 720 Td (Hello accessible world) Tj ET\n"
        page.Contents = pdf.make_stream(ops)

    if title:
        pdf.docinfo["/Title"] = title
    if lang:
        pdf.Root.Lang = lang
    if tagged:
        pdf.Root.MarkInfo = Dictionary(Marked=True)
    encryption = pikepdf.Encryption(user=password, owner="owner") if password else False
    pdf.save(path, encryption=encryption)
    return path


FONTS = {"R": "Helvetica", "B": "Helvetica-Bold", "I": "Helvetica-Oblique"}


def make_text_pdf(path: Path, pages: list[list[tuple]], size=LETTER) -> Path:
    """Each page is a list of (x, top, font_size, text) or (x, top, font_size, text, style),
    with style "R", "B" or "I". `top` is measured from the top of the page, like the model.
    """
    pdf = pikepdf.new()
    fonts = Dictionary({
        f"/F{k}": pdf.make_indirect(Dictionary(Type=Name.Font, Subtype=Name.Type1,
                                               BaseFont=Name("/" + base),
                                               Encoding=Name.WinAnsiEncoding))
        for k, base in FONTS.items()
    })
    for items in pages:
        page = pdf.add_blank_page(page_size=size)
        page.Resources = Dictionary(Font=fonts)
        ops = []
        for x, top, pt, text, *style in items:
            baseline = size[1] - top - pt  # place the glyph box roughly at `top`
            escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            ops.append(f"BT /F{style[0] if style else 'R'} {pt} Tf {x} {baseline} Td "
                       f"({escaped}) Tj ET")
        page.Contents = pdf.make_stream("\n".join(ops).encode("cp1252"))
    pdf.save(path)
    return path


@pytest.fixture
def mixed_pdf(tmp_path):
    return make_pdf(tmp_path / "mixed.pdf", ["text", "scan", "scan+text", "empty"],
                    title="Annual Report", lang="en-US")


@pytest.fixture
def bare_pdf(tmp_path):
    return make_pdf(tmp_path / "bare.pdf", ["text"])
