"""OCR corruption stays readable without becoming heading or Contents navigation."""

import pytest

from reflow.analyze.layout import analyze
from reflow.extract.lines import Line
from reflow.extract.ocrwords import GradedWord
from reflow.extract.pages import PageContent
from reflow.ingest.ocr_trust import Grade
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


@pytest.mark.parametrize("text", ["AKey A", "8USINESS NAfvtE", "S |20 /s", "teU stories", "6'17 #i 5"])
def test_ocr_noise_is_a_low_confidence_paragraph(text):
    node = classify(text)
    assert node.role == Role.P
    assert node.source == Source.OCR
    assert node.confidence < 0.4
    assert "OCR" in " ".join(node.attrs["why"])


def test_ocr_noise_is_not_promoted_to_a_contents_entry():
    node = classify("teU stories .......... 12")
    assert node.role == Role.P
    assert node.attrs.get("contents") is None
    assert node.confidence < 0.4


def test_born_digital_mixed_case_headings_are_unchanged():
    assert classify("LaTeX and OpenType", ocr=False).role == Role.H2


def test_visible_ocr_on_a_page_sized_scan_is_checked():
    node = classify("Discover objects that teU stories", ocr=False,
                    images=[(0, 0, 612, 792)])
    assert node.role == Role.P
    assert node.source == Source.OCR
    assert node.confidence < 0.4


# Graded OCR: the words of each line carry Tesseract's grade.


def graded(text, *grades):
    """`text`'s words graded, in order (READ where `grades` runs out)."""
    words = text.split()
    marks = list(grades) + [Grade.READ] * (len(words) - len(grades))
    return tuple(GradedWord((72 + 40 * i, 100, 100 + 40 * i, 116), w, w, 90 if g is Grade.READ
                            else 60, g, None, 1.0) for i, (w, g) in enumerate(zip(words, marks)))


def classify_graded(text, *grades, size=16, ocr_lines=True):
    lines = [line(100, text, size=size)]
    lines[0].grades = graded(text, *grades)
    for i in range(8):
        body = line(150 + i * 14, "The body text explains the requirements of this document.")
        body.grades = graded(body.text)
        lines.append(body)
    nodes = analyze([PageContent(1, 612, 792, lines, [])])
    return next(n for parent in nodes for n in parent.walk()
                if n.bbox and n.bbox[1] == 100 and n.text)


@pytest.mark.parametrize("size", [16, 40])
def test_a_graded_line_with_a_doubtful_word_is_no_heading_whatever_its_size(size):
    node = classify_graded("Annual King Report", Grade.READ, Grade.DOUBT, size=size)
    assert node.role == Role.P
    assert "OCR is unsure of the word ‘King’" in " ".join(node.attrs["why"])
    assert node.confidence > 0.4      # a doubtful word is not noise: the block keeps its weight


