"""The page scan (extract/scan.py) on synthetic pages: pictures, pen ink, rules and the image
objects' kinds, and the figure rule (PageScan.pictures_for) decided from its stored values."""

import random
from dataclasses import replace

import pytest
from PIL import Image, ImageDraw

from reflow.extract.lines import Line
from reflow.extract.ocrwords import GradedWord, PageWords
from reflow.extract.scan import EMPTY_INK, PageScan, scan_image
from reflow.ingest.ocr_trust import Grade

W, H = 612, 792
PAGE = (0.0, 0.0, float(W), float(H))
AREA = W * H


def line(bbox, text="The annual report of the district for the year", ocr=False, size=10.0):
    return Line(1, bbox, text, size, False, False, "OCR" if ocr else "Times", ocr=ocr)


def page(colour=255, mode="L"):
    return Image.new(mode, (W, H), colour)


def typeset(image, lines):
    """Ink inside each line's box, as glyphs would leave it."""
    draw = ImageDraw.Draw(image)
    for l in lines:
        x0, top, x1, bottom = l.bbox
        for x in range(int(x0), int(x1) - 2, 6):
            draw.rectangle((x, top + 1, x + 3, bottom - 1), fill=0)


def texture(image, box, seed=0):
    rng = random.Random(seed)
    x0, top, x1, bottom = box
    for y in range(top, bottom):
        for x in range(x0, x1):
            image.putpixel((x, y), rng.randrange(40, 200))


TEXT = [line((72, 80 + i * 16, 540, 92 + i * 16)) for i in range(3)]


def test_a_textured_rectangle_beside_text_is_one_picture():
    image = page()
    typeset(image, TEXT)
    texture(image, (100, 300, 300, 450))
    result = scan_image(image, TEXT, None, [PAGE], [])
    assert result.status == "scanned"
    [picture] = [r for r in result.regions if r.kind == "picture"]
    assert all(abs(a - b) <= 4 for a, b in zip(picture.bbox, (100, 300, 300, 450)))
    assert result.pen == ()


def test_purple_strokes_beside_black_text_are_one_pen_region():
    image = page(mode="RGB", colour=(255, 255, 255))
    typeset(image, TEXT)
    draw = ImageDraw.Draw(image)
    for i in range(5):   # a signature: five strokes, one pixel wide
        x = 300 + i * 22
        draw.line([(x, 236), (x + 6, 200), (x + 12, 236), (x + 18, 212)], fill=(110, 30, 140), width=1)
    result = scan_image(image, TEXT, None, [PAGE], [])
    assert [r.kind for r in result.regions] == ["pen"]
    [pen] = result.pen
    assert pen.pen_share is not None and pen.pen_share >= 0.9
    assert geometry_inside(pen.bbox, (280, 184, 432, 248))


def geometry_inside(inner, outer):
    return (inner[0] >= outer[0] and inner[1] >= outer[1]
            and inner[2] <= outer[2] and inner[3] <= outer[3])


def test_grain_over_most_of_the_page_is_noisy_and_still_classifies_objects():
    image = page()
    texture(image, (0, 0, W, int(H * 0.7)), seed=1)
    strip = (5.0, 700.0, 607.0, 760.0)
    lines = [line((72, 20, 300, 32))]
    result = scan_image(image, lines, None, [PAGE, strip], [])
    assert result.status == "noisy"
    assert result.regions == ()
    assert [o.kind for o in result.objects] == ["text", "empty"]


