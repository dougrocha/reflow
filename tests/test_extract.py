import math
import random

import numpy as np
import pikepdf
import pytest
from pikepdf import Dictionary, Name
from PIL import Image

from conftest import make_text_pdf
from reflow.extract.chars import Char
from reflow.extract.lines import SOFT_HYPHEN
from reflow.extract.pages import extract_pages
from reflow.extract.rtl import logical_order
from reflow.extract.text import FLAT_SPREAD, _flat, lines_from_chars
from testkit import line_texts


def starts_new_line(cur, c):
    """Whether `c`, coming after the characters `cur` of one line, begins a line of its own."""
    return len(lines_from_chars([*cur, c], 1)) > 1


def one_line(chars):
    [line] = lines_from_chars(chars, 1)
    return line


def lines_of(tmp_path, items):
    [page] = extract_pages(make_text_pdf(tmp_path / "t.pdf", [items]))
    return page.lines


def test_line_text_size_and_style(tmp_path):
    heading, body, note = lines_of(tmp_path, [
        (72, 72, 18, "Annual Report", "B"),
        (72, 110, 10, "The year in review."),
        (72, 130, 10, "See appendix", "I"),
    ])
    assert (heading.text, heading.size, heading.bold) == ("Annual Report", 18, True)
    assert (body.text, body.size, body.bold, body.italic) == ("The year in review.", 10, False, False)
    assert note.italic
    assert heading.page == 1


def test_columns_side_by_side_are_separate_lines(tmp_path):
    lines = lines_of(tmp_path, [
        (72, 100, 10, "Left column text"),
        (320, 100, 10, "Right column text"),
    ])
    assert sorted(l.text for l in lines) == ["Left column text", "Right column text"]


def test_a_colon_or_mark_drawn_against_an_rtl_letter_has_no_space_before_it():
    # az-hca-nondiscrim-multilang p3: pdfium reports "تنبيه :" and "مجان ًا". The colon and the
    # fathatan are runs of their own, drawn against the letter before them.
    def char(ch, x0, x1, run, space=False):
        return Char(ch, x0, 100, x1, 110, 10, False, False, "Arial", space, False, False, run)

    chars = [char("ب", 105, 110, 1), char("ه", 100, 105, 1), char(":", 97, 100.1, 2, True),
             char("ن", 80, 85, 3, True), char("\u064b", 81, 84, 4, True)]
    logical_order(chars)
    assert "".join(c.ch for c in chars) == "به:ن\u064b"
    assert [c.space_before for c in chars] == [False, False, False, True, False]


def _ocr_chars(text, x, top=100.0, step=5.0, invisible=True):
    """Characters of `text`, one `step` wide each, from `x`; invisible ones are OCR."""
    return [Char(ch, x + i * step, top, x + (i + 1) * step, top + 10, 10, False, False, "OCR",
                  False, False, False, 1, invisible=invisible) for i, ch in enumerate(text)]


def test_ocr_text_that_jumps_back_across_the_row_starts_a_new_line():
    cell = _ocr_chars("Length", 400)
    assert starts_new_line(cell, _ocr_chars("T", 134)[0])
    assert not starts_new_line(cell, _ocr_chars("s", 430)[0])  # the next letter


def test_line_end_hyphen_becomes_soft_hyphen(tmp_path):
    first, second = lines_of(tmp_path, [(72, 100, 10, "residual learn-"),
                                        (72, 114, 10, "ing framework")])
    assert first.text == "residual learn" + SOFT_HYPHEN
    assert second.text == "ing framework"


def test_objects_inside_form_xobjects_use_page_coordinates(tmp_path):
    # An image drawn inside a form XObject that is scaled 2x and moved to (100, 200).
    pdf = pikepdf.new()
    image = pikepdf.Stream(pdf, bytes(4), Type=Name.XObject, Subtype=Name.Image, Width=2,
                           Height=2, ColorSpace=Name.DeviceGray, BitsPerComponent=8)
    form = pikepdf.Stream(pdf, b"q 100 0 0 100 0 0 cm /Im0 Do Q", Type=Name.XObject,
                          Subtype=Name.Form, BBox=[0, 0, 100, 100],
                          Resources=Dictionary(XObject=Dictionary(Im0=image)))
    page = pdf.add_blank_page(page_size=(612, 792))
    page.Resources = Dictionary(XObject=Dictionary(Fm0=form))
    page.Contents = pdf.make_stream(b"q 2 0 0 2 100 200 cm /Fm0 Do Q")
    path = tmp_path / "form.pdf"
    pdf.save(path)

    [content] = extract_pages(path)
    # page space x 100..300, y 200..400 → top-left: top = 792 - 400, bottom = 792 - 200
    assert content.images == [(100, 392, 300, 592)]


