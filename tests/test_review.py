"""The review queue read from the ledger."""

from __future__ import annotations

import pytest

from reflow.analyze import review
from reflow.model import Document, Fact, Node, PageInfo, Role, Source


def build(*nodes: Node, pages: int = 2, lang: str | None = "en-US", **page_facts) -> Document:
    infos = [PageInfo(number=n, width=612, height=792, facts=page_facts.get(f"p{n}", []))
             for n in range(1, pages + 1)]
    return Document(root=Node(Role.DOC, children=list(nodes)), pages=infos,
                    meta={"lang": lang} if lang else {})


queue = review.queue


def test_figure_without_alt_is_an_error_with_the_old_needs_name():
    fig = Node(Role.FIGURE, page=1, bbox=(10.0, 20.0, 110.0, 220.0), confidence=0.6,
               attrs={"needs": "alt", "alt": None})
    [item] = queue(build(fig))
    assert item["severity"] == "error" and item["needs"] == "alt" and item["warn"] is None
    assert item["label"] == "Figure missing alt text"
    assert item["id"] == fig.id and item["role"] == "figure" and item["page"] == 1
    assert item["bbox"] == [10.0, 20.0, 110.0, 220.0] and item["pageSize"] == [612, 792]
    assert item["alt"] is None and item["description"] is None and item["reasons"] == []


def test_a_shifted_month_grid_is_one_warning_on_its_table():
    from calendarpage import month_lines

    from reflow.analyze.layout import analyze
    from reflow.extract.pages import PageContent
    nodes = analyze([PageContent(1, 612, 792, images=[],
                                 lines=month_lines(2024, 7, 40, 100, shift=1))])
    items = [i for i in queue(build(*nodes, pages=1)) if i["warn"] == "calendar-grid-mismatch"]
    [item] = items
    assert item["role"] == "table" and item["severity"] == "warning"
    assert item["label"] == "Printed month whose dates are not the month's"


def test_page_fact_makes_a_page_item_and_a_node_item_only_below_threshold():
    sturdy = Node(Role.P, page=1, text="stays", confidence=0.9)        # 0.9 - 0.3 = 0.6 >= 0.4
    shaky = Node(Role.P, page=1, text="drops", confidence=0.6)         # 0.6 - 0.3 = 0.3 < 0.4
    doc = build(sturdy, shaky,
                p1=[Fact("order-disagreement", Source.DOCLING, "blocks 3-7 first")])
    items = queue(doc)
    assert [i["id"] for i in items] == ["page:1", shaky.id]
    page_item, node_item = items
    assert (page_item["role"], page_item["page"], page_item["bbox"]) == ("page", 1, None)
    assert page_item["pageSize"] == [612, 792] and page_item["severity"] == "warning"
    assert page_item["warn"] == "order-disagreement" and page_item["text"] == "blocks 3-7 first"
    assert node_item["warn"] == "low-confidence"
    assert node_item["reasons"] == ["Reading order disputed by another engine"]


ENGLISH = ("the and of to is are with for that this from which have has were was be it a in "
           "on as by an at or not but all can their there would about more other into than "
           ) * 6


def test_language_item_keeps_its_shape():
    doc = build(Node(Role.P, page=1, text=ENGLISH), lang="es")
    [item] = queue(doc)
    assert (item["role"], item["page"], item["severity"]) == ("doc", None, "warning")
    assert item["warn"] == "language-mismatch" and item["needs"] is None
    assert item["label"] == "Document language contradicts the text"
    assert item["id"] == doc.root.id and item["source"] == "heuristic"
    assert item["confidence"] == 1.0 and item["pageSize"] is None


def test_artifacts_are_skipped_and_a_clean_document_has_no_items():
    doc = build(Node(Role.ARTIFACT, page=1, text="header", confidence=0.1),
                Node(Role.P, page=1, text="fine", confidence=0.9))
    assert queue(doc) == []


def test_order_is_document_items_then_each_page_with_its_nodes_worst_page_first():
    p1 = Node(Role.FIGURE, page=1, attrs={"needs": "alt"})
    p2a = Node(Role.TABLE, page=2, attrs={"warn": "table-collapsed"})
    p2b = Node(Role.P, page=2, text="weak", confidence=0.1)
    doc = build(Node(Role.P, page=1, text=ENGLISH), p1, p2a, p2b, lang="es",
                p2=[Fact("order-disagreement", Source.DOCLING)])
    doc.root.fact("title-suspect", Source.HEURISTIC)
    ids = [i["id"] for i in queue(doc)]
    assert ids == [doc.root.id, doc.root.id, "page:2", p2a.id, p2b.id, p1.id]


def pages_of(doc: Document) -> list[int]:
    """The pages of the queue's paged items, in walk order, each once."""
    return list(dict.fromkeys(i["page"] for i in queue(doc) if i["page"] is not None))


