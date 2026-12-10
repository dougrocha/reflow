"""The second reading of the words Tesseract scored under UNREAD_CONF (ocr_trust.second_reading)."""
import shutil
from dataclasses import replace
from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFont

from reflow.ingest.ocr_trust import (
    UNREAD_CONF,
    Grade,
    RawWord,
    clean_hocr,
    grade_words,
    parse_hocr,
    second_reading,
)

FONT = Path("/usr/share/fonts/gsfonts/NimbusSans-Regular.otf")

pytestmark = [
    pytest.mark.skipif(shutil.which("tesseract") is None, reason="no tesseract (paru -S tesseract)"),
    pytest.mark.skipif(not FONT.exists(), reason="no Nimbus Sans (paru -S gsfonts)"),
]


def _line(*words: str) -> tuple[Image.Image, list[tuple[int, int, int, int]]]:
    """A page of one typed line at 150 dpi body size, and each word's box."""
    font = ImageFont.truetype(str(FONT), 22)
    image = Image.new("L", (900, 80), 255)
    draw = ImageDraw.Draw(image)
    boxes, x = [], 20
    for word in words:
        box = draw.textbbox((x, 25), word, font=font)
        draw.text((x, 25), word, fill=0, font=font)
        boxes.append(box)
        x = box[2] + 14
    return image, boxes


def test_a_misread_word_read_again_alone_is_read_right():
    # brochure p1: "Bronson", read "Bromnson" at 7 in its line under Tesseract 5.5.5.
    image, boxes = _line("Mabel", "Bronson", "Spear")
    raw = [RawWord(boxes[0], "Mabel", 90, 0, "w0"), RawWord(boxes[1], "Bromnson", 7, 0, "w1"),
           RawWord(boxes[2], "Spear", 91, 0, "w2")]

    out = second_reading(raw, image, "eng")

    assert out[0] == raw[0] and out[2] == raw[2]   # confident words are not read again
    assert out[1].text == "Bronson" and out[1].conf > UNREAD_CONF
    assert grade_words(out, image)[1].grade is not Grade.UNREAD


def test_a_second_reading_of_another_word_is_no_reading_of_this_one():
    # scan p1: an "o" read at 17 inside a large "Form"; its crop reads "Form" with confidence.
    image, boxes = _line("Form", "here")
    raw = [RawWord(boxes[0], "o", 17, 0, "w0"), RawWord(boxes[1], "here", 92, 0, "w1")]

    assert second_reading(raw, image, "eng") == raw


def test_the_text_layer_holds_the_second_reading():
    hocr = ("<span class='ocr_line' id='l1' title='bbox 0 0 300 40'>"
            "<span class='ocrx_word' id='w0' title='bbox 0 0 90 40; x_wconf 90'>Mabel</span> "
            "<span class='ocrx_word' id='w1' title='bbox 100 0 200 40; x_wconf 7'>Bromnson</span>"
            "</span>")
    first = parse_hocr(hocr)
    read = [first[0], replace(first[1], text="Bronson", conf=65)]

    out = clean_hocr(hocr, grade_words(read, None), [w.id for w in read],
                     [w.text for w in first])

    assert ">Bronson</span>" in out and "Bromnson" not in out and ">Mabel</span>" in out