def test_font_size_includes_text_matrix_scale(tmp_path):
    # "1 Tf" scaled 10x by Tm, as many report generators write it.
    pdf = pikepdf.new()
    font = pdf.make_indirect(Dictionary(Type=Name.Font, Subtype=Name.Type1,
                                        BaseFont=Name.Helvetica))
    page = pdf.add_blank_page(page_size=(612, 792))
    page.Resources = Dictionary(Font=Dictionary(F1=font))
    page.Contents = pdf.make_stream(b"BT /F1 1 Tf 10 0 0 10 72 700 Tm (9525 E Old Spanish Trail) Tj ET")
    path = tmp_path / "tm.pdf"
    pdf.save(path)
    [content] = extract_pages(path)
    [line] = content.lines
    assert line.size == 10
    assert line.text == "9525 E Old Spanish Trail"


def test_sheared_text_is_not_rotated(tmp_path):
    # Fake-italic headings drawn with a skewed text matrix, as in the AZ Blue directories.
    # pdfium reports a char angle for the shear; the lines must still split per row.
    pdf = pikepdf.new()
    font = pdf.make_indirect(Dictionary(Type=Name.Font, Subtype=Name.Type1,
                                        BaseFont=Name.Helvetica))
    page = pdf.add_blank_page(page_size=(612, 792))
    page.Resources = Dictionary(Font=Dictionary(F1=font))
    page.Contents = pdf.make_stream(
        b"BT /F1 1 Tf 14 0 4.2 14 72 700 Tm (FAMILY NURSE) Tj ET\n"
        b"BT /F1 1 Tf 14 0 4.2 14 72 684 Tm (PRACTITIONER) Tj ET")
    path = tmp_path / "sheared.pdf"
    pdf.save(path)
    [content] = extract_pages(path)
    assert [(l.text, l.rotated) for l in content.lines] == [("FAMILY NURSE", False),
                                                           ("PRACTITIONER", False)]


def _page_with_font(tmp_path, base_font, ops, flags=None, angle=None):
    """One page with font F1 (non-embedded, optionally with a descriptor) and `ops`."""
    pdf = pikepdf.new()
    font = Dictionary(Type=Name.Font, Subtype=Name.TrueType, BaseFont=Name("/" + base_font),
                      Encoding=Name.WinAnsiEncoding)
    if flags is not None:
        font.FontDescriptor = pdf.make_indirect(Dictionary(
            Type=Name.FontDescriptor, FontName=Name("/" + base_font), Flags=flags,
            FontBBox=[0, -200, 1000, 900], ItalicAngle=angle, Ascent=900, Descent=-200,
            CapHeight=700, StemV=80))
    page = pdf.add_blank_page(page_size=(612, 792))
    page.Resources = Dictionary(Font=Dictionary(F1=pdf.make_indirect(font)))
    page.Contents = pdf.make_stream(ops)
    path = tmp_path / "font.pdf"
    pdf.save(path)
    [content] = extract_pages(path)
    return content.lines


def test_tracked_text_is_not_split_into_characters(tmp_path):
    # 16 pt of letter spacing on 8 pt type: every gap is wider than 1.5 font sizes, but the
    # run's own spacing is the norm, so the heading stays one line.
    [line] = _page_with_font(tmp_path, "Helvetica",
                             b"BT /F1 8 Tf 16 Tc 72 700 Td (Schedule A Form 1040) Tj ET")
    assert line.text == "Schedule A Form 1040"


def _raw_pdf(tmp_path, ops):
    """One page with the given content-stream operators, in Helvetica as /F1."""
    pdf = pikepdf.new()
    page = pdf.add_blank_page(page_size=(612, 792))
    font = pdf.make_indirect(Dictionary(Type=Name.Font, Subtype=Name.Type1,
                                        BaseFont=Name.Helvetica))
    page.Resources = Dictionary(Font=Dictionary(F1=font))
    page.Contents = pdf.make_stream("\n".join(ops).encode("latin-1"))
    path = tmp_path / "raw.pdf"
    pdf.save(path)
    return path


