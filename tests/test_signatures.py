"""signature_label: a pen region is a signature by the short line or ruling it sits on."""
from reflow.analyze.figures import SignatureMatch, signature_label
from reflow.extract.lines import Line
from reflow.extract.ocrwords import GradedWord
from reflow.ingest.ocr_trust import Grade

REGION = (300.0, 200.0, 420.0, 240.0)   # 120 x 40 pt
WIDTH = 612.0


def _line(bbox, text, conf=90):
    grade = Grade.READ if conf >= 80 else Grade.DOUBT
    words = tuple(GradedWord(bbox, w, w, conf, grade, None, 1.0) for w in text.split())
    return Line(1, bbox, text, 10.0, False, False, "GlyphLessFont", ocr=True, grades=words)


def test_a_signature_over_a_read_role_names_it():
    president = _line((320, 252, 380, 264), "President")
    assert signature_label(REGION, [president], [], WIDTH) == SignatureMatch(0, "President")


def test_a_region_on_a_ruling_with_no_line_signs_the_ruling():
    ruling = (280.0, 238.0, 460.0, 239.0)
    assert signature_label(REGION, [], [ruling], WIDTH) == SignatureMatch(None, None)


def test_two_signatures_in_columns_each_sign_their_own_line():
    applicant = _line((80, 252, 160, 264), "Applicant")
    witness = _line((360, 252, 430, 264), "Witness")
    lines = [applicant, witness]
    assert signature_label((60.0, 200.0, 260.0, 240.0), lines, [], WIDTH) == SignatureMatch(0, "Applicant")
    assert signature_label((340.0, 200.0, 540.0, 240.0), lines, [], WIDTH) == SignatureMatch(1, "Witness")


def test_writing_on_a_row_of_print_is_no_signature():
    # A struck or unreadable word at the start of a printed line, over a short line ending a
    # paragraph ("or controversy."): writing within print.
    rest = _line((424, 204, 545, 216), "that the claim forms part of")
    tail = _line((300, 252, 400, 264), "or controversy.")
    assert signature_label(REGION, [rest, tail], [], WIDTH) is None
    assert signature_label(REGION, [tail], [], WIDTH) == SignatureMatch(0, "or controversy.")


