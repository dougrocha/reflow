"""Fact, Span and Node.fact: the JSON round trip, and old JSON still loads."""

import json

from reflow.model import Document, Fact, Node, PageInfo, Role, Source, Span


def test_facts_and_spans_round_trip():
    node = Node(Role.P, page=1, bbox=(0, 0, 10, 10), text="see page 12",
                facts=[Fact("order-disagreement", Source.DOCLING, "tau 0.4", {"tau": 0.4})],
                spans=[Span(4, 11, "link", "#p12")])
    page = PageInfo(1, 612, 792, facts=[Fact("ocr-page", Source.OCR)])
    doc = Document(root=Node(Role.DOC, children=[node]), pages=[page])
    again = Document.from_json(doc.to_json())
    assert again.root.children[0].facts == node.facts
    assert again.root.children[0].spans == node.spans
    assert again.pages[0].facts == page.facts


def test_old_json_without_facts_still_loads():
    raw = {"schema": 1, "meta": {}, "pages": [{"number": 1, "width": 612, "height": 792,
                                                 "rotation": 0, "kind": "born_digital",
                                                 "char_count": 3, "image_coverage": 0.0}],
           "root": {"id": "0:a", "role": "doc", "confidence": 1.0, "source": "heuristic"}}
    doc = Document.from_dict(json.loads(json.dumps(raw)))
    assert doc.root.facts == [] and doc.pages[0].facts == []


def test_flow_opens_sections_and_keeps_other_containers_whole():
    para = Node(Role.P, page=1, text="a")
    lst = Node(Role.LIST, page=1, children=[Node(Role.LI, page=1, text="x")])
    head = Node(Role.H2, page=1, text="H")
    inner = Node(Role.SECTION, children=[Node(Role.H3, page=1, text="h3")])
    section = Node(Role.SECTION, children=[head, lst, inner])
    doc = Document(root=Node(Role.DOC, children=[para, section]))
    assert [n.role for n in doc.flow()] == [Role.P, Role.H2, Role.LIST, Role.H3]
