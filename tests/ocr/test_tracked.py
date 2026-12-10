"""Struck and underlined OCR words, their brackets and the tracked-change page gate."""
import shutil
import subprocess
from pathlib import Path

import pypdfium2 as pdfium
import pytest
from PIL import Image, ImageDraw, ImageFont

from ocrfixtures import PRIVATE
from reflow.extract.ocrwords import bind_words
from reflow.ingest.ocr_trust import (READ_CONF, Grade, grade_words, ink_mask, parse_hocr, read_evidence, struck,
                                     track_changes, underline)

FONT = Path("/usr/share/fonts/gsfonts/NimbusMonoPS-Regular.otf")
PLUGIN = Path(__file__).resolve().parents[2] / "src" / "reflow" / "ingest" / "ocr_trust.py"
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



def _tracked(words_marks, confs):
    words, marks = zip(*words_marks)
    image, boxes, base, _ = page(list(words), {w: m for w, m in words_marks if m})
    raw = raw_words(boxes, base, confs)
    return track_changes(grade_words(raw, image), raw, image)


def test_the_page_gate():
    # One struck word with brackets and one underline: a tracked-change page.
    words, tracked = _tracked([("a", "under"), ("[or]", "strike"), ("court", None)], {"[or]": 49})
    assert tracked
    # Two struck words without brackets and no underline: not.
    _, tracked = _tracked([("this", "strike"), ("that", "strike"), ("court", None)], {})
    assert not tracked
    # One unbracketed strike and an underline: not (one strike needs its brackets).
    _, tracked = _tracked([("this", "strike"), ("court", "under")], {})
    assert not tracked


def test_a_ruled_table_with_underlined_headers_is_no_tracked_page():
    """Two pages of a ruled table: header rules run under the whole row, row rules through
    blank cells. Each page decides alone, from its words only."""
    for _ in range(2):
        image, boxes, base, draw = page(["Fund", "Amount", "Year"])
        draw.rectangle((5, base + 8, 1795, base + 11), fill=0)
        draw.rectangle((5, base - 20, 1795, base - 16), fill=0)
        raw = raw_words(boxes, base)
        words, tracked = track_changes(grade_words(raw, image), raw, image)
        assert not tracked and not any(w.struck or w.underlined for w in words)


def test_a_struck_word_below_read_keeps_only_its_brackets_on_a_tracked_page():
    words, tracked = _tracked([("a", "under"), ("[or]", "strike"), ("this", "strike"),
                               ("[it]", "strike"), ("court", None)],
                              {"[or]": 49, "this": 67, "[it]": 91})
    assert tracked
    by_text = {w.text: w for w in words}
    assert (by_text["[or]"].grade, by_text["[or]"].layer_text) == (Grade.UNREAD, "[]")
    assert (by_text["this"].grade, by_text["this"].layer_text) == (Grade.UNREAD, "")
    assert (by_text["[it]"].grade, by_text["[it]"].layer_text) == (Grade.READ, "[it]")
    assert by_text["a"].underlined and by_text["court"].layer_text == "court"


@pytest.mark.skipif(shutil.which("ocrmypdf") is None, reason="no ocrmypdf binary")
def test_the_plugin_writes_only_the_brackets_of_an_unreadable_struck_word(tmp_path):
    f = font(50)
    image = Image.new("RGB", (2550, 3300), "white")
    draw = ImageDraw.Draw(image)
    y, x = 400, 300
    base = y + f.getmetrics()[0]
    for text, mark in [("court, a ", None), ("[or]", "strike"), (" statutory probate court", None),
                       (", or the business court", "under"), (".", None)]:
        box = draw.textbbox((x, y), text, font=f)
        draw.text((x, y), text, fill="black", font=f)
        if mark == "strike":
            left = draw.textbbox((x, y), "[", font=f)[2]
            right = draw.textbbox((x, y), "[or", font=f)[2]
            draw.rectangle((left + 3, base - 16, right - 1, base - 12), fill="black")
        elif mark == "under":
            draw.rectangle((draw.textbbox((x, y), ",", font=f)[0], base + 6, box[2], base + 9),
                           fill="black")
        x = box[2]
    src, out, evidence = tmp_path / "in.pdf", tmp_path / "out.pdf", tmp_path / "evidence"
    evidence.mkdir()
    image.save(src, resolution=300)
    subprocess.run(["nice", "ocrmypdf", "--force-ocr", "--pdf-renderer", "fpdf2", "--output-type",
                    "pdf", "-l", "eng", "--plugin", str(PLUGIN), "--reflow-evidence",
                    str(evidence), "--reflow-drop", "on", str(src), str(out)],
                   check=True, capture_output=True)
    grade = read_evidence(evidence / "1.json")
    assert grade.tracked
    [gone] = [w for w in grade.words if w.struck]
    assert gone.conf < READ_CONF and (gone.grade, gone.layer_text) == (Grade.UNREAD, "[]")
    doc = pdfium.PdfDocument(out)
    try:
        text = doc[0].get_textpage().get_text_range()
        assert "a [] statutory probate court" in " ".join(text.split())
        bound = bind_words(grade, doc[0], None)
    finally:
        doc.close()
    assert bound.status == "graded" and bound.tracked


