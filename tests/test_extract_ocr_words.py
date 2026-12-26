"""OCR word grades bound to the text layer they produced (extract.ocrwords)."""
import pikepdf
import pytest
from pikepdf import Array, Dictionary, Name

from reflow.extract.pages import extract_pages
from reflow.ingest.ocr_trust import Grade, PageGrade, Word, read_sidecar, write_sidecar

W, H = 612, 792
PX = 300 / 72   # the OCR image's pixels per point
# One word per line (x, top, size, text, grade), as OCR's invisible layer holds them.
WORDS = [(72, 100, 12, "Committee", Grade.READ), (72, 140, 12, "report", Grade.DOUBT),
         (72, 180, 12, "Signature", Grade.READ)]


# What maps the displayed page (bottom-left origin) onto the sheet under /Rotate: OCRmyPDF writes
# its layer to read upright as the page is displayed.
TURN = {0: "1 0 0 1 0 0", 90: f"0 1 -1 0 {W} 0", 180: f"-1 0 0 -1 {W} {H}"}


def invisible_pdf(path, pages, *, rotate=0, crop=None):
    """Pages of invisible (render mode 3) Helvetica words, `pages` a list of WORDS-like lists
    placed on the page as displayed."""
    pdf = pikepdf.new()
    font = pdf.make_indirect(Dictionary(Type=Name.Font, Subtype=Name.Type1,
                                        BaseFont=Name.Helvetica))
    height = W if rotate == 90 else H
    for words in pages:
        page = pdf.add_blank_page(page_size=(W, H))
        page.Resources = Dictionary(Font=Dictionary(F1=font))
        ops = [f"q {TURN[rotate]} cm"] + [
            f"BT 3 Tr /F1 {pt} Tf {x} {height - top - pt} Td ({text}) Tj ET"
            for x, top, pt, text, _ in words] + ["Q"]
        page.Contents = pdf.make_stream("\n".join(ops).encode())
        if rotate:
            page.Rotate = rotate
        if crop:
            page.CropBox = Array(crop)
    pdf.save(path)
    return path


def grade_for(page_no, lines, dropped=(), shift=0.0, size=(W, H)):
    """The PageGrade the plugin would write for these lines (their boxes from extraction), plus
    `dropped` UNREAD words at (x0, top, x1, bottom) points, every box moved down by `shift`."""
    words = []
    for line, (_, _, _, text, grade) in lines:
        x0, top, x1, bottom = line.bbox
        words.append(Word((round(x0 * PX), round((top + 1 + shift) * PX), round(x1 * PX),
                           round((bottom - 1 + shift) * PX)), text, 90 if grade is Grade.READ
                          else 60, grade, None, 1.0, layer_text=text))
    for box in dropped:
        words.append(Word(tuple(round(v * PX) for v in box), "#&%", 12, Grade.UNREAD, None, 1.0))
    return PageGrade(page_no, "redo", (round(size[0] * PX), round(size[1] * PX)), tuple(words))


def _pair(pdf, words=WORDS):
    """The page's extracted lines, each with the word of `words` that made it."""
    page = next(extract_pages(pdf, 1, 1))
    by_text = {w[3]: w for w in words}
    assert sorted(l.text for l in page.lines) == sorted(by_text)
    return [(l, by_text[l.text]) for l in page.lines]


def _graded(tmp_path, *, rotate=0, crop=None, shift=0.0, dropped=(), extra=()):
    pdf = invisible_pdf(tmp_path / "w.pdf", [WORDS], rotate=rotate, crop=crop)
    lines = _pair(pdf)
    size = (crop[2] - crop[0], crop[3] - crop[1]) if crop else (W, H)
    if rotate in (90, 270):
        size = size[::-1]
    grade = grade_for(1, lines, dropped, shift, size)
    grade = PageGrade(1, "redo", grade.image_px, grade.words + tuple(extra))
    write_sidecar(pdf, [grade])
    return next(extract_pages(pdf, 1, 1))


def test_a_current_sidecar_binds_every_word_to_its_line(tmp_path):
    page = _graded(tmp_path, dropped=[(300, 300, 360, 320)])
    assert page.words.status == "graded" and page.words.unmatched == ()
    assert [len(l.grades) for l in page.lines] == [1, 1, 1]
    assert [l.grades[0].grade for l in page.lines] == [Grade.READ, Grade.DOUBT, Grade.READ]
    (omitted,) = page.words.omitted
    assert omitted.line is None and omitted.bbox == pytest.approx((300, 300, 360, 320), abs=0.3)
    assert page.words.read_height is not None


