"""Reading-order agreement with the tag tree (#58)."""

from reflow.analyze import order_evidence as oe
from reflow.model import BBox, Document, Fact, Node, PageInfo, Role, Source


def block(i, text=None):
    top = 10.0 + 20 * i
    return oe.Block((10.0, top, 100.0, top + 10), tuple(oe.words(text or f"word{i} alpha{i} beta{i}")))


def test_words_normalizes():
    assert oe.words("FIne, Ünï-code") == ["fine", "ünï", "code"]


def test_same_order_agrees():
    blocks = [block(i) for i in range(8)]
    verdict = oe.compare_page(1, Source.TAGS, blocks, blocks)
    assert verdict and verdict.tau == 1.0 and not verdict.disagrees and verdict.matched == 8


def test_swapped_regions_disagree():
    blocks = [block(i) for i in range(8)]
    witness = blocks[4:] + blocks[:4]
    verdict = oe.compare_page(1, Source.TAGS, blocks, witness)
    assert verdict and verdict.disagrees and verdict.tau < 0.5


def test_reversed_is_minus_one():
    blocks = [block(i) for i in range(8)]
    assert oe.compare_page(1, Source.TAGS, blocks, blocks[::-1]).tau == -1.0


def test_too_few_matches_has_no_verdict():
    blocks = [block(i) for i in range(oe.MIN_MATCHED - 1)]
    assert oe.compare_page(1, Source.TAGS, blocks, blocks) is None


def test_order_inside_one_witness_block_follows_its_text():
    # one tagged paragraph holds six boxes; the text order inside it is the witness order
    texts = [f"option{i} label{i} extra{i}" for i in range(6)]
    big = oe.Block((0.0, 0.0, 100.0, 70.0), tuple(w for t in texts for w in oe.words(t)))
    boxes = [oe.Block((0.0, 10.0 * i, 100.0, 10.0 * i + 9), tuple(oe.words(t)))
             for i, t in enumerate(texts)]
    assert oe.compare_page(1, Source.TAGS, boxes, [big]).tau == 1.0
    assert oe.compare_page(1, Source.TAGS, boxes[::-1], [big]).tau == -1.0


def test_all_tied_is_none():
    assert oe.kendall_tau_b([(0, None)] * 4) is None


def test_node_blocks_open_wrappers_and_skip_artifacts():
    def p(i):
        return Node(Role.P, text=f"para{i} one two", page=1, bbox=(10.0, 20.0 * i, 90.0, 20.0 * i + 10))
    lst = Node(Role.LIST, children=[Node(Role.LI, text="item one two", page=1,
                                         bbox=(10.0, 100.0, 90.0, 110.0))])
    art = Node(Role.ARTIFACT, text="running head", page=1, bbox=(0.0, 0.0, 50.0, 8.0))
    got = oe.node_blocks([p(1), art, lst, p(2)])
    assert [b.words[0] for b in got[1]] == ["para1", "item", "para2"]


def test_flag_adds_one_fact_per_page_and_source():
    doc = Document(root=Node(Role.DOC), pages=[PageInfo(number=1, width=100, height=100)])
    bad = oe.OrderAgreement(1, Source.TAGS, 0.2, 9, 10)
    good = oe.OrderAgreement(1, Source.DOCLING, 1.0, 9, 10)
    assert oe.flag(doc, [bad, good]) == [bad]
    assert oe.flag(doc, [bad]) == []
    facts = doc.pages[0].facts
    assert [(f.code, f.source) for f in facts] == [("order-disagreement", Source.TAGS)]
    assert facts[0].data["tau"] == 0.2
    assert isinstance(facts[0], Fact)
