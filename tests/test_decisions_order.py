"""A reviewer's move of one block beside another on its page: read, matched, applied, undone and orphaned."""

from __future__ import annotations

from itertools import permutations
from random import Random

import decisions_kit as kit
import pytest
from conftest import make_text_pdf
from lxml import html as lxml_html
from test_decisions_apply import (
    OTHER,
    PDF,
    alt_record,
    build,
    corrections,
    drafted_figure,
    finding_ids,
    rec,
    store,
    suggested,
    unchanged_but_decisions,
)
from test_decisions_apply import dismiss as dismissal
from test_decisions_headers import headers, plans
from testkit import no_build

from reflow import pipeline
from reflow.analyze import decisions_apply as da
from reflow.analyze import review
from reflow.analyze.anchors import anchor_of
from reflow.analyze.block_order import block_sha, page_ends, parts_pages
from reflow.analyze.sections import nest_sections
from reflow.convert import convert
from reflow.model import Document, Fact, Node, Role, Source
from reflow.render.sidecars import page_sidecar
from reflow.rerender import rerender


def at(top: float) -> tuple[float, float, float, float]:
    return (72.0, top, 300.0, top + 12)


def block(text: str, top: float, role: Role = Role.P, page: int = 1, children: list[Node] | None = None,
          **attrs) -> Node:
    return Node(role, page=page, bbox=at(top), text=text, attrs=attrs, children=children)


def paragraphs(names: str = "abcd") -> list[Node]:
    return [block(name, 100.0 + 40 * i) for i, name in enumerate(names)]


def ref(node: Node) -> dict:
    return {"anchor": anchor_of(node).to_dict(), "sha": block_sha(node)}


def move(node: Node, side: str, beside: Node, pdf: str = PDF, **extra) -> dict:
    return rec("move-block", pdf, block=ref(node), beside=ref(beside), side=side, **extra)


def order(parent: Node) -> str:
    return "".join(n.text or "-" for n in parent.children)


def ledger(doc: Document) -> dict:
    return doc.meta["decisions"]["ledger"]


def reasons(doc: Document) -> list[str]:
    return [o["reason"] for o in ledger(doc)["orphaned"]]


# -- applied, and undone -------------------------------------------------------------------------


@pytest.mark.parametrize("moved, side, beside, expected", [
    (0, "after", 2, "bcad"), (0, "before", 2, "bacd"), (3, "before", 1, "adbc"), (3, "after", 1, "abdc")])
def test_a_block_moves_to_the_side_it_was_sent_and_revert_brings_the_order_back(
        tmp_path, moved, side, beside, expected):
    nodes = paragraphs()
    doc = build(*nodes)
    start = doc.to_json()
    da.apply(doc, store(tmp_path, record := move(nodes[moved], side, nodes[beside])))
    assert order(doc.root) == expected
    [(node, fact)] = [(n, f) for n in doc.root.walk() for f in n.facts if f.source == Source.HUMAN]
    assert node is nodes[moved] and fact.code == "reviewed-order"
    assert fact.data == {"decision": record["id"], "side": side, "beside": nodes[beside].id}
    [entry] = ledger(doc)["applied"]
    assert (entry["id"], entry["node"], entry["now"]) == (record["id"], nodes[moved].id, side)
    saved = Document.from_json(doc.to_json())
    da.revert(saved)
    assert saved.to_json() == start


def test_moves_apply_in_store_order_each_to_the_result_of_the_one_before(tmp_path):
    a, b, c, e = nodes = paragraphs("abce")
    doc = build(*nodes)
    first, second = move(a, "after", c), move(b, "after", a)
    da.apply(doc, store(tmp_path, first, second))
    assert order(doc.root) == "cabe"
    da.apply(doc, store(tmp_path, second, first, name="swapped.jsonl"))
    assert order(doc.root) == "bcae"
    assert len(ledger(doc)["satisfied"]) == 1


