"""Struck and underlined OCR words, their brackets and the tracked-change page gate (#86)."""
from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFont

from reflow.ingest.ocr_trust import bracket_ends, ink_mask, struck, underline

FONT = Path("/usr/share/fonts/gsfonts/NimbusMonoPS-Regular.otf")
READ = 40.0   # the page's median READ height, in the synthetic pages' pixels

pytestmark = pytest.mark.skipif(not FONT.exists(), reason="no Nimbus Mono (paru -S gsfonts)")


def font(size=60):
    return ImageFont.truetype(str(FONT), size)


def page(words, marks=(), size=(1800, 240), y=60):
    """A grey page of one typed line: `words` in order, `marks` {word: "strike" | "under"}.
    Returns the image, each word's box, the baseline and the draw handle."""
    f = font()
    image = Image.new("L", size, 255)
    draw = ImageDraw.Draw(image)
    base = y + f.getmetrics()[0]
    boxes, x = {}, 40
    for text in words:
        box = draw.textbbox((x, y), text, font=f)
        draw.text((x, y), text, fill=0, font=f)
        boxes[text] = box
        kind = dict(marks).get(text)
        if kind == "strike":
            # Between the brackets, as a bill strikes "[or]".
            left = draw.textbbox((x, y), text[0], font=f)[2] if text.startswith("[") else box[0]
            right = (draw.textbbox((x, y), text[:-1], font=f)[2] if text.endswith("]")
                     else box[2])
            draw.rectangle((left + 3, base - 20, right - 2, base - 16), fill=0)
        elif kind == "under":
            draw.rectangle((box[0], base + 8, box[2], base + 11), fill=0)
        x = box[2] + 36
    return image, boxes, base, draw


def raw_words(boxes, base, confs=None):
    from reflow.ingest.ocr_trust import RawWord
    return [RawWord(box, text, (confs or {}).get(text, 90), 0, f"w{i}", base)
            for i, (text, box) in enumerate(boxes.items())]


def test_a_strike_and_an_underline_are_found_and_nothing_else():
    image, boxes, base, _ = page(["court,", "a", "[or]", "statutory", "gyp", "-", "—"],
                                 {"[or]": "strike", "a": "under"})
    ink, row = ink_mask(image), list(boxes.values())
    hits = {t: struck(ink, b, row, READ) for t, b in boxes.items()}
    assert hits == {"court,": False, "a": False, "[or]": True, "statutory": False, "gyp": False,
                    "-": False, "—": False}
    unders = {t: underline(ink, b, row, base, READ, len(t)) for t, b in boxes.items()}
    assert unders["a"] == (boxes["a"][0], boxes["a"][2])
    assert [t for t, u in unders.items() if u] == ["a"]   # no descender is an underline


def test_a_rule_through_or_under_a_whole_row_marks_no_word():
    """A table rule runs on past the words: it is not a strike, nor an underline."""
    image, boxes, base, draw = page(["Fund", "balance", "total"])
    draw.rectangle((5, base - 20, 1795, base - 16), fill=0)    # through the row
    draw.rectangle((5, base + 8, 1795, base + 11), fill=0)     # under it
    ink, row = ink_mask(image), list(boxes.values())
    assert not any(struck(ink, b, row, READ) for b in row)
    assert not any(underline(ink, b, row, base, READ, 4) for b in row)


def test_brackets_are_measured_not_read():
    image, boxes, base, _ = page(["[or]", "or"], {"[or]": "strike", "or": "strike"})
    ink = ink_mask(image)
    left, right = bracket_ends(ink, boxes["[or]"])
    assert left is not None and right is not None
    x0, _, x1, _ = boxes["[or]"]
    assert left[2] < x0 + (x1 - x0) / 4 and right[0] > x1 - (x1 - x0) / 4
    assert bracket_ends(ink, boxes["or"]) == (None, None)
