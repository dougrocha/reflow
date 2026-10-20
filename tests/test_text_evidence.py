from reflow.analyze.review import queue
from reflow.analyze.text_evidence import flag_text, ligature_repairs, unfinished_reason
from reflow.model import Document, Node, PageInfo, Role, Source


def _doc(*blocks: Node) -> Document:
    doc = Document(Node(Role.DOC), pages=[PageInfo(1, 612, 792), PageInfo(2, 612, 792)])
    doc.meta["lang"] = "en"
    doc.root.children = list(blocks)
    return doc


def test_open_parenthesis_and_dangling_word_end_mid_sentence():
    assert unfinished_reason("You do not certify your TIN (see the instructions for")
    assert unfinished_reason("Certify that FATCA code(s) is correct. See What Is")
    assert unfinished_reason("It applies to accounts (including joint accounts) held in") is not None


def test_finished_endings_are_left_alone():
    assert unfinished_reason("Certify that you are not subject to backup withholding; or") is None
    assert unfinished_reason("Part II for details);") is None
    assert unfinished_reason("The payee must file Form W-9 (see below).") is None
    assert unfinished_reason("Section 3 of the") is not None
    assert unfinished_reason("Name of") is None   # a label, too short to judge
    assert unfinished_reason("Send it to the IRS") is None


def test_ligature_repairs_need_an_impossible_letter_pair():
    assert ligature_repairs("specifcally") == ["specifically"]
    assert ligature_repairs("confned") == ["confined"]
    assert ligature_repairs("often") == []
    assert ligature_repairs("software") == []
    assert ligature_repairs("OFCE") == []


def test_unfinished_block_is_a_review_item_only_when_content_follows_on_its_page():
    broken = Node(Role.LI, page=1, text="Claim it (see the instructions for", confidence=0.7)
    rest = Node(Role.P, page=1, text="Part II for details);", confidence=0.7)
    last_on_page = Node(Role.P, page=1, text="Payments are due in the", confidence=0.7)
    next_page = Node(Role.P, page=2, text="year after filing.", confidence=0.7)
    doc = _doc(broken, rest, last_on_page, next_page)
    assert flag_text(doc) == {"unfinished-sentence": 1, "dropped-ligature": 0}
    assert flag_text(doc)["unfinished-sentence"] == 0   # idempotent
    items = queue(doc)
    assert [(i["warn"], i["id"] == broken.id) for i in items] == [("unfinished-sentence", True)]


def test_dropped_ligature_is_reported_once_per_page_and_skips_ocr():
    a = Node(Role.P, page=1, text="The rule has specifcally been confned.", confidence=0.7)
    b = Node(Role.P, page=1, text="A second ofcial note.", confidence=0.7)
    c = Node(Role.P, page=2, text="Another ofcial note.", confidence=0.7)
    ocr = Node(Role.P, page=2, text="Scanned confned text", confidence=0.7, source=Source.OCR)
    doc = _doc(a, b, c, ocr)
    assert flag_text(doc)["dropped-ligature"] == 2
    assert [f.code for f in a.facts] == ["dropped-ligature"]
    assert b.facts == [] and ocr.facts == []
    assert "specifcally (for specifically)" in a.facts[0].detail
    assert {(i["severity"], i["label"]) for i in queue(doc)} == {
        ("error", "Words missing the letters of a fi ligature")}


def test_a_column_that_wraps_to_the_top_is_not_a_broken_sentence():
    bottom = Node(Role.P, page=1, text="Payments are due in the", bbox=(50, 700, 280, 720))
    top_of_next_column = Node(Role.P, page=1, text="year after filing.", bbox=(320, 90, 560, 110))
    doc = _doc(bottom, top_of_next_column)
    assert flag_text(doc)["unfinished-sentence"] == 0