def test_two_blocks_with_the_same_id_go_back_to_their_own_places(tmp_path):
    first, middle, last = block("same", 100), block("b", 140), block("same", 200)
    last.id = first.id
    last.attrs["italic"] = True
    doc = build(first, middle, last)
    start = doc.to_json()
    da.apply(doc, store(tmp_path, move(first, "after", last)))
    assert doc.root.children[2] is first
    da.revert(doc)
    assert doc.to_json() == start


def test_a_block_already_in_place_is_satisfied_and_a_running_header_between_does_not_count(tmp_path):
    a, b = paragraphs("ab")
    doc = build(a, block("Page 1", 120, Role.ARTIFACT), b)
    before = unchanged_but_decisions(doc)
    da.apply(doc, store(tmp_path, move(a, "before", b)))
    assert len(ledger(doc)["satisfied"]) == 1 and ledger(doc)["applied"] == []
    assert unchanged_but_decisions(doc) == before


def test_a_later_move_of_the_block_replaces_the_first_and_its_undo_brings_the_first_back(tmp_path):
    a, b, c, e = nodes = paragraphs("abce")
    doc = build(*nodes)
    first, second = move(a, "after", b), move(a, "after", e)
    da.apply(doc, store(tmp_path, first, second))
    assert order(doc.root) == "bcea"
    da.apply(doc, store(tmp_path, first, second, rec("undo", of=second["id"]), name="u.jsonl"))
    assert order(doc.root) == "bace"


def test_a_block_moves_after_its_heading_and_inside_a_box(tmp_path):
    heading, a, b = block("H", 80, Role.H2), *paragraphs("ab")
    c, e = block("c", 300), block("e", 340)
    box = Node(Role.BOX, page=1, bbox=(60.0, 290.0, 400.0, 360.0), children=[c, e])
    doc = build(*nest_sections([heading, a, b, box]))
    start = doc.to_json()
    records = [move(e, "before", c), move(box, "after", heading), move(b, "before", a)]
    for i, some in enumerate(permutations(records)):
        da.apply(doc, store(tmp_path, *some, name=f"{i}.jsonl"))
        assert reasons(doc) == []
        assert order(doc.root.children[0]) == "H-ba" and order(box) == "ec"
        # what a later decision copies from this build still names the same blocks
        assert block_sha(box) == records[1]["block"]["sha"]
        doc = Document.from_json(doc.to_json())
        da.revert(doc)
        assert doc.to_json() == start
        [section] = doc.root.children
        [box] = [n for n in section.children if n.role == Role.BOX]


def test_every_kind_of_decision_and_a_move_apply_and_revert_in_any_order(tmp_path):
    word = suggested("Ge neral rules", "Ge neral", "General", box=at(100))
    table, figure = plans(), drafted_figure()
    figure.page, figure.bbox = 1, (72.0, 400.0, 300.0, 500.0)
    last = block("Fee schedule", 600)
    last.facts.append(Fact("unfinished-sentence", Source.HEURISTIC, "stops"))
    doc = build(word, table, figure, last)
    start = doc.to_json()
    records = [corrections(doc, "General")[0], headers(table, 2, True), alt_record(figure),
               dismissal(finding_ids(doc)["unfinished-sentence"]),
               move(word, "after", table), move(table, "after", figure), move(figure, "before", last)]
    for i, some in enumerate((records, records[::-1], records[4:] + records[:4])):
        da.apply(doc, store(tmp_path, *some, name=f"{i}.jsonl"))
        got = ledger(doc)
        assert got["orphaned"] == [] and len(got["applied"] + got["satisfied"]) == 6
        assert len(got["dismissed"]) == 1
        assert word.text == "General rules" and block_sha(word) == records[4]["block"]["sha"]
        saved = Document.from_json(doc.to_json())
        da.revert(saved)
        assert saved.to_json() == start


# -- a move that a later one replaced ------------------------------------------------------------


def changed(nodes: list[Node], **first) -> list[dict]:
    """b after d, a after b, then b before c in place of the first."""
    a, b, c, e = nodes
    one = move(b, "after", e, **first)
    return [one, move(a, "after", b), move(b, "before", c, supersedes=one["id"])]


