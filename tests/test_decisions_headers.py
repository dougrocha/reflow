"""A reviewer's choice of a table's headers: read, matched, applied, undone and orphaned."""

from __future__ import annotations

import json
from pathlib import Path

import decisions_kit as kit
import pikepdf
import pytest
from conftest import make_text_pdf
from lxml import html as lxml_html
from test_decisions_apply import (
    OTHER,
    PDF,
    build,
    corrections,
    rec,
    rendered,
    store,
    suggested,
    unchanged_but_decisions,
)
from testkit import no_build

from reflow import pipeline
from reflow.analyze import confidence, review
from reflow.analyze import decisions as d
from reflow.analyze import decisions_apply as da
from reflow.analyze.anchors import anchor_of
from reflow.analyze.row_headers import link_header_bands, table_grid
from reflow.convert import convert
from reflow.model import Document, Fact, Node, Role, Source
from reflow.render.sidecars import page_sidecar
from reflow.rerender import rerender

BOX = (72.0, 200.0, 432.0, 300.0)


def cell(role: Role, text: str, **attrs) -> Node:
    return Node(role, page=1, text=text, attrs=attrs)


def table(*rows: list[Node], box=BOX, header_rows: int = 1, **attrs) -> Node:
    return Node(Role.TABLE, page=1, bbox=box, attrs={"header_rows": header_rows, **attrs},
                children=[Node(Role.TR, page=1, text=f"row {r}", children=list(row))
                          for r, row in enumerate(rows)])


def plans(box=BOX, first: str = "Basic") -> Node:
    """One header row guessed, where the page prints two under a spanning heading."""
    return table([cell(Role.TH, "Plan", rowspan=2), cell(Role.TH, "Visits", colspan=2)],
                 [cell(Role.TD, "Office"), cell(Role.TD, "Clinic")],
                 [cell(Role.TD, first), cell(Role.TD, "$20"), cell(Role.TD, "$30")],
                 [cell(Role.TD, ""), cell(Role.TD, "$25"), cell(Role.TD, "$35")], box=box)


def altered(row: int, column: int, **attrs) -> Node:
    """`plans` with one cell's spans changed, its texts and its size the same."""
    node = plans()
    node.children[row].children[column].attrs.update(attrs)
    return node


def on_page_2() -> Node:
    node = plans()
    node.page = 2
    return node


def headers(node: Node, header_rows: int, row_labels: bool, pdf: str = PDF, **extra) -> dict:
    return rec("table-headers", pdf, target={"anchor": anchor_of(node).to_dict()},
               table=table_grid(node).to_dict(), header_rows=header_rows, row_labels=row_labels,
               **extra)


def shape(node: Node) -> list[list[tuple[str, str | None]]]:
    return [[(c.role.value, c.attrs.get("scope")) for c in tr.children]
            for tr in node.children if tr.role == Role.TR]


def reasons(doc: Document) -> list[str]:
    return [o["reason"] for o in doc.meta["decisions"]["ledger"]["orphaned"]]


TH, TD, ROW = ("th", None), ("td", None), ("th", "row")


# -- the record ----------------------------------------------------------------------------------


@pytest.mark.parametrize("wrong", [
    {"header_rows": 5}, {"header_rows": -1}, {"header_rows": True}, {"row_labels": 1},
    {"table": {"rows": 4, "columns": 3}}, {"target": {}}])
def test_a_record_with_a_wrong_field_is_invalid(wrong):
    good = headers(plans(), 4, True)
    assert isinstance(d.parse_record(good), d.TableHeaders)
    assert isinstance(d.parse_record({**good, **wrong}), d.Invalid)


# -- applied, and undone -------------------------------------------------------------------------


def test_a_spanning_two_row_header_is_linked_and_revert_brings_the_guess_back(tmp_path):
    node = plans()
    doc = build(node)
    start = doc.to_json()
    grid = table_grid(node)
    da.apply(doc, store(tmp_path, record := headers(node, 2, True)))
    # the empty first cell of the last row heads nothing, and "Office" is not in the first column
    assert shape(node) == [[TH, TH], [TH, TH], [ROW, TD, TD], [TD, TD, TD]]
    assert node.attrs["header_rows"] == 2
    top, sub, body, _ = (tr.children for tr in node.children)
    ids = [c.attrs["id"] for c in (*top, *sub)]
    assert len(set(ids)) == 4
    assert body[2].attrs["headers"] == [ids[1], ids[3]]
    assert table_grid(node) == grid

    [fact] = [f for f in node.facts if f.code == "reviewed-table-headers"]
    assert fact.source == Source.HUMAN
    assert fact.data == {"decision": record["id"], "header_rows": 2, "row_labels": True}
    [entry] = doc.meta["decisions"]["ledger"]["applied"]
    assert (entry["id"], entry["node"], entry["now"]) == (
        record["id"], node.id, "2 header rows, row labels")
    confidence.apply(doc)
    assert "header-guess" not in [f.code for f in node.facts]   # the reviewer's rows are no guess

    # the saved model reverts, and so does a saved node with no role in it
    saved = Document.from_json(doc.to_json())
    da.revert(saved)
    assert saved.to_json() == start


