"""Ligatures in the text layer: Unicode ligature code points, glyphs named by the font, and
the stray space pdfium reports inside a ligature's advance."""

import pikepdf
import pytest
from pikepdf import Dictionary, Name

from testkit import line_texts

# Codes in the test font: 1 is a ligature, 2 and 3 are letters, 32 is a space.
WIDTHS = [680, 500, 500] + [0] * 28 + [278]


def _cmap(pairs):
    """A ToUnicode CMap mapping each (code, UTF-16 hex) pair."""
    body = "".join(f"<{code:02X}> <{text}>\n" for code, text in pairs)
    return (f"/CIDInit /ProcSet findresource begin 12 dict begin begincmap\n"
            f"1 begincodespacerange <00> <FF> endcodespacerange\n"
            f"{len(pairs)} beginbfchar\n{body}endbfchar\nendcmap end end").encode()


def _pdf(tmp_path, ops, to_unicode=None, encoding=None, widths=WIDTHS):
    """One page with a non-embedded Helvetica as /F1, with the ligature widths above."""
    pdf = pikepdf.new()
    page = pdf.add_blank_page(page_size=(612, 792))
    font = Dictionary(Type=Name.Font, Subtype=Name.Type1, BaseFont=Name.Helvetica,
                      FirstChar=1, LastChar=32, Widths=widths)
    if to_unicode is not None:
        font.ToUnicode = pdf.make_stream(to_unicode)
    if encoding is not None:
        font.Encoding = encoding
    page.Resources = Dictionary(Font=Dictionary(F1=pdf.make_indirect(font)))
    page.Contents = pdf.make_stream(ops)
    path = tmp_path / "lig.pdf"
    pdf.save(path)
    return path


def test_a_unicode_ligature_code_point_is_written_as_its_letters(tmp_path):
    path = _pdf(tmp_path, b"BT /F1 10 Tf 72 700 Td (\x01\x02) Tj ET",
                to_unicode=_cmap([(1, "FB01"), (2, "0061")]))
    assert line_texts(path) == ["fia"]


def test_a_stray_space_inside_a_ligature_is_dropped(tmp_path):
    # The ligature glyph is 6.8 pt wide; the next glyph is moved back so the space starts
    # 3.42 pt into it, as in a font whose "fi" advance is narrower than its box.
    path = _pdf(tmp_path, b"BT /F1 10 Tf 72 700 Td [(\x01) 338 ( ) 0 (\x02\x03)] TJ ET",
                to_unicode=_cmap([(1, "00660069"), (2, "0061"), (3, "0062")]))
    assert line_texts(path) == ["fiab"]


def test_an_unmapped_glyph_the_font_names_as_a_ligature_reads_as_its_letters(tmp_path):
    # pdfium cannot map code 1 to Unicode; the font's /Differences names it f_f.
    encoding = Dictionary(Type=Name.Encoding, Differences=[1, Name("/f_f"), Name("/i")])
    path = _pdf(tmp_path, b"BT /F1 10 Tf 72 700 Td (\x02\x01) Tj ET", encoding=encoding)
    assert line_texts(path) == ["iff"]


def test_a_ligature_pdfium_reports_as_a_control_character_is_not_a_space(tmp_path):
    # Code 31 is named f_i; pdfium reports it as U+001F, which reads as a space.
    encoding = Dictionary(Type=Name.Encoding, Differences=[31, Name("/f_i"), Name("/x")])
    widths = [0] * 30 + [680, 278]  # code 31 is 6.8 pt wide, code 32 is 2.78 pt
    path = _pdf(tmp_path, b"BT /F1 10 Tf 72 700 Td (\x1f\x20) Tj ET", encoding=encoding,
                widths=widths)
    assert line_texts(path) == ["fix"]


@pytest.mark.parametrize("pair, logical", [
    ("06440627", "لا"),   # lam, alef: pdfium reports the letters in drawn order, alef first
    ("06440649", "لى"),   # lam, alef-maksura, as in the Arabic Hepatitis B handout
])
def test_a_joined_pair_in_one_box_reads_in_logical_order(tmp_path, pair, logical):
    path = _pdf(tmp_path, b"BT /F1 10 Tf 72 700 Td (\x01\x02) Tj ET",
                to_unicode=_cmap([(1, pair), (2, "0061")]))
    assert line_texts(path) == [logical + "a"]


