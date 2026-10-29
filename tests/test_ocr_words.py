"""OCR suggestions (#99): a likely slip, and the reading the document's own evidence suggests."""

from reflow.analyze.ocr_words import document_lexicon, suggestions
from reflow.model import Node, Role, Source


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


def test_one_other_occurrence_of_the_join_is_not_enough():
    slip, nodes = carmel()
    assert suggested(slip, nodes) == []


def test_a_half_printed_elsewhere_is_a_word_not_a_slip():
    slip, nodes = carmel(p(12, "General Manager Principal Engineer"), p(9, "neral"))
    assert suggested(slip, nodes) == []


def test_a_short_word_printed_elsewhere_is_not_joined():
    target = p(3, "a new plan")
    nodes = [target, p(4, "anew"), p(5, "anew again"), p(6, "a plan")]
    assert suggested(target, nodes) == []


def test_contents_entries_and_context_crumbs_are_not_evidence():
    entry = Node(Role.LI, page=1, text="General Manager 4")
    contents = Node(Role.LIST, page=1, attrs={"contents": True}, children=[entry])
    crumb = p(5, "General Manager (continued)", context=True)
    slip, nodes = carmel(contents, crumb)
    assert suggested(slip, nodes) == []


def test_a_figure_and_an_ai_draft_are_not_evidence():
    figure = Node(Role.FIGURE, page=3, text="General view of the plant")
    draft = Node(Role.P, page=6, text="General notes", source=Source.LLM,
                 attrs={"provenance": "ai-drafted"})
    slip, nodes = carmel(figure, draft)
    assert suggested(slip, nodes) == []


def test_a_text_repeated_on_three_pages_counts_once():
    slip = p(4, "Message from the Ge neral Manager")
    heads = [p(n, "General Manager's Report") for n in (5, 6, 7)]
    assert suggested(slip, [slip, *heads]) == []
    assert suggested(slip, [slip, *heads, p(12, "General Manager Principal Engineer")]) == [
        ("Ge neral", "General", "split-word")]


def test_the_suggestion_keeps_the_page_casing():
    slip = p(4, "MESSAGE FROM THE GE NERAL MANAGER")
    nodes = [slip, p(2, "GENERAL MANAGER"), p(12, "THE GENERAL FUND")]
    assert suggested(slip, nodes) == [("GE NERAL", "GENERAL", "split-word")]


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


def test_a_zip_at_the_end_of_an_address_line_is_a_candidate():
    lines = ["Englewood, CO 8011O", "Phone 303-555-0100"]
    node = p(5, " ".join(lines), lines=lines)
    assert suggested(node, [node]) == [("8011O", "80110", "zip-digit")]
