"""Heuristics + AI polish (analyze.polish): an AI-drafted heading edit is applied and labelled."""

from __future__ import annotations

import json

from reflow.analyze import polish
from reflow.model import Node, Role


def p(text: str, role: Role = Role.P, y: float = 0.0) -> Node:
    return Node(role, page=1, bbox=(10.0, y, 200.0, y + 10), text=text)


def edits(*items: dict) -> str:
    full = [{"op": "", "block": "", "blocks": [], "level": 0, "after": "", **e} for e in items]
    return json.dumps({"edits": full})


def test_a_heading_edit_is_applied_and_labelled_ai_drafted():
    blocks = [p("Part I", y=0), p("Some text", y=20)]
    new, counts = polish.polish_page(blocks, edits({"op": "heading", "block": "b1", "level": 2}), "m")
    assert counts == {"heading": 1, "applied": 1}
    assert new[0].role == Role.H2 and blocks[0].role == Role.P   # the edit worked on a copy
    assert new[0].attrs["provenance"] == "ai-drafted" and new[0].attrs["reviewed"] is False
    assert {f.code for f in new[0].facts} >= {"ai-drafted", "ai-polished"}
