"""signature_label (#85): a pen region is a signature by the short line or ruling it sits on."""
from reflow.analyze.figures import SignatureMatch, signature_label
from reflow.extract import Line
from reflow.extract.ocrwords import GradedWord
from reflow.ingest.ocr_trust import Grade

REGION = (300.0, 200.0, 420.0, 240.0)   # 120 x 40 pt


def _line(bbox, text, conf=90):
    grade = Grade.READ if conf >= 80 else Grade.DOUBT
    words = tuple(GradedWord(bbox, w, w, conf, grade, None, 1.0) for w in text.split())
    return Line(1, bbox, text, 10.0, False, False, "GlyphLessFont", ocr=True, grades=words)


def test_a_signature_over_a_read_role_names_it():
    president = _line((320, 252, 380, 264), "President")
    assert signature_label(REGION, [president], []) == SignatureMatch(0, "President")


def test_a_doubtful_role_anchors_the_signature_but_is_not_its_role():
    president = _line((320, 252, 380, 264), "President", conf=78)
    assert signature_label(REGION, [president], []) == SignatureMatch(0, None)


def test_an_ungraded_role_is_not_quoted():
    president = Line(1, (320, 252, 380, 264), "President", 10.0, False, False, "OCR", ocr=True)
    assert signature_label(REGION, [president], []) == SignatureMatch(0, None)


def test_a_large_region_is_no_signature():
    assert signature_label((100.0, 100.0, 500.0, 400.0), [_line((120, 410, 200, 422), "Name")],
                           []) is None


def test_a_region_on_a_ruling_with_no_line_signs_the_ruling():
    ruling = (280.0, 238.0, 460.0, 239.0)
    assert signature_label(REGION, [], [ruling]) == SignatureMatch(None, None)


def test_a_line_beyond_the_gap_is_no_role():
    assert signature_label(REGION, [_line((320, 290, 380, 302), "President")], []) is None


def test_two_signatures_in_columns_each_sign_their_own_line():
    applicant = _line((80, 252, 160, 264), "Applicant")
    witness = _line((360, 252, 430, 264), "Witness")
    lines = [applicant, witness]
    assert signature_label((60.0, 200.0, 260.0, 240.0), lines, []) == SignatureMatch(0, "Applicant")
    assert signature_label((340.0, 200.0, 540.0, 240.0), lines, []) == SignatureMatch(1, "Witness")


def test_a_line_in_another_column_is_no_role():
    assert signature_label(REGION, [_line((460, 252, 540, 264), "Witness")], []) is None


def test_two_lines_at_nearly_the_same_gap_are_ambiguous():
    lines = [_line((310, 250, 350, 260), "Approved"), _line((360, 252, 410, 262), "Rejected")]
    assert signature_label(REGION, lines, []) is None


def test_initials_beside_a_paragraph_are_no_signature():
    paragraph = _line((60, 205, 290, 217), "the tenant agrees to the terms set out above")
    assert signature_label((292.0, 200.0, 322.0, 220.0), [paragraph], []) is None


def test_a_notary_stamp_is_too_tall_for_a_signature():
    notary = _line((120, 310, 220, 322), "Notary Public")
    assert signature_label((100.0, 100.0, 300.0, 300.0), [notary], []) is None


def test_a_long_line_is_no_role():
    sentence = _line((300, 250, 420, 262), "signed in the presence of the clerk")
    assert signature_label(REGION, [sentence], []) is None