def test_a_page_error_comes_first_then_a_page_warning():
    weakest = Node(Role.P, page=1, text="weakest", confidence=0.05)
    doc = build(weakest, pages=3, p2=[Fact("scan-noisy", Source.OCR)],
                p3=[Fact("scan-noisy", Source.OCR), Fact("ocr-missing", Source.OCR)])
    assert [i["id"] for i in queue(doc)] == ["page:3", "page:2", weakest.id]


def test_a_dismissed_page_fact_does_not_rank_its_page():
    doc = build(Node(Role.P, page=1, text="shaky", confidence=0.3),
                Node(Role.P, page=2, text="weak", confidence=0.1),
                p1=[Fact("scan-noisy", Source.OCR)])
    page_item = queue(doc)[0]
    assert page_item["id"] == "page:1"
    doc.meta["decisions"] = {"ledger": {"dismissed": [{"finding": f["id"]} for f in page_item["findings"]]}}
    assert pages_of(doc) == [2, 1]


def test_the_walk_is_read_from_the_model_and_stores_nothing():
    """A stored trust fact would be scored again, so a read leaves the model as it was, and the
    reloaded document (document.json) gives the same walk."""
    doc = build(Node(Role.P, page=1, text="link", confidence=0.9,
                     facts=[Fact("link-unresolved", Source.HEURISTIC)]),
                Node(Role.P, page=2, text="weak", confidence=0.2),
                p1=[Fact("scan-noisy", Source.OCR)])
    first = queue(doc)
    model = doc.to_dict()
    assert review.items(doc) == first and doc.to_dict() == model
    assert review.items(Document.from_dict(model)) == first


def test_repeated_low_confidence_items_collapse_per_page_and_reason():
    first = Node(Role.P, page=1, text="first", confidence=0.3)
    second = Node(Role.H2, page=1, text="second", confidence=0.2)
    other_page = Node(Role.P, page=2, text="third", confidence=0.2)
    other_reason = Node(Role.P, page=1, text="different", confidence=0.2,
                        facts=[Fact("untagged", Source.TAGS)])
    fig = Node(Role.FIGURE, page=1, attrs={"needs": "alt"})
    doc = build(first, second, other_page, other_reason, fig)
    items = queue(doc)
    assert [i["id"] for i in items] == [first.id, other_reason.id, fig.id, other_page.id]
    grouped = items[0]
    assert grouped["group"] == {"nodeIds": [first.id, second.id]}
    assert grouped["text"] == "2 blocks on this page. first"
    assert grouped["confidence"] == 0.2
    assert grouped["warn"] == "low-confidence"
    assert "group" not in items[-1]
    assert review.items(doc) == items == queue(doc)


def test_repeated_errors_remain_individually_reviewable():
    nodes = [Node(Role.FIELD, page=1, text=f"field {n}",
                  facts=[Fact("ocr-image-text", Source.OCR),
                         Fact("label-missing", Source.HEURISTIC)]) for n in range(2)]
    items = queue(build(*nodes))
    assert [i["id"] for i in items] == [node.id for node in nodes]
    assert all(i["severity"] == "error" and "group" not in i for i in items)


def test_docling_order_disagreement_alone_makes_no_item_but_corroborates():
    """A resnet-p1-style Docling misordering of a two-column page: no page item, and a node
    is queued only when other doubt already has it near its threshold."""
    left = Node(Role.P, page=1, text="left column", bbox=(50.0, 250.0, 287.0, 420.0),
                confidence=0.9)
    right = Node(Role.P, page=1, text="right column", bbox=(309.0, 360.0, 545.0, 490.0),
                 confidence=0.9)
    shaky = Node(Role.P, page=1, text="doubtful", bbox=(50.0, 430.0, 287.0, 500.0),
                 confidence=0.45)
    fact = Fact("order-disagreement-docling", Source.DOCLING, "tau 0.38", {"tau": 0.38})
    items = queue(build(left, right, shaky, p1=[fact]))
    assert [i["id"] for i in items] == [shaky.id]
    assert items[0]["warn"] == "low-confidence"
    assert not any(i["role"] == "page" for i in items)
    assert left.confidence == pytest.approx(0.8) and right.confidence == pytest.approx(0.8)


def test_an_ocr_suggestion_item_shows_the_reading_the_suggestion_the_rule_and_the_box():
    from reflow.analyze.ocr_words import flag
    text = "Englewood, CO 8011O"
    node = Node(Role.P, page=1, bbox=(72.0, 100.0, 300.0, 112.0), text=text, source=Source.OCR)
    doc = build(node)
    flag(doc, None)
    [item] = queue(doc)
    assert item["severity"] == "warning" and item["label"] == "OCR reading may be wrong"
    assert item["text"] == text
    [suggestion] = item["suggestions"]
    assert {k: suggestion[k] for k in ("was", "now", "rule", "bbox")} == {
        "was": "8011O", "now": "80110", "rule": "zip-digit", "bbox": [72.0, 100.0, 300.0, 112.0]}
    assert set(suggestion) == {"was", "now", "rule", "bbox", "anchor", "before", "after", "id"}
    assert "ocr-suggestion" in [f["code"] for f in item["findings"]]