def test_a_saved_model_without_the_role_still_reverts(tmp_path):
    doc = build(suggested("Ge neral rules", "Ge neral", "General"))
    start = doc.to_json()
    da.apply(doc, store(tmp_path, *corrections(doc, "General")))
    old = json.loads(doc.to_json())
    del old["root"]["children"][0]["attrs"]["undecided"]["role"]
    again = Document.from_json(json.dumps(old))
    da.revert(again)
    assert again.to_json() == start


def test_no_headers_clears_the_ids_scopes_and_facts_of_the_old_ones(tmp_path):
    node = table([cell(Role.TH, ""), cell(Role.TH, "", colspan=2)],
                 [cell(Role.TH, "a"), cell(Role.TH, "b"), cell(Role.TH, "c")],
                 [cell(Role.TH, "x", scope="row"), cell(Role.TD, "1"), cell(Role.TD, "2")],
                 header_rows=2)
    link_header_bands(node)
    node.children[2].children[0].fact("tag-scope", Source.TAGS, "row")
    node.facts.append(Fact("empty-header-row", Source.HEURISTIC, "empty"))
    doc = build(node)
    da.apply(doc, store(tmp_path, headers(node, 0, False)))
    assert shape(node) == [[TD, TD], [TD, TD, TD], [TD, TD, TD]]
    cells = [c for tr in node.children for c in tr.children]
    assert not [c for c in cells if {"id", "headers"} & c.attrs.keys()]
    assert "tag-scope" not in [f.code for c in cells for f in c.facts]
    assert review.queue(doc) == []


def test_a_group_label_keeps_its_role_and_heads_no_cell_above_it(tmp_path):
    node = table([cell(Role.TH, "Item"), cell(Role.TH, "Cost", colspan=2)],
                 [cell(Role.TD, "Pen"), cell(Role.TD, "1"), cell(Role.TD, "2")],
                 [cell(Role.TH, "Books", colspan=3)],
                 [cell(Role.TD, "Atlas"), cell(Role.TD, "3"), cell(Role.TD, "4")])
    doc = build(node)
    da.apply(doc, store(tmp_path, headers(node, 1, True)))
    assert shape(node) == [[TH, TH], [ROW, TD, TD], [TH], [ROW, TD, TD]]
    assert not [c for tr in node.children for c in tr.children if "headers" in c.attrs]


@pytest.mark.parametrize("row_labels", [True, False])
def test_a_one_column_table_has_no_group_labels(tmp_path, row_labels):
    """Its rows are all one cell across the table. A section bar's heading fills its cell."""
    bar = cell(Role.TD, "")
    bar.children = [Node(Role.H2, page=1, text="Vision")]
    node = table([cell(Role.TH, "Services")], [cell(Role.TD, "Dental")], [bar],
                 [cell(Role.TH, "Hearing", scope="row")], [cell(Role.TD, "")])
    doc = build(node)
    da.apply(doc, store(tmp_path, headers(node, 1, row_labels)))
    label = ROW if row_labels else TD
    assert shape(node) == [[TH], [label], [label], [label], [TD]]


def test_a_title_row_the_reviewer_says_is_no_header_leaves_the_head(tmp_path):
    """One cell across the table, but the renderer reads a leading row of unscoped TH as the head."""
    node = table([cell(Role.TH, "Fees", colspan=2)], [cell(Role.TD, "Pen"), cell(Role.TD, "1")])
    doc = build(node)
    da.apply(doc, store(tmp_path, headers(node, 0, False)))
    assert "<thead>" not in rendered(doc, tmp_path)


def test_only_the_group_label_right_under_the_header_rows_becomes_data(tmp_path):
    node = table([cell(Role.TH, "Item"), cell(Role.TH, "Cost")],
                 [cell(Role.TH, "Books", colspan=2)], [cell(Role.TH, "Used", colspan=2)],
                 [cell(Role.TD, "Atlas"), cell(Role.TD, "3")])
    doc = build(node)
    da.apply(doc, store(tmp_path, headers(node, 1, True)))
    assert shape(node) == [[TH, TH], [TD], [TH], [ROW, TD]]
    assert len(lxml_html.fromstring(rendered(doc, tmp_path)).xpath("//thead/tr")) == 1


