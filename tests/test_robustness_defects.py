"""The defect-injection harness's own logic (tests/robustness/defects.py and inject.py), without
converting or rendering anything: each defect on a small hand-built document, and the rule for
which review items catch a defect."""

from __future__ import annotations

import random

import pytest
from robustness.defects import DEFECTS

from reflow.analyze.sections import nest_sections
from reflow.model import Document, Node, PageInfo, Role, make_id

DEFECT = {d.id: d for d in DEFECTS}


def _node(role: Role, text: str, y: float, page: int = 1) -> Node:
    bbox = (72.0, y, 500.0, y + 12)
    return Node(role, id=make_id(page, bbox, text), page=page, bbox=bbox, text=text)


def _doc() -> Document:
    """Two sections of prose and a table on page 1, one more section on page 2."""
    rows = [Node(Role.TR, id=f"r{i}", page=1, children=[_node(Role.TD, a, 300 + 20 * i),
                                                         _node(Role.TD, b, 300 + 20 * i)])
            for i, (a, b) in enumerate([("Model", "Error"), ("Plain 18", "27.94"),
                                        ("ResNet 34", "25.03"), ("ResNet 50", "22.85")])]
    flat = [
        _node(Role.H1, "Annual report", 40),
        _node(Role.H2, "First section", 70),
        _node(Role.P, "The staff filed five official files after the check.", 90),
        _node(Role.P, "Our office flew the flag of the field team in 2024.", 110),
        _node(Role.H3, "A smaller part", 140),
        _node(Role.P, "Each fluent reader will find it in the right order.", 160),
        _node(Role.H2, "Second section", 200),
        Node(Role.TABLE, id="t1", page=1, bbox=(72.0, 300.0, 500.0, 380.0), children=rows,
             attrs={"rows": 4, "header_rows": 1}),
        _node(Role.H2, "Third section", 60, page=2),
        _node(Role.P, "Nothing on this page is tested by a spec at all.", 80, page=2),
    ]
    root = Node(Role.DOC, id="doc", children=nest_sections(flat), attrs={"title": "Annual report"})
    return Document(root, [PageInfo(1, 612, 792), PageInfo(2, 612, 792)])


@pytest.mark.parametrize("defect", DEFECT)
def test_every_defect_changes_page_one_and_round_trips(defect):
    doc = _doc()
    before = doc.to_json(indent=None)
    damage = DEFECT[defect].mutate(doc, random.Random(1), frozenset({1}))
    after = doc.to_json(indent=None)
    assert after != before
    assert damage.pages == {1} and damage.boxes.get(1) and damage.note
    assert Document.from_json(after).to_json(indent=None) == after