@pytest.mark.parametrize("rotate, crop", [(180, None), (90, None), (0, [36, 36, 576, 756])],
                         ids=["rotate-180", "rotate-90", "crop-box"])
def test_turned_and_cropped_pages_bind_in_the_displayed_frame(tmp_path, rotate, crop):
    page = _graded(tmp_path, rotate=rotate, crop=crop)
    assert page.words.status == "graded"
    assert all([w.text for w in l.grades] == [l.text] for l in page.lines)


def specks(count):
    """Specks of ink OCR read as "|": the layer holds no such word where they stand."""
    return [Word((400 + 40 * n, 2000, 402 + 40 * n, 2002), "|", 66, Grade.DOUBT, None, 0.04,
                 layer_text="|") for n in range(count)]


def test_specks_read_as_marks_do_not_discard_the_words_grades(tmp_path):
    page = _graded(tmp_path, extra=specks(6))
    assert page.words.status == "partial" and len(page.words.unmatched) == 6
    assert [[w.grade for w in l.grades] for l in page.lines] == [
        [Grade.READ], [Grade.DOUBT], [Grade.READ]]


def test_marks_that_match_still_count_for_the_page(tmp_path):
    marks = [(72, 200 + 20 * n, 12, "=", Grade.DOUBT) for n in range(20)]
    pdf = invisible_pdf(tmp_path / "w.pdf", [WORDS + marks])
    lines = next(extract_pages(pdf, 1, 1)).lines
    words = {w[3]: w for w in WORDS + marks}
    grade = grade_for(1, [(line, words[line.text]) for line in lines])
    lost = Word((1200, 2500, 1300, 2540), "Absent", 90, Grade.READ, None, 1.0, layer_text="Absent")
    write_sidecar(pdf, [PageGrade(1, "redo", grade.image_px, grade.words + (lost,))])
    page = next(extract_pages(pdf, 1, 1))
    assert page.words.status == "partial" and page.words.unmatched
    assert [l.grades[0].grade for l in page.lines if l.text == "report"] == [Grade.DOUBT]


def test_a_shifted_sidecar_is_misaligned_with_or_without_specks(tmp_path):
    for extra in ((), specks(6)):
        page = _graded(tmp_path, shift=60, extra=extra)
        assert page.words.status == "misaligned"
        assert all(l.grades is None for l in page.lines)


def test_a_page_of_marks_alone_is_judged_by_its_marks(tmp_path):
    pdf = invisible_pdf(tmp_path / "w.pdf", [[(72, 100, 12, "|", Grade.DOUBT)]])
    write_sidecar(pdf, [PageGrade(1, "redo", (round(W * PX), round(H * PX)), tuple(specks(3)))])
    assert next(extract_pages(pdf, 1, 1)).words.status == "misaligned"


def test_no_sidecar_or_one_for_another_pdf_grades_nothing(tmp_path):
    pdf = invisible_pdf(tmp_path / "w.pdf", [WORDS])
    page = next(extract_pages(pdf, 1, 1))
    assert page.words is None and all(l.grades is None for l in page.lines)
    write_sidecar(pdf, [grade_for(1, _pair(pdf))])
    with pikepdf.open(pdf, allow_overwriting_input=True) as doc:   # the PDF changes after
        doc.docinfo["/Title"] = "edited"
        doc.save(pdf)
    assert read_sidecar(pdf).status == "stale"
    page = next(extract_pages(pdf, 1, 1))
    assert page.words is None and all(l.grades is None for l in page.lines)


def test_a_ligature_in_the_graded_word_matches_the_letters_in_the_layer(tmp_path):
    # Tesseract writes "\ufb03" where the text layer reads "ffi".
    pdf = invisible_pdf(tmp_path / "w.pdf", [[(72, 100, 12, "Official", Grade.READ)]])
    [(line, _)] = _pair(pdf, [(72, 100, 12, "Official", Grade.READ)])
    write_sidecar(pdf, [grade_for(1, [(line, (72, 100, 12, "O\ufb03cial", Grade.READ))])])
    page = next(extract_pages(pdf, 1, 1))
    assert page.words.status == "graded" and page.words.unmatched == ()
    assert [w.text for w in page.lines[0].grades] == ["O\ufb03cial"]


