
import json

from reflow.model import Document, Fact, Node, PageInfo, Role, Source
from reflow.render.sidecars import page_sidecar, write_page_layouts


def _doc() -> Document:
    root = Node(Role.DOC, children=[
        Node(Role.H1, page=1, bbox=(72, 80, 300, 100), text="Title",
             attrs={"why": "large type", "secret": "x"}),
        Node(Role.TABLE, page=1, bbox=(72, 120, 500, 300), children=[
            Node(Role.TD, page=1, bbox=(72, 120, 200, 140), text="cell",
                 facts=[Fact("table-giant-cell", Source.HEURISTIC, "one cell")]),
        ]),
        Node(Role.P, page=2, bbox=(72, 80, 500, 120), text="Second page",
             facts=[Fact("role-agreement", Source.DOCLING)]),
    ])
    return Document(root=root, pages=[PageInfo(number=1, width=612, height=792),
                                      PageInfo(number=2, width=612, height=792)])


def test_a_sidecar_holds_the_pages_nodes_with_inspector_attrs_and_facts():
    side = page_sidecar(_doc(), 1)
    assert set(side) == {"n", "w", "h", "sections", "nodes", "orders", "labels", "review"}
    assert (side["n"], side["w"], side["h"]) == (1, 612, 792)
    assert side["sections"] == []
    assert set(side["nodes"][0]) == {"id", "role", "bbox", "source", "confidence", "text",
                                     "attrs", "facts"}
    # walk order, table cells included; attrs cut to the inspector's keys; facts as dicts
    assert [n["role"] for n in side["nodes"]] == ["h1", "table", "td"]
    assert all(n["bbox"] for n in side["nodes"])
    assert side["nodes"][0]["attrs"] == {"why": "large type"}
    assert side["nodes"][2]["facts"] == [
        Fact("table-giant-cell", Source.HEURISTIC, "one cell").to_dict()]


def test_review_lists_only_nodes_with_a_severity_fact():
    side = page_sidecar(_doc(), 1)
    assert side["review"] == [side["nodes"][2]["id"]]
    assert page_sidecar(_doc(), 2)["review"] == []




def test_a_written_sidecar_holds_its_text_as_published(tmp_path):
    node = Node(Role.P, page=1, bbox=(72, 80, 300, 100), text="\uf0b7 Fee\x07sche\x02dule",
                attrs={"why": "a\x07b"},
                facts=[Fact("unicode-errors", Source.HEURISTIC, "lost \uf0b7 here", {"was": "\uf0b7x"})])
    doc = Document(root=Node(Role.DOC, children=[node]),
                   pages=[PageInfo(number=1, width=612, height=792)])
    assert write_page_layouts(doc, tmp_path) == 1
    [written] = json.loads((tmp_path / "layout" / "0001.json").read_text(encoding="utf-8"))["nodes"]
    assert (written["id"], written["text"], written["attrs"]) == (
        node.id, " Fee schedule", {"why": "a b"})
    assert written["facts"][0]["detail"] == "lost  here"
    assert written["facts"][0]["data"] == {"was": "x"}
    assert node.text == "\uf0b7 Fee\x07sche\x02dule"   # the model keeps what was read
