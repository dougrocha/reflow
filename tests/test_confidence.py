"""The confidence scorer, the facts it adds to a document and the bridge from legacy node attributes."""

from __future__ import annotations

import pytest

from reflow.analyze.confidence import CODES, apply, legacy_facts, score
from reflow.model import Document, Fact, Node, PageInfo, Role, Source


def doc_of(*nodes: Node, pages: list[PageInfo] | None = None) -> Document:
    return Document(root=Node(Role.DOC, children=list(nodes)),
                    pages=pages or [PageInfo(number=1, width=612, height=792)])


def codes(facts: list[Fact]) -> list[str]:
    return [f.code for f in facts]


def test_score_adds_weights_and_clamps():
    prior = Fact("prior", Source.HEURISTIC, data={"value": 0.7})
    s = score([prior, Fact("table-collapsed", Source.HEURISTIC)])
    assert s.value == pytest.approx(0.4)
    assert s.reasons == (CODES["table-collapsed"].label,)
    low = score([Fact("prior", Source.HEURISTIC, data={"value": 0.2}),
                 Fact("table-collapsed", Source.HEURISTIC),
                 Fact("unicode-errors", Source.HEURISTIC)])
    assert low.value == 0.0
    high = score([Fact("prior", Source.HEURISTIC, data={"value": 0.95}),
                  Fact("tag-alt", Source.TAGS), Fact("tag-scope", Source.TAGS)])
    assert high.value == 1.0


def test_a_page_fact_with_regions_lowers_only_the_nodes_in_them():
    # Redo OCR read only the page's textless bands: its own visible title is not OCR text.
    band = Fact("ocr-page", Source.OCR, data={"reason": "textless-band", "mode": "redo",
                                              "region_boxes": [0, 160, 612, 1008]})
    title = Node(Role.H1, page=1, bbox=(170, 70, 440, 130), confidence=0.6)
    body = Node(Role.P, page=1, bbox=(80, 200, 540, 260), confidence=0.6)
    unplaced = Node(Role.P, page=1, confidence=0.6)
    apply(doc_of(title, body, unplaced, pages=[PageInfo(1, 612, 1008, facts=[band])]))
    assert title.confidence == pytest.approx(0.6)
    assert body.confidence == pytest.approx(0.35) and unplaced.confidence == pytest.approx(0.35)


def bridged(role: Role = Role.P, source: Source = Source.HEURISTIC, **attrs) -> list[Fact]:
    return legacy_facts(Node(role, page=1, attrs=attrs, source=source))


def test_needs_alt_and_label():
    assert codes(bridged(Role.FIGURE, needs="alt")) == ["alt-missing"]
    assert codes(bridged(Role.FIELD, needs="label")) == ["label-missing"]
    assert bridged(Role.FIGURE) == []
