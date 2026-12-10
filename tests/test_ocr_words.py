"""OCR suggestions: a likely slip, and the reading the document's own evidence suggests."""

from types import SimpleNamespace

from reflow.analyze import structure
from reflow.analyze.engine import Backbone
from reflow.analyze.ocr_words import document_lexicon, flag, suggestions
from reflow.model import Document, Mark, Node, PageInfo, Role, Source


def p(page, text, **attrs):
    return Node(Role.P, page=page, bbox=(72.0, 100.0, 300.0, 112.0), text=text, attrs=attrs,
                source=Source.OCR)


def suggested(target, nodes):
    return [(s.was, s.now, s.rule) for s in suggestions(target, document_lexicon(nodes))]


def carmel(*others):
    slip = p(4, "Message from the Ge neral Manager")
    return slip, [p(2, "Barbara Buikema, General Manager"), slip, *others]


def test_a_split_word_the_document_prints_twice_is_suggested_joined():
    slip, nodes = carmel(p(12, "General Manager Principal Engineer"))
    assert suggested(slip, nodes) == [("Ge neral", "General", "split-word")]


def test_a_half_printed_elsewhere_is_a_word_not_a_slip():
    slip, nodes = carmel(p(12, "General Manager Principal Engineer"), p(9, "neral"))
    assert suggested(slip, nodes) == []


def test_a_letter_in_a_printed_zip_code_is_suggested_as_a_digit():
    node = p(5, "Colorado Community Media 750 W. Hampden Ave. Littleton, CO 8011O")
    assert suggested(node, [node]) == [("8011O", "80110", "zip-digit")]
    node = p(5, "Boise, ID 8370O-1234")
    assert suggested(node, [node]) == [("8370O-1234", "83700-1234", "zip-digit")]
    node = p(5, "Springfield, IL 6270l")
    assert suggested(node, [node]) == [("6270l", "62701", "zip-digit")]


def test_a_zip_slot_needs_a_city_a_comma_a_state_and_five_characters():
    for text in ("ID 1234O", "Code 8011O", "PO 8011O", "Room CO 8011O", "Littleton CO 8011O",
                 "Littleton, XX 8011O", "Littleton, CO 8011OA", "Littleton, CO 8O11O",
                 "Littleton, CO 80110", "Littleton, CO 8011O Suite 4"):
        node = p(5, text)
        assert suggested(node, [node]) == [], text


# The pass: a doubt mark with the suggestion as its alt, a fact, and the text unchanged.

def address(lines, page=5):
    return Node(Role.P, page=page, bbox=(72.0, 100.0, 300.0, 136.0), text=" ".join(lines),
                attrs={"lines": list(lines)}, source=Source.OCR)


def doc_of(*nodes):
    return Document(Node(Role.DOC, children=list(nodes)), [PageInfo(5, 612.0, 792.0)])


def at(text, word, kind, alt=""):
    start = text.index(word)
    return Mark(start, start + len(word), kind, word, alt)


def test_the_pass_marks_the_slip_and_keeps_the_text():
    lines = ["Colorado Community Media", "Englewood, CO 8011O"]
    node = address(lines)
    assert flag(doc_of(node), None) == 1
    assert node.text == " ".join(lines) and node.attrs["lines"] == lines
    assert node.marks == [at(node.text, "8011O", "doubt", alt="80110")]
    [fact] = node.facts
    assert fact.code == "ocr-suggestion" and fact.source == Source.OCR
    assert fact.detail == "OCR read ‘8011O’; the document suggests ‘80110’ (ZIP code digit)"
    assert fact.data == {"was": "8011O", "now": "80110", "rule": "zip-digit",
                         "start": 39, "end": 44, "line_box": [72.0, 100.0, 300.0, 136.0]}


def test_an_existing_doubt_on_the_token_is_widened_not_doubled():
    node = address(["Englewood, CO 8011O"])
    node.marks = [Mark(18, 19, "doubt", "O")]
    flag(doc_of(node), None)
    assert node.marks == [Mark(14, 19, "doubt", "8011O", "80110")]
    wide = address(["Englewood, CO 8011O"])
    wide.marks = [at(wide.text, "CO 8011O", "doubt")]
    flag(doc_of(wide), None)
    assert wide.marks == [Mark(11, 14, "doubt", "CO "), Mark(14, 19, "doubt", "8011O", "80110")]


def test_the_structure_pass_runs_it():
    node = address(["Englewood, CO 8011O"])
    doc = doc_of(node)
    structure.finish(SimpleNamespace(doc=doc), Backbone(pages=None, tables={}, trace={},
                                                        routing=None))
    assert [f.code for f in node.facts] == ["ocr-suggestion"]
    assert node.marks == [Mark(14, 19, "doubt", "8011O", "80110")]


def test_a_heading_gets_the_suggestion_for_review_but_no_doubt_mark():
    # carmel p4 under Tesseract 5.5.5: the heading "Message from the Ge neral Manager".
    node = address(["Englewood, CO 8011O"])
    node.role = Role.H3
    assert flag(doc_of(node), None) == 1
    assert not node.marks and [f.code for f in node.facts] == ["ocr-suggestion"]
