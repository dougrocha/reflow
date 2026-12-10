"""The grading policy of reflow.ingest.ocr_trust, on words OCRmyPDF itself read.

The naca and scan fixtures are committed; the DocAccess ones are captured from the gitignored
samples into the main checkout (tests/ocr/capture.py) and are skipped where they are absent."""
import pytest

from ocrfixtures import available, by_text, graded
from reflow.ingest.ocr_trust import (READ_CONF, SCRIPT_HEIGHT, Grade, RawWord, Word,
                                     grade_words)


def _fixture(name):
    if not available(name):
        pytest.skip(f"no fixture {name}: run tests/ocr/capture.py")
    return graded(name)


def _one(words, text) -> Word:
    found = by_text(words, text)
    assert found, f"{text!r} not in the fixture"
    return found[0]


def test_budget_signature_page():
    words = _fixture("docaccess-budget-4")
    assert _one(words, "Signed").grade is Grade.READ and _one(words, "by:").grade is Grade.READ
    president, attest = _one(words, "President"), _one(words, "ATTEST:")
    assert (president.conf, president.grade) == (78, Grade.DOUBT)
    assert (attest.conf, attest.grade) == (66, Grade.DOUBT)
    diwiw, secretary, sara = _one(words, "Diwiw"), _one(words, "Secretaﬂr"), _one(words, "Sara")
    assert diwiw.grade is Grade.UNREAD and diwiw.tall > 2
    assert secretary.grade is Grade.UNREAD and secretary.tall > SCRIPT_HEIGHT
    assert sara.conf == 77 and sara.tall >= SCRIPT_HEIGHT and sara.grade is Grade.UNREAD
    assert president.tall < SCRIPT_HEIGHT
    assert _one(words, "4™").grade is Grade.DOUBT


def test_naca_cover_keeps_confident_coloured_print():
    words = _fixture("naca-1")
    for text in ("NATIONAL", "ADVISORY", "COMMITTEE"):
        assert _one(words, text).grade is Grade.READ
    coloured = [w for w in words if w.conf >= READ_CONF and w.pen is not None and w.pen >= 0.5]
    assert coloured and all(w.grade is Grade.READ for w in coloured)
    copy = _one(words, "Copy")
    assert copy.pen is not None and copy.pen >= 0.9
    assert copy.grade is (Grade.READ if copy.conf >= READ_CONF else Grade.DOUBT)


def _raw(text, conf, box=(0, 0, 40, 20), line=0):
    return RawWord(box, text, conf, line)


def test_the_rules_in_order():
    words = grade_words([_raw("typed", 92), _raw("6S512", 55), _raw("|87)88-HY", 59),
                         _raw("owner's", 51), _raw("maybe", 41), _raw("gone", 39)], None)
    assert [w.grade for w in words] == [Grade.READ, Grade.UNREAD, Grade.UNREAD, Grade.DOUBT,
                                        Grade.DOUBT, Grade.UNREAD]
    assert [w.layer_text for w in words] == ["typed", "", "", "owner's", "maybe", ""]


def test_a_kept_layer_word_is_read_where_tesseract_reads_it_alike_confidently_and_doubtful_elsewhere():
    from PIL import Image

    from reflow.ingest.ocr_trust import grade_layer
    image = Image.new("RGB", (400, 100), "white")
    read = grade_words([_raw("Unit", 16, (10, 10, 50, 30), 1), _raw("budget", 92, (60, 10, 120, 30), 1),
                        _raw("$215,711;", 0, (130, 10, 175, 30), 1), _raw("and", 95, (178, 10, 192, 30), 1),
                        _raw("Length______", 0, (200, 10, 290, 30), 2)], image)
    layer = [("Unit", (10, 10, 50, 30)),             # Tesseract agrees, unsure: doubtful, not 16
             ("budget", (61, 11, 119, 29)),
             ("$215,711; and", (130, 10, 192, 30)),  # two words under it: doubtful, not 0
             ("Length", (200, 10, 240, 30)),         # read otherwise: doubtful, not 0
             ("6'17", (300, 60, 340, 80))]           # Tesseract read nothing there: doubtful
    words = grade_layer(layer, read, image)
    assert [w.text for w in words] == [t for t, _ in layer]
    assert [w.conf for w in words] == [READ_CONF - 1, 92, READ_CONF - 1, READ_CONF - 1, READ_CONF - 1]
    assert [w.grade for w in words] == [Grade.DOUBT, Grade.READ, Grade.DOUBT, Grade.DOUBT,
                                        Grade.DOUBT]
    assert words[1].line == 1 and words[4].line not in {w.line for w in read}
    assert [w.unconfirmed for w in words] == [True, False, True, True, True]


@pytest.mark.parametrize("kept, read, alike", [
    ("LEVY?", "LEVY2", True), ("body)}", "body)B", True), ('Expenses"', "Expenses\u2122", True),
    ("\ufb02ow", "flow", True),
    ("40", "4", False), ("UtaScore", "Secretafr", False)])
def test_a_tall_layer_word_survives_only_when_tesseracts_unsure_reading_is_alike(kept, read, alike):
    """Tesseract reads the word at 70, short of READ_CONF: readings alike but for one letter or
    their symbols are print set large and stay doubtful; any other reading of a tall word is
    writing, and unread."""
    from PIL import Image

    from reflow.ingest.ocr_trust import grade_layer
    image = Image.new("RGB", (600, 200), "white")
    body = [_raw(t, 92, (10 + 60 * i, 100, 60 + 60 * i, 120), 1)
            for i, t in enumerate(("the", "body", "text", "here"))]
    tall = (300, 70, 400, 130)
    reading = grade_words([*body, _raw(read, 70, tall, 1)], image)
    words = grade_layer([(w.text, w.box) for w in body] + [(kept, tall)], reading, image)
    assert words[-1].tall >= SCRIPT_HEIGHT
    assert words[-1].grade is (Grade.DOUBT if alike else Grade.UNREAD)


def test_a_kept_layer_word_a_confident_reading_contradicts_is_doubtful_in_its_own_right():
    # naca's layer splits its bold head "APPARATUS AND PROCEDURE" as "APPARATU A D
    # PROCEDUR E", which Tesseract reads right at 92 and 91. Two readings that differ, one of them
    # sure, make the word uncertain: marked and reviewed, never navigation. Where Tesseract is
    # unsure too, or read nothing, nothing contradicts the layer, and it stays unconfirmed.
    from PIL import Image

    from reflow.ingest.ocr_trust import grade_layer
    image = Image.new("RGB", (600, 100), "white")
    read = grade_words([_raw("APPARATUS", 92, (10, 10, 120, 30), 1), _raw("AND", 91, (130, 10, 170, 30), 1),
                        _raw("Unit", 16, (200, 10, 240, 30), 1)], image)
    layer = [("APPARATU", (10, 10, 112, 30)), ("A", (130, 10, 142, 30)), ("D", (156, 10, 170, 30)),
             ("Uuit", (200, 10, 240, 30)), ("6'17", (300, 10, 340, 30))]
    words = grade_layer(layer, read, image)
    assert [w.grade for w in words] == [Grade.DOUBT] * 5
    assert [w.unconfirmed for w in words] == [False, False, False, True, True]
    assert [w.contradicted for w in words] == [True, True, True, False, False]