def test_a_word_space_between_runs_of_differing_style_is_kept(tmp_path):
    # "of" and "Loan" are separate text objects 1.1 pt apart: 0.17 em at 6.5 pt, a word space
    # that the run boundary swallowed. The words stay apart.
    assert line_texts(_raw_pdf(tmp_path, [
        "BT /F1 6.5 Tf 72 700 Td (of) Tj ET",
        "BT /F1 6.5 Tf 78.52 700 Td (Loan) Tj ET"])) == ["of Loan"]


def _runs(pieces, size=6.8, x=72.0, step=4.5):
    """The text of a line of runs, each (text, gap before it in points), its letters `step` wide."""
    chars = []
    for run, (text, gap) in enumerate(pieces):
        x += gap
        for ch in text:
            chars.append(Char(ch, x, 100, x + step, 100 + size, size, False, False, "Arial", False,
                              False, False, run))
            x += step
    return one_line(chars).text


def test_a_word_set_glyph_by_glyph_keeps_its_letters_together():
    # The dental claim form sets "POLICYHOLDER" in runs of a letter or two. Some runs touch, so
    # the letters are placed one by one, and gaps of 0.18 em between the others are the error
    # of the glyph boxes, not word spaces (it read "POL ICY HOL DER").
    assert _runs([("PO", 0), ("L", 0.1), ("IC", 1.2), ("Y", 0.05), ("HO", 1.2), ("L", 0.1),
                  ("DER", 1.2)]) == "POLICYHOLDER"


def test_ocr_run_boxes_do_not_add_spaces_inside_words(tmp_path):
    # OCR can position a word's letters in separate invisible runs with inaccurate gaps.
    assert line_texts(_raw_pdf(tmp_path, [
        "72 701 25 1.5 re f",   # the scan's ink the words were read from
        "BT 3 Tr /F1 6.5 Tf 72 700 Td (B) Tj ET",
        "BT 3 Tr /F1 6.5 Tf 77.3755 700 Td (ecause) Tj ET"])) == ["Because"]


def test_a_raised_letter_stays_attached_to_its_abbreviation(tmp_path):
    assert line_texts(_raw_pdf(tmp_path, [
        "BT /F1 9 Tf 72 700 Td (LPG) Tj ET",
        "BT /F1 6 Tf 91.375 703 Td (i) Tj ET"])) == ["LPGi"]


def test_tiny_hidden_text_is_dropped_next_to_visible_text(tmp_path):
    # p17 page 94 repeats publication numbers at 0.01 pt in white beside the real ones.
    path = _raw_pdf(tmp_path, [
        "BT /F1 10 Tf 72 700 Td (Publication 501) Tj ET",
        "BT /F1 0.01 Tf 1 1 1 rg 258 600 Td (501) Tj ET",
    ])
    assert line_texts(path) == ["Publication 501"]


def test_a_page_of_only_tiny_text_keeps_it(tmp_path):
    path = _raw_pdf(tmp_path, ["BT /F1 0.01 Tf 258 600 Td (501) Tj ET"])
    assert "".join(line_texts(path)).replace(" ", "") == "501"


def test_ocr_text_layer_over_an_image_that_shows_nothing_is_kept(tmp_path):
    # A scan's OCR layer is invisible (render mode 3) and is the only text on the page: when its
    # image renders as nothing (one pdfium cannot draw), the layer stays.
    path = _raw_pdf(tmp_path, ["q 612 0 0 792 0 0 cm BI /W 1 /H 1 /CS /G /BPC 8 ID \xff EI Q",
                               "BT 3 Tr /F1 10 Tf 72 700 Td (Scanned page text) Tj ET"])
    assert line_texts(path) == ["Scanned page text"]


