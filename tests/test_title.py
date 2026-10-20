"""The title is chosen from evidence: the naca case, agreement, generic metadata, Docling."""

import pytest

from reflow.analyze.title import Candidate, candidates, choose_title, score
from reflow.model import Node, Role, Source


def heading(text, font_size=14.0, page=1, role=Role.H2, **attrs):
    return Node(role, page=page, text=text, attrs={"font_size": font_size, **attrs})


def test_naca_garbage_heading_loses_to_the_filename_and_is_suspect():
    choice = choose_title([heading("6'17 #i 5")], None, None, "naca-ocr")
    assert choice.text == "naca-ocr"
    assert choice.origin == "filename"
    assert [f.code for f in choice.facts] == ["title-suspect"]
    assert choice.facts[0].source == Source.HEURISTIC
    (loser, reason), = choice.rejected
    assert loser.origin == "heading" and "letter share" in reason


def test_meta_title_agreeing_with_the_top_heading_wins_without_a_fact():
    nodes = [heading("Annual Report", 18.0), heading("Introduction", 12.0)]
    choice = choose_title(nodes, "Annual Report", None, "report-2024")
    assert choice.text == "Annual Report"
    assert choice.origin == "meta"
    assert choice.score == pytest.approx(0.9)
    assert choice.facts == []


@pytest.mark.parametrize("generic", ["Untitled", "  untitled document ", "Document1",
                                     "document", "PDF", "pdf",
                                     "Microsoft Word - memo.docx"])
def test_generic_meta_title_loses_to_the_heading(generic):
    nodes = [heading("Quarterly Results", 18.0)]
    choice = choose_title(nodes, generic, None, "report-2024")
    assert choice.text == "Quarterly Results"
    assert choice.origin == "heading"
    assert choice.facts == []
    assert any(c.origin == "meta" and "generic" in r for c, r in choice.rejected)


@pytest.mark.parametrize("real", ["Document Management Guide", "PDF Accessibility Primer",
                                  "Documents of the Senate", "Untitled Works by Mark Twain"])
def test_real_titles_starting_with_a_generic_word_are_kept(real):
    assert score(Candidate(real, "meta"), []) == (0.6, None)
    choice = choose_title([heading("Something Else", 18.0)], real, None, "report-2024")
    assert choice.text == real
    assert choice.origin == "meta"


def test_docling_h2_wins_over_a_smaller_heading():
    docling = Node(Role.H2, page=1, text="Real Title", attrs={"font_size": 1000.0},
                   source=Source.DOCLING)
    nodes = [docling, heading("Smaller Heading", 12.0)]
    choice = choose_title(nodes, None, None, "file")
    assert choice.text == "Real Title"
    assert choice.origin == "docling"
    assert choice.facts == []
    assert any(c.text == "Smaller Heading" and "lost" in r for c, r in choice.rejected)


def test_unicode_errors_reject_a_heading():
    nodes = [heading("Gl�ssary of terms", 18.0, unicode_errors=2)]
    choice = choose_title(nodes, None, None, "glossary")
    assert choice.origin == "filename"
    assert any(c.origin == "heading" and "unicode" in r for c, r in choice.rejected)


def test_word_count_outside_the_range_halves_the_score():
    long_title = " ".join(["word"] * 31)
    assert score(Candidate(long_title, "heading"), []) == (0.25, None)


def test_candidates_come_in_preference_order():
    nodes = [heading("Heading Text", 14.0)]
    origins = [c.origin for c in candidates(nodes, "Meta Title", "Bookmark", "stem")]
    assert origins == ["meta", "bookmark", "heading", "filename"]


def test_no_usable_candidate_falls_back_to_the_filename_with_a_fact():
    choice = choose_title([], None, None, "6'17 #i 5")
    assert choice.text == "6'17 #i 5"
    assert choice.origin == "filename"
    assert [f.code for f in choice.facts] == ["title-suspect"]


def test_choose_title_does_not_touch_the_nodes():
    """The chooser is pure: promoting the winner to H1 is evidence.witness' job (U18c)."""
    nodes = [heading("Quarterly Results", 18.0), heading("Scope", 12.0, role=Role.H3)]
    choice = choose_title(nodes, None, None, "report-2024")
    assert choice.origin == "heading"
    assert [n.role for n in nodes] == [Role.H2, Role.H3]


def test_bookmark_on_page_one_beats_a_smaller_heading():
    choice = choose_title([heading("Section 1", 12.0)], None, "Field Guide", "guide")
    assert (choice.text, choice.origin) == ("Field Guide", "bookmark")
    assert choice.facts == []


def test_title_punctuation_does_not_count_against_the_letter_share():
    from reflow.analyze.title import Candidate, score
    form = Candidate(text="Form W-9 (Rev. March 2024)", origin="meta")
    assert score(form, [])[1] is None
    garbage = Candidate(text="6'17 #i 5", origin="heading")
    assert score(garbage, [])[0] == 0.0


@pytest.mark.parametrize("fragment", ["el", "I", "a."])
def test_short_ocr_title_falls_back_to_the_next_good_heading(fragment):
    noise = heading(fragment, 30)
    noise.source = Source.OCR
    choice = choose_title([noise, heading("Legislative amendments", 14, page=3)],
                          None, None, "legislation")
    assert (choice.text, choice.origin) == ("Legislative amendments", "heading")
    assert any(c.text == fragment and "fewer than 3 letters" in reason
               for c, reason in choice.rejected)


def test_short_ocr_title_without_a_good_heading_falls_back_to_the_filename():
    noise = heading("el", 30)
    noise.source = Source.OCR
    choice = choose_title([noise], None, None, "legislation")
    assert (choice.text, choice.origin) == ("legislation", "filename")
    assert [f.code for f in choice.facts] == ["title-suspect"]


@pytest.mark.parametrize("text", ["AKey A", "8USINESS NAfvtE", "teU stories"])
def test_ocr_word_shape_noise_cannot_be_the_title(text):
    noise = heading(text, 30)
    noise.source = Source.OCR
    choice = choose_title([noise, heading("Annual Report", 14)], None, None, "file")
    assert (choice.text, choice.origin) == ("Annual Report", "heading")


def test_low_confidence_heading_cannot_be_the_title():
    noise = heading("Recognized words", 30)
    noise.source = Source.OCR
    noise.confidence = 0.35
    choice = choose_title([noise, heading("Annual Report", 14)], None, None, "file")
    assert choice.text == "Annual Report"
    assert any(c.text == noise.text and reason == "low-confidence heading"
               for c, reason in choice.rejected)


def test_bad_top_heading_does_not_hide_a_good_heading_on_the_same_page():
    choice = choose_title([heading("6'17 #i 5", 30), heading("Annual Report", 14)],
                          None, None, "file")
    assert choice.text == "Annual Report"


def test_a_short_born_digital_title_is_preserved():
    assert choose_title([heading("AI")], None, None, "file").text == "AI"
    assert choose_title([], "AI", None, "file").text == "AI"


def test_corrupt_docling_title_falls_back_to_a_good_heading():
    docling = heading("el", 1000)
    docling.source = Source.OCR
    choice = choose_title([docling, heading("Annual Report", 14)], None, None, "file")
    assert (choice.text, choice.origin) == ("Annual Report", "heading")


def test_repeated_secondary_headings_are_not_independent_title_agreement():
    nodes = [heading("Annual Report", 20), heading("Report summary", 14, page=2),
             heading("Report summary", 14, page=3)]
    choice = choose_title(nodes, None, None, "file")
    assert (choice.text, choice.origin) == ("Annual Report", "heading")