def test_the_later_of_two_decisions_on_a_table_wins_and_its_undo_brings_the_first_back(tmp_path):
    node = plans()
    doc = build(node)
    first, second = headers(node, 0, True), headers(node, 2, False)
    da.apply(doc, store(tmp_path, first, second))
    assert shape(node)[1:3] == [[TH, TH], [TD, TD, TD]] and reasons(doc) == []
    da.apply(doc, store(tmp_path, first, second, rec("undo", of=second["id"]), name="u.jsonl"))
    assert shape(node)[1:3] == [[TD, TD], [ROW, TD, TD]] and reasons(doc) == []


def test_a_decision_supersedes_one_made_where_the_table_was(tmp_path):
    node = plans(box=(72.0, 205.0, 432.0, 305.0))
    doc = build(node)
    first = headers(plans(), 0, True)
    da.apply(doc, store(tmp_path, first, headers(node, 2, False, supersedes=first["id"])))
    assert shape(node)[2] == [TD, TD, TD] and reasons(doc) == []


def test_a_later_decision_on_a_changed_table_replaces_the_one_made_before_the_change(tmp_path):
    node = plans()
    doc = build(node)
    da.apply(doc, store(tmp_path, headers(plans(first="Silver"), 0, True), headers(node, 2, False)))
    assert shape(node)[1] == [TH, TH] and reasons(doc) == []


@pytest.mark.parametrize("text_first", [True, False])
def test_a_correction_and_a_header_decision_both_apply_in_any_order(tmp_path, text_first):
    """The header decision may be made from the build that already shows the corrected word."""
    node = plans()
    word = suggested("Ba sic", "Ba sic", "Basic", box=(80.0, 250.0, 120.0, 262.0))
    word.role = Role.TD
    node.children[2].children[0] = word
    doc = build(node)
    start = doc.to_json()
    [fix] = corrections(doc, "Basic")
    da.apply(doc, store(tmp_path, fix, name="fix.jsonl"))
    records = [fix, headers(node, 2, True)]
    da.apply(doc, store(tmp_path, *(records if text_first else records[::-1])))
    assert reasons(doc) == []
    assert (word.text, word.role, word.attrs["scope"]) == ("Basic", Role.TH, "row")
    da.revert(doc)
    assert doc.to_json() == start


# -- orphaned ------------------------------------------------------------------------------------


@pytest.mark.parametrize("reason, nodes, pdf", [
    ("table-changed", [plans(first="Silver")], PDF),
    ("table-changed", [altered(0, 1, colspan=1)], PDF),
    ("table-changed", [altered(3, 2, rowspan=2)], PDF),
    ("no-node", [plans(box=(72.0, 500.0, 432.0, 600.0))], PDF),
    ("no-node", [on_page_2()], PDF),
    ("ambiguous", [plans(), plans(box=(72.0, 202.0, 432.0, 302.0))], PDF),
    ("other-pdf", [plans()], OTHER)])
def test_a_decision_without_exactly_one_same_table_in_its_place_changes_nothing(
        tmp_path, reason, nodes, pdf):
    doc = build(*nodes)
    before = unchanged_but_decisions(doc)
    da.apply(doc, store(tmp_path, record := headers(plans(), 2, True, pdf=pdf)))
    assert reasons(doc) == [reason]
    assert unchanged_but_decisions(doc) == before
    [item] = [i for i in review.items(doc) if i["role"] == "decision"]
    assert item["id"] == f"decision:{record['id']}" and item["reasons"] == [reason]
    assert ("the table there has changed since" in item["text"]) is (reason == "table-changed")


@pytest.mark.parametrize("node, header_rows", [
    (plans(), 1),
    (table([cell(Role.TH, "Item", rowspan=2), cell(Role.TH, "Cost", rowspan=2)], [],
           [cell(Role.TD, "Pen"), cell(Role.TD, "1")]), 2)], ids=["cut-rowspan", "row-without-cells"])
def test_header_rows_that_html_cannot_end_there_are_orphaned(tmp_path, node, header_rows):
    doc = build(node)
    before = unchanged_but_decisions(doc)
    da.apply(doc, store(tmp_path, headers(node, header_rows, True)))
    assert reasons(doc) == ["header-boundary"]
    assert unchanged_but_decisions(doc) == before
    [item] = [i for i in review.items(doc) if i["role"] == "decision"]
    assert "a merged cell crosses the line" in item["text"]


def test_two_identical_tables_apart_on_a_page_each_take_their_own_decision(tmp_path):
    a, b = plans(), plans(box=(72.0, 500.0, 432.0, 600.0))
    doc = build(a, b)
    da.apply(doc, store(tmp_path, headers(a, 2, False), headers(b, 0, True)))
    assert reasons(doc) == []
    assert shape(a)[1] == [TH, TH] and shape(b)[2] == [ROW, TD, TD]