def test_invisible_mode_3_text_beside_visible_text_is_kept(tmp_path):
    # Render mode alone is not evidence: an OCR layer over the scan's ink (here a drawn stroke
    # under the words) is the page's text.
    path = _raw_pdf(tmp_path, [
        "BT /F1 10 Tf 72 700 Td (Visible) Tj ET",
        "72 683 50 1.5 re f",
        "BT 3 Tr /F1 10 Tf 72 680 Td (Hidden OCR) Tj ET",
    ])
    assert sorted(line_texts(path)) == ["Hidden OCR", "Visible"]
    [page] = extract_pages(path)
    assert {line.text: line.ocr for line in page.lines} == {"Hidden OCR": True,
                                                         "Visible": False}


def test_invisible_text_over_nothing_is_dropped(tmp_path):
    # #321: a line in render mode 3 on a blank spot of a page that shows other things is text no
    # reader sees (a hidden instruction), not an OCR layer.
    path = _raw_pdf(tmp_path, [
        "BT /F1 10 Tf 72 700 Td (Visible) Tj ET",
        "BT 3 Tr /F1 10 Tf 72 600 Td (Quartz zebra mandolin) Tj ET",
    ])
    assert line_texts(path) == ["Visible"]


@pytest.mark.parametrize("at", ["-10 600", "600 600", "300 -3", "300 786"],
                         ids=["left", "right", "bottom", "top"])
def test_white_text_across_the_edge_of_a_white_page_is_dropped(tmp_path, at):
    # Its box reaches past the render; only the part on the page is looked at (a crop past the
    # image would be padded with black and read as something showing).
    path = _raw_pdf(tmp_path, ["BT /F1 10 Tf 72 700 Td (Visible) Tj ET",
                               f"BT /F1 10 Tf 1 1 1 rg {at} Td (Quartz) Tj ET"])
    assert line_texts(path) == ["Visible"]


@pytest.mark.parametrize("mode", ["L", "RGB"])
def test_a_patch_is_flat_up_to_the_spread_in_each_channel(mode):
    bands = len(mode)
    for band in range(bands):
        for spread, flat in ((FLAT_SPREAD, True), (FLAT_SPREAD + 1, False)):
            image = Image.new(mode, (3, 2), (100, 100, 100)[:bands] if bands > 1 else 100)
            pixel = [100] * bands
            pixel[band] += spread
            image.putpixel((2, 1), tuple(pixel) if bands > 1 else pixel[0])
            assert _flat(image) is flat


def test_a_patch_without_pixels_is_flat():
    page = Image.new("RGB", (4, 4), (255, 255, 255))
    assert _flat(page.crop((2, 0, 2, 4))) and _flat(page.crop((0, 3, 4, 3)))


def test_flat_gives_the_answers_numpy_gave():
    random_ = random.Random(0)
    answers = set()
    for _ in range(500):
        shape = (random_.randrange(1, 6), random_.randrange(1, 6), 3)
        spread = random_.randrange(2 * FLAT_SPREAD)
        pixels = np.array([random_.randrange(100, 101 + spread) for _ in range(math.prod(shape))],
                          dtype=np.uint8).reshape(shape)
        up, left = random_.randrange(shape[0]), random_.randrange(shape[1])
        patch = pixels[up:, left:].reshape(-1, 3)
        flat = int((patch.max(axis=0) - patch.min(axis=0)).max()) <= FLAT_SPREAD
        assert _flat(Image.fromarray(pixels).crop((left, up, shape[1], shape[0]))) is flat
        answers.add(flat)
    assert answers == {True, False}


def _table_cells(path):
    from reflow.extract.tables.ruled import find_tables

    [table] = find_tables(path, [1])[1]
    return [c for row in table.rows for c in row if c]


_GRID = " ".join(f"{x} 500 m {x} 600 l S" for x in (100, 250, 400)) + " " + \
    " ".join(f"100 {y} m 400 {y} l S" for y in (500, 550, 600))


def test_a_ruled_table_keeps_a_visible_letter_where_a_hidden_one_starts(tmp_path):
    path = _raw_pdf(tmp_path, [
        _GRID, "BT /F1 10 Tf 110 570 Td (Name) Tj ET", "BT /F1 10 Tf 260 570 Td (Value) Tj ET",
        "BT /F1 10 Tf 110 520 Td (Alpha) Tj ET", "BT /F1 10 Tf 260 520 Td (Beta) Tj ET",
        "BT /F1 0.5 Tf 110 520 Td (Quartz) Tj ET"])
    assert "Alpha" in _table_cells(path)


