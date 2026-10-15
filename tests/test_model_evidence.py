"""The phase-next scaffold: Fact and Span round-trip, and the old JSON still loads."""

import json

import pytest

from reflow.analyze import confidence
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


def test_empty_facts_and_spans_add_no_keys():
    d = Node(Role.P, page=1, text="x").to_dict()
    assert "facts" not in d and "spans" not in d
    assert "facts" not in PageInfo(1, 612, 792).to_dict()


def test_old_json_without_facts_still_loads():
    raw = {"schema": 1, "meta": {}, "pages": [{"number": 1, "width": 612, "height": 792,
                                                 "rotation": 0, "kind": "born_digital",
                                                 "char_count": 3, "image_coverage": 0.0}],
           "root": {"id": "0:a", "role": "doc", "confidence": 1.0, "source": "heuristic"}}
    doc = Document.from_dict(json.loads(json.dumps(raw)))
    assert doc.root.facts == [] and doc.pages[0].facts == []


def test_code_registry_is_well_formed():
    for code, spec in confidence.CODES.items():
        assert code == code.lower() and " " not in code
        assert -1.0 <= spec.weight <= 1.0
        assert spec.severity in (None, "error", "warning")
        assert spec.scope in ("node", "page", "doc")
    for role, threshold in confidence.ROLE_THRESHOLD.items():
        assert isinstance(role, Role) and 0 < threshold < 1


def test_scaffold_is_not_implemented_yet():
    with pytest.raises(NotImplementedError):
        confidence.score([])
    with pytest.raises(NotImplementedError):
        Document(root=Node(Role.DOC)).flow()