def smooth_photo():
    image = page()
    draw = ImageDraw.Draw(image)
    for x in range(72, 540):
        draw.line((x, 72, x, 400), fill=60 + (x - 72) * 120 // 468)
    return image


def test_a_smooth_photo_under_a_live_title_is_text_with_ink_and_still_a_figure():
    box = (72.0, 72.0, 540.0, 400.0)
    title = line((150, 90, 450, 110), "Wastewater District", size=18)
    result = scan_image(smooth_photo(), [title], None, [box], [])
    [photo] = result.objects
    assert photo.kind == "text" and photo.residual_share >= EMPTY_INK
    assert [r for r in result.regions if r.kind == "picture"] == []
    # Decided from the stored PageScan alone: no image goes in.
    stored = PageScan(result.status, result.objects, result.regions)
    assert stored.pictures_for(AREA) == [box]


def test_a_title_band_of_white_words_on_flat_colour_is_not_a_figure():
    # docaccess-carmel p1 after redo OCR: the title's own image, white type on the cover's blue,
    # stays an image object under its live lines. Its ink beyond them is the band's ground.
    box = (149.0, 81.0, 462.0, 156.0)
    title = [line((170, 88, 440, 108), "Carmel Area Wastewater District", size=18),
             line((240, 114, 370, 130), "Final Budget", size=14),
             line((200, 136, 410, 150), "July 1, 2024 - June 30, 2025", size=12)]
    image = page()
    draw = ImageDraw.Draw(image)
    draw.rectangle(box, fill=70)
    for l in title:
        x0, top, x1, bottom = l.bbox
        for x in range(int(x0), int(x1) - 2, 6):
            draw.rectangle((x, top + 1, x + 3, bottom - 1), fill=255)
    result = scan_image(image, title, None, [PAGE, box], [])
    band = result.objects[1]
    assert band.kind == "text" and band.residual_share >= EMPTY_INK and band.text_cover >= 0.5
    assert PageScan(result.status, result.objects, result.regions).pictures_for(AREA) == []


@pytest.mark.parametrize("photo", [False, True])
def test_tinted_paper_is_neither_ink_nor_a_photo(photo):
    # A buff report cover scanned to grey 175 (naca p1 is 182): its tone is paper, not ink under the
    # text, so a ruled table of text on it leaves no ink and no picture, while a photo on it is
    # still a picture.
    image = page(175)
    typeset(image, TEXT)
    draw = ImageDraw.Draw(image)
    for top in (200, 230, 260, 290):
        draw.line((100, top, 500, top), fill=60)
    rows = [line((110, top + 8, 490, top + 20)) for top in (200, 230, 260)]
    typeset(image, rows)
    if photo:
        texture(image, (100, 400, 300, 550))
    result = scan_image(image, TEXT + rows, None, [PAGE], [])
    assert result.status == "scanned"
    assert [r.kind for r in result.regions if r.kind != "rule"] == ["picture"] * int(photo)
    if not photo:
        assert result.objects[0].residual_share < EMPTY_INK


# -- the mask by word -------------------------------------------------------------------

def graded(box, text, grade=Grade.READ, line=0):
    kept = grade is not Grade.UNREAD
    return GradedWord(box, text, text if kept else "", 90 if kept else 20, grade, None, 1.0,
                      line=line if kept else None)


def scrawl(image, box):
    """Pen strokes filling the box, as a signature or a handwritten answer leaves them."""
    x0, top, x1, bottom = box
    draw = ImageDraw.Draw(image)
    for x in range(int(x0), int(x1) - 12, 14):
        draw.line([(x, bottom - 2), (x + 5, top + 2), (x + 10, bottom - 2), (x + 13, top + 8)],
                  fill=0, width=1)


def ocr_line(bbox, text, words):
    """An OCR line whose kept words are `words`, graded as extract.ocrwords binds them."""
    out = line(bbox, text, ocr=True)
    out.grades = tuple(w for w in words if w.grade is not Grade.UNREAD)
    return out


def test_script_beside_print_on_one_line_is_pen_and_the_print_is_masked():
    signed, by = graded((72, 212, 120, 224), "Signed"), graded((124, 212, 140, 224), "by")
    script = graded((300, 196, 420, 240), "Sxa~", Grade.UNREAD)
    row = ocr_line((72, 196, 420, 240), "Signed by", (signed, by))
    image = page()
    typeset(image, [line(signed.bbox), line(by.bbox)])
    scrawl(image, script.bbox)
    words = PageWords("graded", (signed, by, script), 12.0)
    result = scan_image(image, [row], words, [PAGE], [])
    [pen] = result.pen
    assert geometry_inside(pen.bbox, (288, 184, 432, 248))
    assert result.regions == (pen,)
    # The same line ungraded masks its whole box, the script with it.
    row.grades = None
    assert scan_image(image, [row], None, [PAGE], []).pen == ()


# Words of one piece of writing sit up to a line's height apart (#257): chem-math p1's first answer.
def test_a_kept_layer_word_nothing_confirms_masks_its_ink_only_when_its_text_is_reliable():
    # docaccess-permit p2: the file's own OCR layer reads handwriting as "s,1.._,..,,1,1", and
    # Tesseract does not confirm it. Like an ungraded line, it explains its ink only when
    # its text is mostly letters and digits; junk leaves the script pen.
    junk = replace(graded((300, 196, 420, 240), "s,1.._,..,,1", Grade.DOUBT), unconfirmed=True)
    row = ocr_line((300, 196, 420, 240), junk.text, (junk,))
    image = page()
    scrawl(image, junk.bbox)
    [pen] = scan_image(image, [row], PageWords("graded", (junk,), 12.0), [PAGE], []).pen
    assert geometry_inside(pen.bbox, (288, 184, 432, 248))
    word = replace(junk, text="Matthews", layer_text="Matthews")
    row = ocr_line(word.bbox, word.text, (word,))
    assert scan_image(image, [row], PageWords("graded", (word,), 12.0), [PAGE], []).pen == ()