def test_text_on_a_page_rotated_by_rotate_reads_upright_as_displayed(tmp_path):
    # /Rotate 90 turns the page clockwise: text written up the portrait sheet (a 90° baseline) is
    # upright on screen, so it is an ordinary line of the displayed landscape page.
    path = _rotatable_pdf(tmp_path, "rot90.pdf",
                          b"BT /F1 10 Tf 0 1 -1 0 100 600 Tm (Displayed upright) Tj ET", rotate=90)
    [content] = extract_pages(path)
    assert (content.width, content.height) == (792, 612)
    [line] = content.lines
    assert line.text == "Displayed upright" and not line.rotated
    assert 90 <= line.top <= 115 and line.x0 > 150


def _rotatable_pdf(tmp_path, name, ops, rotate=0):
    pdf = pikepdf.new()
    font = pdf.make_indirect(Dictionary(Type=Name.Font, Subtype=Name.Type1,
                                        BaseFont=Name.Helvetica))
    page = pdf.add_blank_page(page_size=(612, 792))
    page.Resources = Dictionary(Font=Dictionary(F1=font))
    if rotate:
        page.Rotate = rotate
    page.Contents = pdf.make_stream(ops)
    path = tmp_path / name
    pdf.save(path)
    return path


def test_text_written_up_the_page_is_rotated_rows(tmp_path):
    # Two rows of upward text side by side: each is a line of its own, reading upward (turn 1).
    path = _rotatable_pdf(tmp_path, "sideways.pdf",
                          b"BT /F1 8 Tf 0 1 -1 0 300 100 Tm (first row of words) Tj ET\n"
                          b"BT /F1 8 Tf 0 1 -1 0 310 100 Tm (second row of words) Tj ET")
    [content] = extract_pages(path)
    rows = sorted((l for l in content.lines if l.rotated), key=lambda l: l.x0)
    assert [(l.text, l.turn) for l in rows] == [("first row of words", 1),
                                                ("second row of words", 1)]


def _raised_line(text, raised):
    """A line of 10 pt `text` whose characters at the indexes in `raised` are 6 pt and raised."""
    chars = []
    for i, ch in enumerate(text):
        small = i in raised
        chars.append(Char(ch, i * 5.0, 100 - (4 if small else 0), i * 5.0 + 5,
                           110 - (4 if small else 0), 6 if small else 10, False, False, "F",
                           False, False, False, 1))
    return one_line(chars)


def _marked(line):
    return [line.text[a:b] for a, b in line.sup]


def test_a_raised_letter_after_a_space_is_a_possible_marker():
    line = _raised_line("Some wordsa here", {10})
    assert _marked(line) == ["a"]


def _styled_line(text, bold_from=None):
    """A line of 10 pt `text`; the characters from index `bold_from` on are bold. Spaces are
    set as the gap before the next character, as the extractor does."""
    chars = []
    for i, ch in enumerate(text):
        if ch == " ":
            continue
        chars.append(Char(ch, i * 5.0, 100, i * 5.0 + 5, 110, 10,
                           bold_from is not None and i >= bold_from, False, "F",
                           text[i - 1] == " " if i else False, False, False, 1))
    return one_line(chars)


def test_runs_are_kept_only_where_the_style_changes():
    plain = _styled_line("hearing or denial of the appeal.")
    assert plain.runs == ()
    assert plain.edge_style("tail") == (False, False)
    assert plain.edge_style("head") == (False, False)

    text = "appeal. Do not"
    line = _styled_line(text, bold_from=len(text) - 6)
    assert [(r.start, r.end, r.bold) for r in line.runs] == [(0, 8, False), (8, 14, True)]
    assert line.bold is False
    assert line.edge_style("tail") == (True, False)
    assert line.edge_style("head") == (False, False)