# Review targets: every fact's boxes, tagged with its code.

A, B = [10.0, 20.0, 110.0, 40.0], [50.0, 300.0, 250.0, 330.0]


def published(doc: Document) -> list[dict]:
    """The queue as review.json publishes it."""
    import json
    return json.loads(json.dumps(queue(doc)))


def test_a_collapsed_group_holds_every_member_s_targets():
    nodes = [Node(Role.P, page=1, text=f"line {n}", confidence=0.3,
                  facts=[Fact("ocr-image-text", Source.OCR, data={"box": box})])
             for n, box in enumerate((A, B))]
    [item] = published(build(*nodes))
    assert item["group"] == {"nodeIds": [n.id for n in nodes]}
    assert item["targets"] == [{"code": "ocr-image-text", "box": A},
                               {"code": "ocr-image-text", "box": B}]


def _unread(page, box, code):
    fig = Node(Role.FIGURE, page=page, bbox=box, attrs={"unread": True, "alt": "a note"})
    fig.fact(code, Source.HEURISTIC, "", box=list(box))
    return fig


def test_unread_figures_give_one_error_per_page_and_code_with_every_crop():
    a = _unread(1, (10.0, 10.0, 100.0, 50.0), "unread-text")
    b = _unread(1, (10.0, 300.0, 200.0, 350.0), "unread-text")
    c = _unread(1, (300.0, 300.0, 400.0, 350.0), "unread-handwriting")
    other = _unread(2, (10.0, 10.0, 100.0, 50.0), "unread-text")
    items = queue(build(a, b, c, other))
    assert [(i["page"], i["label"], i["severity"]) for i in items] == [
        (1, "Writing OCR could not read", "error"), (1, "Handwriting not transcribed", "error"),
        (2, "Writing OCR could not read", "error")]
    grouped = items[0]
    assert grouped["id"] == a.id and grouped["bbox"] == list(a.bbox)
    assert grouped["group"] == {"nodeIds": [a.id, b.id], "boxes": [list(a.bbox), list(b.bbox)]}
    assert grouped["targets"] == [{"code": "unread-text", "box": list(a.bbox)},
                                  {"code": "unread-text", "box": list(b.bbox)}]
    assert "group" not in items[1] and "group" not in items[2]


# Anchors, finding ids and suggestion ids: what a reviewer's decision copies.


def test_a_node_item_lists_one_finding_per_severe_fact_with_a_stable_id():
    from reflow.analyze.anchors import finding_id, node_scope
    node = Node(Role.P, page=1, bbox=(10.0, 20.0, 110.0, 40.0), text="Some text",
                facts=[Fact("ocr-image-text", Source.OCR, "from an image", {"box": A}),
                       Fact("unicode-errors", Source.OCR, "lost", {"box": B})])
    [item] = published(build(node))
    scope = node_scope(node)
    assert item["findings"] == [
        {"code": "ocr-image-text", "severity": "warning",
         "id": finding_id(scope, "ocr-image-text", "from an image", {"box": A})},
        {"code": "unicode-errors", "severity": "warning",
         "id": finding_id(scope, "unicode-errors", "lost", {"box": B})}]
    [again] = published(build(Node(Role.P, page=1, bbox=(10.0, 20.0, 110.0, 40.0),
                                   text="Some text", facts=node.facts)))
    assert again["findings"] == item["findings"]   # the id follows the evidence, not the node id


def test_node_and_figure_items_carry_an_anchor_and_page_items_do_not():
    from reflow.analyze.anchors import anchor_of
    para = Node(Role.P, page=1, bbox=(10.04, 20.0, 110.0, 40.0), text="weak", confidence=0.2)
    fig = Node(Role.FIGURE, page=1, bbox=(10.0, 60.0, 110.0, 160.0),
               attrs={"needs": "alt", "crop_sha": "fedcba9876543210"})
    items = queue(build(para, fig, p2=[Fact("ocr-missing", Source.OCR)]))
    by_id = {i["id"]: i for i in items}
    assert by_id[para.id]["anchor"] == anchor_of(para).to_dict()
    assert by_id[para.id]["anchor"]["bbox"] == [10.0, 20.0, 110.0, 40.0]
    assert by_id[fig.id]["anchor"]["crop_sha"] == "fedcba9876543210"
    assert by_id[fig.id]["anchor"]["text_sha"] == "" and by_id[fig.id]["anchor"]["hint"] == fig.id
    assert "anchor" not in by_id["page:2"]