def test_a_changed_move_starts_from_the_order_the_reviewer_saw(tmp_path):
    doc = build(*(nodes := paragraphs()))
    start = doc.to_json()
    records = changed(nodes)
    da.apply(doc, store(tmp_path, *records[:2]))
    assert order(doc.root) == "cdba"
    for i in range(2):
        da.apply(doc, store(tmp_path, *records, name=f"{i}.jsonl"))
        assert order(doc.root) == "bcda" and reasons(doc) == []
        assert [e["id"] for e in ledger(doc)["applied"]] == [records[1]["id"], records[2]["id"]]
        doc = Document.from_json(doc.to_json())
    da.revert(doc)
    assert doc.to_json() == start


@pytest.mark.parametrize("undone, expected", [([2], "cdba"), ([0], "abcd"), ([0, 2], "bacd"), ([1], "abcd")])
def test_an_undone_move_is_left_out_of_the_order_the_others_start_from(tmp_path, undone, expected):
    doc = build(*(nodes := paragraphs()))
    records = changed(nodes)
    da.apply(doc, store(tmp_path, *records, *(rec("undo", of=records[i]["id"]) for i in undone)))
    assert order(doc.root) == expected and reasons(doc) == []


def test_a_move_to_where_the_replaced_one_put_the_block_is_applied(tmp_path):
    a, b, c = nodes = paragraphs("abc")
    doc = build(*nodes)
    first = move(a, "after", c)
    again = move(a, "after", c, supersedes=first["id"])
    da.apply(doc, store(tmp_path, first, again))
    assert order(doc.root) == "bca" and ledger(doc)["satisfied"] == []
    assert [e["id"] for e in ledger(doc)["applied"]] == [again["id"]]
    assert [f.data["decision"] for f in a.facts if f.code == "reviewed-order"] == [again["id"]]


def test_a_replaced_move_that_no_longer_matches_or_is_of_another_pdf_is_left_out(tmp_path):
    for name, first in (("pdf", {"pdf": OTHER}), ("text", {})):
        doc = build(*(nodes := paragraphs()))
        records = changed(nodes, **first)
        if name == "text":
            records[0]["block"]["sha"] = "0" * 16
        da.apply(doc, store(tmp_path, *records, name=f"{name}.jsonl"))
        assert order(doc.root) == "abcd" and reasons(doc) == []


def test_a_replaced_move_over_a_page_break_is_left_out(tmp_path):
    a, b, c = paragraphs("abc")
    last = block("runs on", 300, pages=[1, 2])
    doc = build(a, b, c, last, block("x", 60, page=2))
    first = move(a, "after", last)
    da.apply(doc, store(tmp_path, first, move(c, "before", a), move(a, "after", b, supersedes=first["id"])))
    assert doc.root.children[:4] == [c, b, a, last] and reasons(doc) == []


def test_a_figure_and_a_table_in_one_box_both_move(tmp_path):
    table = plans()
    figure = Node(Role.FIGURE, page=1, bbox=table.bbox, attrs={"crop_sha": "a" * 16})
    a, b = block("a", 600), block("b", 640)
    doc = build(figure, table, a, b)
    da.apply(doc, store(tmp_path, move(figure, "after", a), move(table, "after", b)))
    assert doc.root.children == [a, figure, b, table]
    assert [e["node"] for e in ledger(doc)["applied"]] == [figure.id, table.id]


def test_every_build_is_the_last_one_with_the_new_moves_made_in_it(tmp_path):
    random = Random(54)
    for run in range(60):
        nodes, inner = paragraphs("abcde"), [block(name, 500.0 + 40 * i) for i, name in enumerate("vwxyz")]
        box = Node(Role.BOX, page=1, bbox=(60.0, 490.0, 400.0, 700.0), children=inner)
        doc = build(*nodes, box)
        start, records, standing = doc.to_json(), [], {}
        for session in range(5):
            seen = {id(parent): list(parent.children) for parent in (doc.root, box)}
            for _ in range(random.randint(1, 3)):
                parent = random.choice((doc.root, box))
                node, beside = random.sample(parent.children, 2)
                side = random.choice(("before", "after"))
                old = standing.get(id(node))
                records.append(move(node, side, beside, **({"supersedes": old} if old else {})))
                standing[id(node)] = records[-1]["id"]
                siblings = seen[id(parent)]
                siblings.remove(node)
                siblings.insert(siblings.index(beside) + (side == "after"), node)
            da.apply(doc, store(tmp_path, *records, name=f"{run}-{session}.jsonl"))
            assert [doc.root.children, box.children] == list(seen.values()) and reasons(doc) == []
        da.revert(doc)
        assert doc.to_json() == start