# -- what the inspector reads --------------------------------------------------------------------


def published_table(doc: Document) -> dict:
    [found] = [n["table"] for n in page_sidecar(doc, 1)["nodes"] if n["role"] == "table"]
    return found


def test_the_layout_file_holds_what_a_decision_copies_and_the_rows_it_may_choose():
    node = plans()
    assert published_table(build(node)) == {
        "anchor": anchor_of(node).to_dict(), "grid": table_grid(node).to_dict(),
        "header_rows": 1, "row_labels": False, "header_choices": [0, 2, 3, 4]}


def test_the_layout_file_shows_the_headers_a_decision_set(tmp_path):
    """A group label across the table is no row label, whatever its scope says."""
    node = table([cell(Role.TH, "Item"), cell(Role.TH, "Cost")], [cell(Role.TD, "Pen"), cell(Role.TD, "1")],
                 [cell(Role.TH, "Books", colspan=2, scope="row")], [cell(Role.TD, "Atlas"), cell(Role.TD, "3")])
    doc = build(node)
    before = published_table(doc)
    assert before["header_choices"] == [0, 1, 2, 3, 4] and not before["row_labels"]
    for rows in (0, 1, 2):
        for labels in (True, False):
            da.apply(doc, store(tmp_path, headers(node, rows, labels), name=f"{rows}{labels}.jsonl"))
            assert published_table(doc) == {**before, "header_rows": rows, "row_labels": labels}


# -- a real conversion ---------------------------------------------------------------------------


def ruled_pdf(path: Path) -> Path:
    """A ruled table of words: "Plan" and "Visits" over two columns, then "Office" and "Clinic"."""
    columns, tops = (72, 192, 312, 432), (200, 225, 250, 275, 300)
    words = [("Plan", 0, 0), ("Visits", 0, 1), ("Office", 1, 1), ("Clinic", 1, 2),
             ("Basic", 2, 0), ("Covered", 2, 1), ("Limited", 2, 2),
             ("Silver", 3, 0), ("Limited", 3, 1), ("Covered", 3, 2)]
    make_text_pdf(path, [[(72, 72, 18, "Plan summary", "B"),
                          (72, 120, 11, "The table below lists what each plan covers in a year.")]
                         + [(columns[c] + 6, tops[r] + 7, 10, text) for text, r, c in words]])
    lines = [(72, y, 432, y) for y in tops if y != 225] + [(192, 225, 432, 225)]
    lines += [(x, 200, x, 300) for x in (72, 192, 432)] + [(312, 225, 312, 300)]
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        drawn = "\n".join(f"{x0} {792 - y0} m {x1} {792 - y1} l S" for x0, y0, x1, y1 in lines)
        pdf.pages[0].contents_add(drawn.encode())
        pdf.save(path)
    return path


def published(out: Path) -> list[list[tuple[str, str | None, str]]]:
    """(tag, scope, text) of every cell of the one published table."""
    page = (out / "index.html").read_text(encoding="utf-8")
    [found] = lxml_html.fromstring(page).xpath("//table")
    return [[(c.tag, c.get("scope"), c.text_content().strip()) for c in tr]
            for tr in found.iter("tr")]


def test_a_decision_changes_the_published_table_and_a_rerender_equals_a_full_build(
        tmp_path, monkeypatch):
    from test_rerender import files
    pdf, out, full = ruled_pdf(tmp_path / "a.pdf"), tmp_path / "out", tmp_path / "full"
    path = tmp_path / "s.jsonl"
    kit.new_store(path, "a")
    convert(pdf, out, page_images=False, decisions=path)
    plain = published(out)
    doc = Document.from_json((out / "document.json").read_text(encoding="utf-8"))
    [node] = [n for n in doc.root.walk() if n.role == Role.TABLE]
    kit.append(path, record := headers(node, 2, True, pdf=doc.meta["sha256"]))

    real = pipeline.read_pages
    no_build(monkeypatch)
    assert rerender(out, path).decisions == {"applied": 1, "dismissed": 0, "orphaned": 0}
    assert published(out) == [
        [("th", "col", "Plan"), ("th", "col", "Visits")],
        [("th", "col", "Office"), ("th", "col", "Clinic")],
        [("th", "row", "Basic"), ("td", None, "Covered"), ("td", None, "Limited")],
        [("th", "row", "Silver"), ("td", None, "Limited"), ("td", None, "Covered")]] != plain
    monkeypatch.setattr(pipeline, "read_pages", real)
    convert(pdf, full, page_images=False, decisions=path)
    assert files(out) == files(full)

    kit.append(path, kit.record(doc.meta["sha256"], "undo", of=record["id"]))
    rerender(out, path)
    assert published(out) == plain