P5 = PRIVATE / "docaccess-legislation-5"


@pytest.mark.skipif(not (P5.with_suffix(".png").exists() and P5.with_suffix(".hocr").exists()),
                    reason="the legislation p5 capture is not in the main checkout")
def test_the_three_struck_or_of_legislation_p5_keep_only_their_brackets():
    """Legislation p5 at 300 dpi, captured through OCRmyPDF (tests/ocr/capture.py): the three
    "[or]" Tesseract reads as "[e¥]" at 49, 67 and 79 are struck, with brackets measured at both
    ends; the page is a tracked-change page; and the underlined words are found."""
    raw = parse_hocr(P5.with_suffix(".hocr").read_text(encoding="utf-8"))
    with Image.open(P5.with_suffix(".png")) as image:
        image.load()
        words, tracked = track_changes(grade_words(raw, image), raw, image)
    assert tracked
    assert [(w.text, w.conf, w.layer_text) for w in words if w.struck] == [
        ("[e¥]", 49, "[]"), ("[e¥]", 67, "[]"), ("[e¥]", 79, "[]")]
    under = [w.text if w.underlined else w.text[slice(*w.under)] for w in words
             if (w.underlined or w.under) and w.grade is not Grade.UNREAD]
    # Read off the page image: line 1 "court"; "a" three times; ", or the business court"
    # over lines 11-12; line 19's lone "," and ", or business court"; line 24's ", or business
    # court". The comma of "court," at line 12 is not underlined.
    assert under == ["court", "a", "a", "a", ",", "or", "the", "business", "court",
                     ",", ",", "or", "business", "court", ",", "or", "business", "court"]



def _passage(words, struck, confs, cut=None):
    """A tracked page of one line whose words `struck` one strike runs through, ending at the
    last one's full stop; "court" after them is underlined. `cut` {word: pixels} trims the left
    of a word's box, as Tesseract loses a struck word's first letters."""
    image, boxes, base, draw = page([*words, "court"], {"court": "under"}, size=(3200, 240))
    draw.rectangle((boxes[struck[0]][0] + 3, base - 20, boxes[struck[-1]][2] - 2, base - 16),
                   fill=0)
    for word, pixels in (cut or {}).items():
        x0, y0, x1, y1 = boxes[word]
        boxes[word] = (x0 + pixels, y0, x1, y1)
    raw = raw_words(boxes, base, confs)
    return track_changes(grade_words(raw, image), raw, image)


def test_a_word_read_of_a_struck_passage_ocr_could_not_read_is_not_printed():
    """Legislation p24: of one strike's words OCR read "1," alone. The words one strike
    runs through are one deletion: "1," is unread with the rest."""
    words, tracked = _passage(["funding", "through", "appropriations.", "[The", "division", "1,",
                               "2026"], ["[The", "division", "1,", "2026"],
                              {"[The": 30, "division": 30, "1,": 92, "2026": 30})
    assert tracked
    assert [w.layer_text for w in words[:3]] == ["funding", "through", "appropriations."]
    assert [w.grade for w in words[3:7]] == [Grade.UNREAD] * 4
    assert words[5].layer_text == ""