# -- orphaned ------------------------------------------------------------------------------------


def orphaned(tmp_path, nodes: list[Node], record: dict, reason: str) -> str:
    doc = build(*nodes)
    before = unchanged_but_decisions(doc)
    da.apply(doc, store(tmp_path, record))
    assert reasons(doc) == [reason]
    assert unchanged_but_decisions(doc) == before
    [item] = [i for i in review.items(doc) if i["role"] == "decision"]
    return item["text"]


@pytest.mark.parametrize("end", [0, 1])
@pytest.mark.parametrize("reason, change", [
    ("no-node", {"bbox": at(500)}), ("no-node", {"page": 2}), ("ambiguous", None)])
def test_an_end_without_exactly_one_same_block_in_its_place_changes_nothing(tmp_path, end, reason, change):
    old, now = paragraphs("ab"), paragraphs("ab")
    if change is None:
        now.append(block("ab"[end], old[end].bbox[1] + 1))
    for key, value in (change or {}).items():
        setattr(now[end], key, value)
    orphaned(tmp_path, now, move(old[0], "after", old[1]), reason)


@pytest.mark.parametrize("end", [0, 1])
def test_a_table_with_another_word_and_a_figure_with_another_picture_have_changed(tmp_path, end):
    def pair(table: Node, crop: str) -> list[Node]:
        both = [table, block("Map", 400, Role.FIGURE, crop_sha=crop * 16)]
        return both if end else both[::-1]
    old = pair(plans(), "a")
    for name, now in (("word", pair(plans(first="Silver"), "a")), ("picture", pair(plans(), "b"))):
        text = orphaned(tmp_path / name, now, move(old[0], "after", old[1]), "block-changed")
        assert "has changed since" in text


def test_a_move_made_on_another_pdf_and_two_moves_of_one_block_change_nothing(tmp_path):
    a, b, c = nodes = paragraphs("abc")
    orphaned(tmp_path, nodes, move(a, "after", c, pdf=OTHER), "other-pdf")
    doc = build(*nodes)
    nudged = move(a, "after", b)
    nudged["block"]["anchor"]["bbox"][1] -= 2
    da.apply(doc, store(tmp_path, nudged, move(a, "after", c), name="two.jsonl"))
    assert reasons(doc) == ["conflict", "conflict"] and order(doc.root) == "abc"


@pytest.mark.parametrize("role", [Role.H2, Role.NOTE, Role.CAPTION, Role.FIELD])
def test_a_heading_a_note_a_caption_and_a_field_do_not_move(tmp_path, role):
    fixed, a = block("x", 80, role), block("a", 100)
    orphaned(tmp_path, nest_sections([fixed, a]), move(fixed, "after", a), "not-movable")


def test_nothing_goes_before_a_heading_or_beside_itself(tmp_path):
    heading, a = block("H", 80, Role.H2), block("a", 100)
    for name, beside in (("heading", heading), ("itself", a)):
        orphaned(tmp_path / name, nest_sections([heading, a]), move(a, "before", beside), "not-movable")


def test_two_blocks_of_different_sections_or_boxes_stay_apart(tmp_path):
    def nodes() -> list[Node]:
        return [block("a", 60), block("H", 80, Role.H2), block("b", 100),
                Node(Role.BOX, page=1, bbox=(60.0, 290.0, 400.0, 360.0), children=[block("c", 300)])]
    a, _, b, box = nodes()
    for name, other in (("section", a), ("box", box.children[0])):
        text = orphaned(tmp_path / name, nest_sections(nodes()), move(b, "after", other), "other-parent")
        assert "not in the same section or box" in text


