"""OCR corruption stays readable without becoming heading or Contents navigation."""

import pytest

from reflow.analyze.blocks import Block
from reflow.analyze.headings import heading_decision
from reflow.analyze.layout import analyze
from reflow.extract import Line, PageContent
from reflow.model import Role, Source


def line(top, text, *, size=10, ocr=True, unicode_errors=0):
    # An OCR box is as tall as its glyphs: a box of the body's height holds body text, whatever
    # size OCR gave it (see rhythm.snap_ocr_sizes).
    return Line(1, (72, top, 500, top + size), text, size, False, False, "Helvetica",
                ocr=ocr, unicode_errors=unicode_errors)


def classify(text, *, ocr=True, unicode_errors=0, images=()):
    lines = [line(100, text, size=16, ocr=ocr, unicode_errors=unicode_errors)]
    lines += [line(150 + i * 14, "The body text explains the requirements of this document.",
                   ocr=ocr) for i in range(8)]
    page = PageContent(1, 612, 792, lines, list(images))
    nodes = analyze([page])
    return next(n for parent in nodes for n in parent.walk()
                if n.bbox and n.bbox[1] == 100 and n.text)


@pytest.mark.parametrize("text", ["AKey A", "8USINESS NAfvtE", "8USINES3 NAfvtE",
                                 "S |20 /s", "teU stories", "6'17 #i 5"])
def test_ocr_noise_is_a_low_confidence_paragraph(text):
    node = classify(text)
    assert node.role == Role.P
    assert node.source == Source.OCR
    assert node.confidence < 0.4
    assert "OCR" in " ".join(node.attrs["why"])


@pytest.mark.parametrize("text", ["Annual Report", "BUSINESS NAME", "2025 Tax Changes",
                                 "Form W-9", "3D Printing", "École primaire", "日本語"])
def test_clean_ocr_can_still_be_a_heading(text):
    assert classify(text).role == Role.H2


def test_a_noisy_line_in_a_wrapped_ocr_heading_prevents_promotion():
    block = Block([line(100, "Annual Report", size=16),
                   line(112, "teU stories", size=16)])
    assert heading_decision(block, 10, [block])[0] is None


def test_unmapped_ocr_characters_prevent_heading_promotion():
    assert classify("Annual Report", unicode_errors=1).role == Role.P


def test_ocr_noise_is_not_promoted_to_a_contents_entry():
    node = classify("teU stories .......... 12")
    assert node.role == Role.P
    assert node.attrs.get("contents") is None
    assert node.confidence < 0.4


def test_clean_ocr_contents_entry_is_preserved():
    node = classify("Annual Report .......... 12")
    assert node.role == Role.LI
    assert node.text == "Annual Report"
    assert node.attrs["contents"] is True


def test_born_digital_mixed_case_headings_are_unchanged():
    assert classify("LaTeX and OpenType", ocr=False).role == Role.H2


def test_visible_ocr_on_a_page_sized_scan_is_checked():
    node = classify("Discover objects that teU stories", ocr=False,
                    images=[(0, 0, 612, 792)])
    assert node.role == Role.P
    assert node.source == Source.OCR
    assert node.confidence < 0.4


def test_a_small_image_does_not_make_born_digital_text_ocr():
    assert classify("LaTeX and OpenType", ocr=False,
                    images=[(0, 0, 100, 100)]).role == Role.H2