def _actual_text_heading(tmp_path, gap: bytes) -> str:
    """The text of a heading set as the ADA dental claim form sets it: small capitals whose
    /ActualText is the lowercase word, the span's last capital drawn after a jump back to the
    line's start, then the rest of the word `gap` text-space units after it."""
    pdf = pikepdf.new()
    font = pdf.make_indirect(Dictionary(Type=Name.Font, Subtype=Name.Type1,
                                        BaseFont=Name.Helvetica))
    page = pdf.add_blank_page(page_size=(612, 792))
    page.Resources = Dictionary(Font=Dictionary(F1=font))
    page.Contents = pdf.make_stream(
        b"BT /F1 1 Tf 7 0 0 7 72 700 Tm (A) Tj ET\n"
        b"BT /Span << /ActualText (treat) >> BDC /F1 1 Tf 7 0 0 7 76.67 700 Tm (TREA) Tj "
        b"7 0 0 7 20 700 Tm 10.763 0 Td (T) Tj EMC ET\n"
        b"BT /F1 1 Tf 7 0 0 7 " + gap + b" 700 Tm (MENT) Tj ET")
    path = tmp_path / "actual.pdf"
    pdf.save(path)
    [content] = extract_pages(path)
    return " ".join(line.text for line in content.lines)


def test_a_glyph_given_to_actual_text_leaves_no_space_inside_its_word(tmp_path):
    # The last T of "TREAT" is drawn at x 95.34 and has no character of its own: pdfium spreads
    # "treat" over "TREA" and generates a space before "MENT", placed back at x 76.67.
    assert _actual_text_heading(tmp_path, b"99.62") == "AtreatMENT"


def test_a_currency_sign_drawn_after_its_figure_is_read_before_it(tmp_path):
    # A spreadsheet export draws each cell's "$" as an object of its own, after the figure on its
    # left, though it prints left of its own figure (audit p24: "8,426,474 $" for "$ 8,426,474").
    lines = lines_of(tmp_path, [(100, 100, 10, "8,426,474"), (86, 100, 10, "$"),
                                (200, 100, 10, "7,346,459"), (186, 100, 10, "$")])
    assert [l.text for l in lines] == ["$ 8,426,474", "$ 7,346,459"]
    assert 85 < lines[0].x0 < 88 and lines[0].x1 < 150


def test_figures_drawn_out_of_order_are_lines_of_their_own_with_their_tails_joined(tmp_path):
    # A spreadsheet export draws a row's second figure before its first, and the last digit of a
    # figure after the next cell's objects (audit p75: "6,634,958. 6,854,060.0", "$ 14,215,31 9").
    [first] = lines_of(tmp_path, [(100, 100, 10, "6,854,060.")])
    lines = lines_of(tmp_path, [(200, 100, 10, "6,634,958."), (100, 100, 10, "6,854,060."),
                                (first.x1, 100, 10, "0"), (300, 100, 10, "2,966,949.")])
    assert sorted((round(l.x0), l.text) for l in lines) == [
        (100, "6,854,060.0"), (200, "6,634,958."), (300, "2,966,949.")]


def _run_chars(text, x0, run, space=False):
    return [Char(ch, x0 + 5 * k, 100.0, x0 + 5 * (k + 1), 110.0, 10, False, False, "Arial",
                 space and k == 0, False, False, run) for k, ch in enumerate(text)]


def test_a_rotated_row_broken_at_every_glyph_keeps_its_word_spaces():
    # The arXiv margin stamp with one Tj per glyph (#324): pdfium breaks the rotated row after
    # every glyph and gives no space, so "2 Aug 2023" read "2Aug2023".
    def glyphs(text, bottom):  # read upward: each glyph sits 10 pt above the one before
        out = []
        for ch in text:
            if ch == " ":
                bottom -= 5
                continue
            out += [Char(ch, 14.0, bottom - 10, 37.0, bottom, 20, False, False, "Times",
                         False, False, True, None, angle=math.pi / 2), None]
            bottom -= 10
        return out

    assert one_line(glyphs("2 Aug 2023", 300.0)[:-1]).text == "2 Aug 2023"


def test_a_figure_drawn_after_the_na_on_its_right_is_a_cell_of_its_own():
    # Audit p85: the export draws a row's "N/A" (debt per capita) before the population figure on
    # its left, with no line break between them. Read as one line, the two cells were one:
    # "N/A 759,155".
    lines = lines_from_chars([*_run_chars("N/A", 300.0, 1), *_run_chars("759,155", 200.0, 2, True)], 1)
    assert sorted((round(l.x0), l.text) for l in lines) == [(200, "759,155"), (300, "N/A")]


def test_a_number_in_a_sentence_is_not_split(tmp_path):
    [line] = lines_of(tmp_path, [(100, 100, 10, "Costs 1,000 and 250 apply")])
    assert line.text == "Costs 1,000 and 250 apply"