def bullets(text: str, top: float, page: int, **attrs) -> Node:
    return block("", top, Role.LIST, page, [block(text, top, Role.LI, page)], **attrs)


@pytest.mark.parametrize("last, first", [
    (block("runs on", 200, pages=[1, 2]), block("x", 60, page=2)),
    (bullets("one", 200, 1, parent="#/groups/0"), bullets("two", 60, 2, parent="#/groups/0"))],
    ids=["joined", "docling-list"])
def test_a_block_that_runs_on_stays_last_of_its_page(tmp_path, last, first):
    a, b = paragraphs("ab")
    nodes = [a, b, last, block("foot", 700, Role.NOTE), first]
    for name, record in (("past", move(a, "after", last)), ("away", move(last, "before", b))):
        assert "must stay last" in orphaned(tmp_path / name, nodes, record, "page-break")
    doc = build(*nodes)
    da.apply(doc, store(tmp_path, move(a, "before", last)))
    assert doc.root.children[:3] == [b, a, last] and reasons(doc) == []


@pytest.mark.parametrize("last, first", [
    (block("x.", 700), block("Continued: Fees", 60, page=2, context=True, trail=["Fees"])),
    (bullets("one", 700, 1, parent="#/groups/0"), bullets("two", 60, 2, parent="#/groups/0"))],
    ids=["breadcrumb", "docling-list"])
def test_a_block_that_came_from_the_page_before_stays_first(tmp_path, last, first):
    a, b = block("a", 100, page=2), block("b", 140, page=2)
    nodes = [last, first, a, b]
    for name, record in (("past", move(b, "before", first)), ("away", move(first, "after", a))):
        assert "must stay first" in orphaned(tmp_path / name, nodes, record, "page-break")
    doc = build(*nodes)
    da.apply(doc, store(tmp_path, move(b, "after", first)))
    assert doc.root.children[1:] == [first, b, a] and reasons(doc) == []


def test_a_legal_list_the_converter_continues_on_the_next_page_stays_last(tmp_path):
    from test_layout import _long, layout
    nodes = layout(tmp_path, [
        [(72, 500, 9, _long("The rules below say who may bring an action and how.")),
         (156, 600, 9, _long("(a) Real party in interest. A party must bring the action in"))],
        [(156, 100, 9, _long("(b) Capacity. A party may sue as the representative of others"))]])
    lead, a, b = nodes
    assert (lead.role, a.role, b.role) == (Role.P, Role.LIST, Role.LIST)
    orphaned(tmp_path / "s", nodes, move(lead, "after", a), "page-break")


def across(tmp_path, foot: list[tuple], head: list[tuple]) -> tuple[list[Node], dict]:
    """Two pages as the default engine reads them, and a move of page 1's first block into the gap."""
    from test_layout import layout
    lead = (72, 100, 11, "Sidebar text that belongs somewhere else on this page and ends.")
    nodes = layout(tmp_path, [[lead, *foot], head])
    last = [n for n in nodes if n.page == 1][-1]
    assert "pages" not in last.attrs and nodes[0] is not last
    return nodes, move(nodes[0], "after", last)


OPEN = [(72, 650, 11, "The member may ask the plan for a new decision when the first answer was not what the"),
        (72, 663, 11, "member had hoped for, and the plan must then answer the member within the")]
GOES_ON = [(72, 72, 11, "thirty days that the law allows, unless the member agrees to more time in writing.")]


def numbered(*items: str) -> list[tuple]:
    return [(72, 620 + 20 * i, 11, f"{item} the form with care.") for i, item in enumerate(items)]


@pytest.mark.parametrize("foot, head", [
    (OPEN, GOES_ON), (numbered("1. Read", "2. Sign", "3. Send"), numbered("4. Keep", "5. File"))],
    ids=["sentence", "numbered-list"])
def test_a_sentence_and_a_numbered_list_that_run_over_a_page_are_not_split(tmp_path, foot, head):
    nodes, record = across(tmp_path, foot, head)
    orphaned(tmp_path / "s", nodes, record, "page-break")


@pytest.mark.parametrize("foot, head", [
    (OPEN[:1] + [(72, 663, 11, "member had hoped for, and the plan must then answer the member.")],
     [(72, 72, 11, "Another paragraph of page two, which says one thing and stops.")]),
    (OPEN[:1] + [(72, 663, 11, "member had hoped for, and the plan must then answer the member.")],
     [(72, 72, 11, "myPlan is the name of the website where members read their letters.")]),
    (OPEN, [(72, 72, 11, "Another paragraph of page two, which says one thing and stops.")]),
    (numbered("1. Read", "2. Sign", "3. Send"), numbered("1. Keep", "2. File"))],
    ids=["finished-sentence", "finished-before-lower-case", "new-paragraph", "new-list"])
def test_blocks_that_only_sit_at_a_page_edge_stay_movable(tmp_path, foot, head):
    nodes, record = across(tmp_path, foot, head)
    doc = build(*nodes)
    da.apply(doc, store(tmp_path / "s", record))
    assert reasons(doc) == [] and len(ledger(doc)["applied"]) == 1


@pytest.mark.parametrize("last, first, held", [
    ("(h)", "(i)", True), ("(i)", "(ii)", True), ("(iv)", "(v)", True), ("ix.", "x.", True), ("8", "9", True),
    ("3.", "5.", False), ("3.", "(4)", False), ("A.", "b.", False), ("•", "•", False), ("", "", False)])
def test_a_list_goes_on_when_its_next_marker_does(last, first, held):
    a, b = bullets("x", 700, 1), bullets("y", 60, 2)
    a.children[0].attrs["marker"], b.children[0].attrs["marker"] = last, first
    lead = block("a", 100)
    assert parts_pages(page_ends(build(lead, a, b)), lead, [a], True) is held


def test_a_list_that_goes_on_inside_the_last_item_is_held():
    a, inner, b = bullets("x", 600, 1), bullets("y", 620, 1), bullets("z", 60, 2)
    for node, marker in ((a, "1."), (inner, "(b)"), (b, "(c)")):
        node.children[0].attrs["marker"] = marker
    a.children[0].children.append(inner)
    lead = block("a", 100)
    assert parts_pages(page_ends(build(lead, a, b)), lead, [a], True)


@pytest.mark.parametrize("read, corrected, held", [("Th irty", "thirty", False), ("th irty", "Thirty", True)])
def test_a_corrected_word_does_not_change_what_runs_over_a_page(tmp_path, read, corrected, held):
    lead, last = block("a", 100), block("The plan must answer within the", 700)
    first = suggested(f"{read} days that the law allows.", read, corrected, box=at(60), page=2)
    doc = build(lead, last, first)
    da.apply(doc, store(tmp_path, *corrections(doc, corrected)))
    assert first.text.startswith(corrected)
    assert parts_pages(page_ends(doc), lead, [last], True) is held


def test_lists_of_two_groups_or_of_no_group_do_not_hold_a_page_edge(tmp_path):
    for i, (one, two) in enumerate((("#/groups/0", "#/groups/1"), ("#/body", "#/body"), (None, None))):
        a, last = block("a", 100), bullets("one", 200, 1, parent=one)
        doc = build(a, last, bullets("two", 60, 2, parent=two))
        da.apply(doc, store(tmp_path, move(a, "after", last), name=f"{i}.jsonl"))
        assert doc.root.children[1] is a


def test_a_move_does_not_settle_the_pages_order_finding(tmp_path):
    a, b = paragraphs("ab")
    doc = build(a, b)
    doc.pages[0].facts.append(Fact("order-disagreement", Source.DOCLING, "b first"))
    da.apply(doc, store(tmp_path, move(a, "after", b)))
    assert order(doc.root) == "ba"
    assert [i["warn"] for i in review.items(doc)] == ["order-disagreement"]


# -- what the inspector reads --------------------------------------------------------------------


def published_places(doc: Document, page: int) -> set[tuple[str, str, str]]:
    return {(block, side, beside) for order in page_sidecar(doc, page)["orders"]
            for block, entry in order["blocks"].items() if "not" in entry
            for side in ("before", "after") for beside in order[side] if beside not in entry["not"][side]}


@pytest.mark.parametrize("last, first", [
    (block("runs on", 700, pages=[1, 2]), block("x", 60, page=2)),
    (block("x.", 700), block("Continued: Fees", 60, page=2, context=True, trail=["Fees"]))],
    ids=["runs-on", "came"])
def test_the_layout_file_offers_exactly_the_places_a_move_applies_to(tmp_path, last, first):
    box = Node(Role.BOX, page=1, bbox=(60.0, 290.0, 400.0, 360.0), children=[block("c", 300), block("e", 340)])
    doc = build(*nest_sections([
        block("a", 60), block("b", 70), block("H", 80, Role.H2), block("Page 1", 90, Role.ARTIFACT),
        block("d", 100), block("note", 200, Role.NOTE), box, last, block("foot", 720, Role.NOTE),
        first, block("f", 100, page=2), block("g", 140, page=2)]))
    offered = published_places(doc, 1) | published_places(doc, 2)
    nodes = [n for n in doc.root.walk() if n.page and n.role != Role.ARTIFACT]
    path = tmp_path / "s.jsonl"
    applied = set()
    for node, beside in permutations(nodes, 2):
        for side in ("before", "after"):
            path.unlink(missing_ok=True)
            if node.page == beside.page:
                da.apply(doc, store(tmp_path, move(node, side, beside)))
                applied |= {(node.id, side, beside.id) for _ in ledger(doc)["applied"]}
                da.revert(doc)
    assert offered == applied != set()


def test_the_layout_file_holds_what_a_move_copies_after_other_decisions(tmp_path):
    word, b = suggested("Ge neral rules", "Ge neral", "General", box=at(100)), block("b", 140)
    doc = build(word, b)
    before = ref(word)["sha"]
    da.apply(doc, store(tmp_path, *corrections(doc, "General"), move(word, "after", b)))
    [order] = page_sidecar(doc, 1)["orders"]
    assert order["before"] == order["after"] == [b.id, word.id]
    assert order["blocks"][word.id] == {
        "anchor": anchor_of(word).to_dict(), "sha": before, "not": {"before": [word.id], "after": [b.id, word.id]}}


# -- a real conversion ---------------------------------------------------------------------------


def test_a_move_changes_the_published_order_and_an_undo_brings_the_page_back(tmp_path, monkeypatch):
    from test_rerender import files
    texts = [f"The {name} paragraph of this page says one thing and then it stops." for name in
             ("first", "second", "third")]
    pdf = make_text_pdf(tmp_path / "a.pdf", [
        [(72, 72, 18, "Plan summary", "B")]
        + [(72, 140 + 80 * i, 11, text) for i, text in enumerate(texts)]])
    out, full, path = tmp_path / "out", tmp_path / "full", tmp_path / "s.jsonl"

    def published() -> list[str]:
        page = lxml_html.fromstring((out / "index.html").read_text(encoding="utf-8"))
        return [p.text_content() for p in page.iter("p") if "paragraph of this page" in p.text_content()]

    kit.new_store(path, "a")
    convert(pdf, out, page_images=False, decisions=path)
    assert published() == texts
    doc = Document.from_json((out / "document.json").read_text(encoding="utf-8"))
    first, _, third = [n for n in doc.root.walk() if n.text in texts]
    kit.append(path, record := move(first, "after", third, pdf=doc.meta["sha256"]))

    real = pipeline.read_pages
    no_build(monkeypatch)
    assert rerender(out, path).decisions == {"applied": 1, "dismissed": 0, "orphaned": 0}
    assert published() == [texts[1], texts[2], texts[0]]
    holding = [p.name for p in out.rglob("*") if p.is_file() and b"undecided_order" in p.read_bytes()]
    assert holding == ["document.json"]
    monkeypatch.setattr(pipeline, "read_pages", real)
    convert(pdf, full, page_images=False, decisions=path)
    assert files(out) == files(full)

    kit.append(path, kit.record(doc.meta["sha256"], "undo", of=record["id"]))
    rerender(out, path)
    assert published() == texts
    assert "undecided" not in (out / "document.json").read_text(encoding="utf-8")
