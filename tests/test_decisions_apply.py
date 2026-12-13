"""Applying a reviewer's decisions to the model: identity, dismissals, orphans, the ledger,
and the corrections, keeps and alt texts that still match. Built from real Node and Document
objects and stores written by the test writer, so a record is read the way a real one is."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import decisions_kit as kit
from reflow.analyze import confidence, decisions as d, decisions_apply as da, review
from reflow.analyze.anchors import anchor_of
from reflow.analyze.ocr_words import flag
from reflow.model import Document, Fact, Node, PageInfo, Role, Source
from reflow.published import published_json

PDF = "a1" * 32
OTHER = "b2" * 32
BOX = (72.0, 100.0, 300.0, 112.0)
ZIP = "Englewood, CO 8011O"


def build(*nodes: Node, pages: int = 3, sha: str = PDF, **meta) -> Document:
    """A scored document (confidence.apply has run), as the pass finds it in the pipeline."""
    doc = Document(root=Node(Role.DOC, children=list(nodes)),
                   pages=[PageInfo(number=n, width=612, height=792) for n in range(1, pages + 1)],
                   meta={"lang": "en-US", "sha256": sha, **meta})
    confidence.apply(doc)
    return doc


def zip_node(text: str = ZIP, box=BOX, page: int = 1) -> Node:
    return Node(Role.P, page=page, bbox=box, text=text, source=Source.OCR)


def flagged(*nodes: Node, **kw) -> Document:
    doc = Document(root=Node(Role.DOC, children=list(nodes)),
                   pages=[PageInfo(number=n, width=612, height=792) for n in range(1, 4)],
                   meta={"lang": "en-US", "sha256": PDF, **kw})
    flag(doc, None)
    confidence.apply(doc)
    return doc


def store(tmp_path: Path, *records: dict, name: str = "s.jsonl") -> d.Snapshot:
    path = tmp_path / name
    kit.new_store(path, "doc")
    for record in records:
        kit.append(path, record)
    return d.read(path)


def rec(kind: str, pdf: str = PDF, **fields) -> dict:
    return kit.record(pdf, kind, **fields)


def dismiss(*findings: str, pdf: str = PDF) -> dict:
    return rec("dismiss", pdf, findings=list(findings))


def finding_ids(doc: Document) -> dict[str, str]:
    """code -> fingerprint of every finding in the queue, per the published items."""
    return {f["code"]: f["id"] for item in review.items(doc) for f in item["findings"]}


def correction(doc: Document, now: str = "80110", pdf: str = PDF, **extra) -> dict:
    """A correction copied from the published suggestion, as the web writes it."""
    [item] = [i for i in review.items(doc) if i.get("suggestions")]
    s = item["suggestions"][0]
    return rec("correct", pdf, target={"anchor": s["anchor"], "range": {
        "was": s["was"], "before": s["before"], "after": s["after"], "rule": s["rule"]}},
        now=now, **extra)


def unchanged_but_decisions(doc: Document) -> dict:
    """The document as JSON without the decision records the pass adds (the ledger, the root's
    decision facts), to assert that an orphan changed nothing else."""
    out = json.loads(doc.to_json())
    out["meta"].pop("decisions", None)
    out["root"]["facts"] = [f for f in out["root"].get("facts", [])
                            if f["code"] not in ("decision-orphaned", "decisions-other-pdf",
                                                 "decisions-unreadable")]
    if not out["root"]["facts"]:
        out["root"].pop("facts")
    return out


# -- the ledger --------------------------------------------------------------------------------


def test_a_torn_tail_or_an_unreadable_line_is_the_same_warning(tmp_path):
    for junk in (b'{"v": 1, "id"', b"[1, 2]\n"):
        path = tmp_path / f"s{len(junk)}.jsonl"
        kit.new_store(path, "doc")
        with open(path, "ab") as f:
            f.write(junk)
        doc = build()
        da.apply(doc, d.read(path))
        assert [f.code for f in doc.root.facts] == ["decisions-unreadable"]


# -- the PDF identity --------------------------------------------------------------------------


def test_a_decision_made_on_another_pdf_is_orphaned_and_the_document_warned_once(tmp_path):
    doc = flagged(zip_node())
    [fp] = [f["id"] for i in review.items(doc) for f in i["findings"]][:1]
    records = [correction(doc, pdf=OTHER), rec("keep", OTHER, target={
        "anchor": anchor_of(zip_node()).to_dict(), "range": {
            "was": "8011O", "before": "CO ", "after": "", "rule": "zip-digit"}}),
        dismiss(fp, pdf=OTHER)]
    before = unchanged_but_decisions(doc)
    da.apply(doc, store(tmp_path, *records))
    ledger = doc.meta["decisions"]["ledger"]
    assert [o["reason"] for o in ledger["orphaned"]] == ["other-pdf"] * 3
    assert ledger["applied"] == [] and ledger["dismissed"] == []
    assert [f.code for f in doc.root.facts].count("decisions-other-pdf") == 1
    assert unchanged_but_decisions(doc) == before


def test_a_reattach_makes_the_old_pdfs_records_eligible_again(tmp_path):
    doc = build(Node(Role.P, page=1, bbox=BOX, text="Fee schedule",
                     facts=[Fact("unfinished-sentence", Source.HEURISTIC, "stops")]))
    [fp] = finding_ids(doc).values()
    link = rec("reattach", PDF, **{"from": OTHER, "to": PDF})
    da.apply(doc, store(tmp_path, dismiss(fp, pdf=OTHER), link))
    ledger = doc.meta["decisions"]["ledger"]
    assert [x["finding"] for x in ledger["dismissed"]] == [fp] and ledger["orphaned"] == []
    assert not [f for f in doc.root.facts if f.code == "decisions-other-pdf"]


# -- dismissals --------------------------------------------------------------------------------


def stops(text="Fee schedule", page=1, box=BOX) -> Node:
    return Node(Role.P, page=page, bbox=box, text=text,
                facts=[Fact("unfinished-sentence", Source.HEURISTIC, "stops mid-sentence")])


def test_a_dismissed_warning_leaves_the_queue_and_the_ledger_names_it(tmp_path):
    doc = build(stops())
    [fp] = finding_ids(doc).values()
    da.apply(doc, store(tmp_path, dismiss(fp)))
    assert review.items(doc) == []
    assert doc.meta["decisions"]["dismissed"] == [fp]
    [entry] = doc.meta["decisions"]["ledger"]["dismissed"]
    assert entry["finding"] == fp and entry["code"] == "unfinished-sentence"
    assert entry["page"] == 1 and entry["id"]


def test_a_dismissal_settles_one_finding_not_the_whole_item(tmp_path):
    node = stops()
    node.fact("ocr-image-text", Source.OCR, "from an image")
    doc = build(node)
    ids = finding_ids(doc)
    da.apply(doc, store(tmp_path, dismiss(ids["unfinished-sentence"])))
    [item] = review.items(doc)
    assert item["warn"] == "ocr-image-text"
    assert [f["code"] for f in item["findings"]] == ["ocr-image-text"]
    assert item["targets"] == []


def test_an_error_cannot_be_dismissed(tmp_path):
    node = Node(Role.P, page=1, bbox=BOX, text="Fee schedule",
                facts=[Fact("dropped-ligature", Source.HEURISTIC, "missing fi")])
    doc = build(node)
    [fp] = finding_ids(doc).values()
    da.apply(doc, store(tmp_path, dismiss(fp)))
    [item] = review.items(doc)
    assert item["severity"] == "error"
    ledger = doc.meta["decisions"]["ledger"]
    assert ledger["refused"] == [{"id": ledger["refused"][0]["id"], "finding": fp,
                                  "reason": "refused-error"}]
    assert ledger["dismissed"] == [] and doc.meta["decisions"]["dismissed"] == []


def test_a_finding_whose_evidence_changed_comes_back_and_the_old_dismissal_is_stale(tmp_path):
    first = build(stops())
    [fp] = finding_ids(first).values()
    again = build(Node(Role.P, page=1, bbox=BOX, text="Fee schedule",
                       facts=[Fact("unfinished-sentence", Source.HEURISTIC, "stops at a comma")]))
    snap = store(tmp_path, dismiss(fp))
    da.apply(again, snap)
    assert [i["warn"] for i in review.items(again)] == ["unfinished-sentence"]
    [entry] = again.meta["decisions"]["ledger"]["stale"]
    assert entry["finding"] == fp and entry["kind"] == "dismiss"


def test_an_undone_dismissal_does_not_apply(tmp_path):
    doc = build(stops())
    [fp] = finding_ids(doc).values()
    first = dismiss(fp)
    da.apply(doc, store(tmp_path, first, rec("undo", of=first["id"])))
    assert [i["warn"] for i in review.items(doc)] == ["unfinished-sentence"]
    assert doc.meta["decisions"]["ledger"]["stale"] == []


# -- revert, and applying twice ----------------------------------------------------------------


def test_revert_of_apply_is_the_model_it_started_from(tmp_path):
    doc = flagged(zip_node(), stops("Fee schedule", box=(72.0, 200.0, 300.0, 212.0)))
    [fp] = [f["id"] for i in review.items(doc) for f in i["findings"]
            if f["code"] == "unfinished-sentence"]
    start = doc.to_json()
    da.apply(doc, store(tmp_path, dismiss(fp), correction(doc, pdf=OTHER)))
    assert doc.to_json() != start
    da.revert(doc)
    assert doc.to_json() == start


# -- corrections and kept readings -------------------------------------------------------------


def suggested(text: str, was: str, now: str, *, box=BOX, page: int = 1, rule: str = "lexicon",
              nth: int = 0, **kw) -> Node:
    """An OCR node that carries what the OCR-words pass leaves: a doubt mark with the suggestion
    as its alt, and an ocr-suggestion fact for that range."""
    from reflow.model import Mark
    at = -1
    for _ in range(nth + 1):
        at = text.index(was, at + 1)
    node = Node(Role.P, page=page, bbox=box, text=text, source=Source.OCR,
                marks=[Mark(at, at + len(was), "doubt", was, now)], **kw)
    node.fact("ocr-suggestion", Source.OCR, f"OCR read ‘{was}’; the document suggests ‘{now}’",
              was=was, now=now, rule=rule, start=at, end=at + len(was), line_box=None)
    return node


def corrections(doc: Document, *nows: str, **extra) -> list[dict]:
    """One correction per suggestion of the published item, in order, as the web writes them."""
    [item] = [i for i in review.items(doc) if i.get("suggestions")]
    return [rec("correct", target={"anchor": s["anchor"], "range": {
        "was": s["was"], "before": s["before"], "after": s["after"], "rule": s["rule"]}},
        now=now, **extra) for s, now in zip(item["suggestions"], nows)]


def keeps(doc: Document) -> list[dict]:
    [item] = [i for i in review.items(doc) if i.get("suggestions")]
    return [rec("keep", target={"anchor": s["anchor"], "range": {
        "was": s["was"], "before": s["before"], "after": s["after"], "rule": s["rule"]}})
        for s in item["suggestions"]]


def general(doc_text: str = "Ge neral rules apply here") -> Document:
    node = suggested(doc_text, "Ge neral", "General")
    node.facts.append(Fact("unfinished-sentence", Source.HEURISTIC, "stops"))
    return build(node)


def test_a_correction_replaces_the_flagged_word_and_keeps_ocrs_reading_on_the_page(tmp_path):
    doc = general()
    [c] = corrections(doc, "General")
    da.apply(doc, store(tmp_path, c))
    [node] = [n for n in doc.root.walk() if n.role == Role.P]
    assert node.text == "General rules apply here" and node.source == Source.OCR
    assert [(m.kind, m.text, m.alt) for m in node.marks] == [("fix", "General", "Ge neral")]
    codes = [f.code for f in node.facts]
    assert "ocr-suggestion" not in codes and "unfinished-sentence" in codes
    [fact] = [f for f in node.facts if f.code == "reviewed-correction"]
    assert fact.source == Source.HUMAN
    assert fact.data == {"decision": c["id"], "was": "Ge neral", "now": "General",
                         "rule": "lexicon", "tier": "exact"}
    [entry] = doc.meta["decisions"]["ledger"]["applied"]
    assert entry == {"id": c["id"], "kind": "correct", "page": 1, "bbox": list(BOX),
                     "node": node.id, "was": "Ge neral", "now": "General", "tier": "exact",
                     "title_unchanged": True}


def test_a_link_after_the_corrected_word_keeps_its_text(tmp_path):
    from reflow.model import Span
    node = suggested("Ge neral rules at example.com today", "Ge neral", "General")
    at = node.text.index("example.com")
    node.spans = [Span(at, at + len("example.com"), "link", "https://example.com")]
    doc = build(node)
    [c] = corrections(doc, "General")
    da.apply(doc, store(tmp_path, c))
    [link] = node.spans
    assert node.text[link.start:link.end] == "example.com"


def test_two_adjacent_corrections_in_one_node_both_apply(tmp_path):
    text = "Ge neral Hospita1 here"
    node = suggested(text, "Ge neral", "General")
    from reflow.model import Mark
    at = text.index("Hospita1")
    node.marks.append(Mark(at, at + 8, "doubt", "Hospita1", "Hospital"))
    node.marks.sort(key=lambda m: m.start)
    node.fact("ocr-suggestion", Source.OCR, "second", was="Hospita1", now="Hospital",
              rule="lexicon", start=at, end=at + 8, line_box=None)
    doc = build(node)
    cs = corrections(doc, "General", "Hospital")
    da.apply(doc, store(tmp_path, *cs))
    assert node.text == "General Hospital here"
    assert [(m.kind, m.text, m.alt) for m in node.marks] == [
        ("fix", "General", "Ge neral"), ("fix", "Hospital", "Hospita1")]
    assert len(doc.meta["decisions"]["ledger"]["applied"]) == 2


def test_two_overlapping_corrections_are_both_conflicts_and_change_nothing(tmp_path):
    text = "Ge neral rules"
    node = suggested(text, "Ge neral", "General")
    doc = build(node)
    [a] = corrections(doc, "General")
    b = json.loads(json.dumps(a))
    b["id"] = kit.mint_id()
    b["target"]["range"]["before"] = ""             # a different family, the same flagged span
    b["target"]["range"]["after"] = ""
    b["now"] = "Gen eral"
    before = unchanged_but_decisions(doc)
    da.apply(doc, store(tmp_path, a, b))
    assert [o["reason"] for o in doc.meta["decisions"]["ledger"]["orphaned"]] == ["conflict"] * 2
    assert unchanged_but_decisions(doc) == before


def test_a_correction_applied_twice_is_applied_once(tmp_path):
    doc = general()
    [c] = corrections(doc, "General")
    snap = store(tmp_path, c)
    da.apply(doc, snap)
    once = doc.to_json()
    da.apply(doc, snap)
    assert doc.to_json() == once
    [node] = [n for n in doc.root.walk() if n.role == Role.P]
    assert [f.code for f in node.facts].count("reviewed-correction") == 1
    assert [m.kind for m in node.marks] == ["fix"]


@pytest.mark.parametrize("origin,heading,updated", [
    ("heading", True, True), ("docling", True, True), ("meta", True, False),
    ("heading", False, False)])
def test_the_title_follows_a_correction_of_the_heading_it_came_from(tmp_path, origin, heading,
                                                                      updated):
    node = suggested("Ge neral Report", "Ge neral", "General")
    doc = build(node)
    doc.root.attrs["title"] = "Ge neral Report" if heading else "Another Title"
    doc.root.facts.append(Fact("title", Source.HEURISTIC, "from the heading", {"origin": origin}))
    [c] = corrections(doc, "General")
    da.apply(doc, store(tmp_path, c))
    [entry] = doc.meta["decisions"]["ledger"]["applied"]
    assert entry["title_unchanged"] is (not updated)
    assert doc.root.attrs["title"] == ("General Report" if updated else
                                       ("Ge neral Report" if heading else "Another Title"))
    if updated:
        assert doc.root.attrs["undecided_title"] == "Ge neral Report"
    else:
        assert "undecided_title" not in doc.root.attrs
    da.revert(doc)
    assert doc.root.attrs["title"] == ("Ge neral Report" if heading else "Another Title")


def test_a_keep_removes_the_doubt_and_the_suggestion_and_leaves_the_text(tmp_path):
    doc = general()
    [k] = keeps(doc)
    da.apply(doc, store(tmp_path, k))
    [node] = [n for n in doc.root.walk() if n.role == Role.P]
    assert node.text == "Ge neral rules apply here" and node.marks == []
    codes = [f.code for f in node.facts]
    assert "ocr-suggestion" not in codes and "unfinished-sentence" in codes
    [fact] = [f for f in node.facts if f.code == "reviewed-kept"]
    assert fact.source == Source.HUMAN
    assert fact.data == {"decision": k["id"], "was": "Ge neral", "rule": "lexicon"}
    [entry] = doc.meta["decisions"]["ledger"]["applied"]
    assert entry["kind"] == "keep" and entry["was"] == "Ge neral"


@pytest.mark.parametrize("reason", ["no-node", "ambiguous", "range-missing", "not-ocr"])
def test_a_decision_that_does_not_match_exactly_one_target_never_changes_the_output(
        tmp_path, reason):
    doc = general()
    [c] = corrections(doc, "General")
    if reason == "no-node":
        c["target"]["anchor"]["page"] = 2
    elif reason == "range-missing":
        c["target"]["range"]["after"] = " nowhere"
    elif reason == "ambiguous":
        twin = suggested("Ge neral rules apply here", "Ge neral", "General")
        doc.root.children.append(twin)
        confidence.apply(doc)
    else:
        doc.root.children[0].source = Source.HEURISTIC
    before = unchanged_but_decisions(doc)
    da.apply(doc, store(tmp_path, c))
    assert [o["reason"] for o in doc.meta["decisions"]["ledger"]["orphaned"]] == [reason]
    assert unchanged_but_decisions(doc) == before
    [item] = [i for i in review.items(doc) if i["role"] == "decision"]
    assert item["id"] == f"decision:{c['id']}" and item["reasons"] == [reason]


# -- alt text ----------------------------------------------------------------------------------


def drafted_figure(sha: str = "c" * 16) -> Node:
    fig = Node(Role.FIGURE, page=2, bbox=(50.0, 60.0, 250.0, 200.0), source=Source.LLM,
               attrs={"alt": "A bar chart", "provenance": "ai-drafted", "kind": "chart",
                      "description": "Bars of rising height", "warn": "ai-drafted",
                      "crop_sha": sha})
    for code in ("ai-drafted", "suggested-alt", "suggested-description", "alt-missing"):
        fig.fact(code, Source.LLM, "x")
    fig.fact("tag-alt", Source.TAGS, "kept")
    return fig


def alt_record(fig: Node, text: str = "Sales rose each quarter", decorative: bool = False,
               pdf: str = PDF) -> dict:
    return rec("alt", pdf, target={"anchor": anchor_of(fig).to_dict()},
               alt={"text": text, "decorative": decorative})


def test_a_reviewers_alt_replaces_the_drafts_and_every_trace_of_it(tmp_path):
    fig = drafted_figure()
    doc = build(fig)
    a = alt_record(fig)
    da.apply(doc, store(tmp_path, a))
    assert fig.attrs["alt"] == "Sales rose each quarter" and fig.attrs["decorative"] is False
    assert fig.attrs["provenance"] == "reviewer" and fig.attrs["reviewed"] is True
    for key in ("needs", "warn", "description", "kind"):
        assert key not in fig.attrs
    assert [f.code for f in fig.facts if f.code not in ("prior", "reviewed-alt")] == ["tag-alt"]
    [fact] = [f for f in fig.facts if f.code == "reviewed-alt"]
    assert fact.source == Source.HUMAN
    assert fact.data == {"decision": a["id"], "was": "A bar chart", "was_by": "ai-drafted",
                         "was_kind": "chart"}
    assert fig.source == Source.HUMAN
    [entry] = doc.meta["decisions"]["ledger"]["applied"]
    assert entry["kind"] == "alt" and entry["node"] == fig.id and entry["now"] == a["alt"]["text"]
    assert [i for i in review.items(doc) if i["role"] == "figure"] == []


def test_an_alt_for_a_changed_picture_is_figure_changed_and_the_draft_stays(tmp_path):
    fig = drafted_figure()
    doc = build(fig)
    a = alt_record(fig)
    fig.attrs["crop_sha"] = "d" * 16
    before = unchanged_but_decisions(doc)
    da.apply(doc, store(tmp_path, a))
    assert [o["reason"] for o in doc.meta["decisions"]["ledger"]["orphaned"]] == ["figure-changed"]
    assert unchanged_but_decisions(doc) == before
    [item] = [i for i in review.items(doc) if i["role"] == "decision"]
    assert item["page"] == 2 and item["bbox"] == [50.0, 60.0, 250.0, 200.0]


# -- on the page, and in Ask -------------------------------------------------------------------


def rendered(doc: Document, tmp_path: Path, **kw) -> str:
    from reflow.render.site import render_html
    render_html(doc, "Report", tmp_path / "site", **{"page_widths": (800,), **kw})
    return (tmp_path / "site" / "index.html").read_text(encoding="utf-8")


def test_a_corrected_word_renders_with_ocrs_reading_and_the_page_says_so(tmp_path):
    doc = build(suggested("Englewood, CO 8011O", "8011O", "80110", rule="zip-digit"))
    [c] = corrections(doc, "80110")
    da.apply(doc, store(tmp_path, c))
    html = rendered(doc, tmp_path)
    assert ('<span class="reviewed-fix" data-was="8011O" title="Corrected by a reviewer. '
            'OCR read: 8011O">80110</span>') in html
    note = ('<p class="review-note" role="note" data-generated>A reviewer corrected 1 word on '
            'this page. OCR read ‘8011O’; the page shows ‘80110’.</p>')
    assert note in html
    assert html.index('<p class="pg-label">') < html.index(note) < html.index("Englewood")


def test_a_reviewers_alt_is_marked_and_has_no_ai_badge(tmp_path):
    fig = drafted_figure()
    doc = build(fig)
    da.apply(doc, store(tmp_path, alt_record(fig)))
    html = rendered(doc, tmp_path, figures={fig.id: ("p0002-1.webp", 200, 140)})
    assert 'alt="Sales rose each quarter"' in html and 'data-alt-by="reviewer"' in html
    assert "ai-badge" not in html and "AI-drafted" not in html and "Bars of rising" not in html


def test_ask_quotes_the_corrected_word_with_its_range_but_never_a_reviewers_alt(tmp_path):
    from reflow.render.passages import passages
    node = suggested("Englewood, CO 8011O", "8011O", "80110", rule="zip-digit")
    fig = drafted_figure()
    plain = Node(Role.P, page=1, bbox=(72.0, 300.0, 300.0, 312.0), text="Nothing changed")
    doc = build(node, fig, plain)
    [c] = corrections(doc, "80110")
    da.apply(doc, store(tmp_path, c, alt_record(fig)))
    got = list(passages(doc))
    assert [p.text for p in got] == ["Englewood, CO 80110", "Nothing changed"]
    corrected = got[0]
    assert corrected.fixed == ((14, 19, "8011O"),)
    assert corrected.to_line().count('"f":[[14,19,"8011O"]]') == 1
    assert '"f"' not in got[1].to_line()
    assert corrected.text[14:19] == "80110"


def test_a_correction_moves_no_other_mark_or_link_of_the_node(tmp_path):
    from reflow.model import Mark, Span
    text = "cat cat cat cat"
    node = Node(Role.P, page=1, bbox=BOX, text=text, source=Source.OCR,
                marks=[Mark(4, 7, "doubt", "cat", "dog"), Mark(8, 11, "doubt", "cat")],
                spans=[Span(12, 15, "link", "https://x.test")])
    doc = build(node)
    snap = store(tmp_path, rec("correct", target={"anchor": anchor_of(node).to_dict(), "range": {
        "was": "cat", "before": "cat ", "after": " cat cat", "rule": "split-word"}}, now="dog"))
    da.apply(doc, snap)
    assert node.text == "cat dog cat cat"
    assert [(m.start, m.end, m.kind) for m in node.marks] == [(4, 7, "fix"), (8, 11, "doubt")]
    assert [(s.start, s.end, s.kind) for s in node.spans] == [(12, 15, "link")]


@pytest.mark.parametrize("as_published", [True, False])
def test_a_correction_finds_its_word_past_characters_the_review_queue_does_not_show(
        tmp_path, as_published):
    """review.json holds the words as published, and a record copied from it must still find
    them; so must a record made when the queue held the text as read."""
    doc = flagged(zip_node("\uf0b7\x07Englewood, CO 8011O"))
    [item] = [i for i in review.items(doc) if i.get("suggestions")]
    s = (published_json(item) if as_published else item)["suggestions"][0]
    assert ("\uf0b7" in s["before"]) is not as_published
    record = rec("correct", target={"anchor": s["anchor"], "range": {
        "was": s["was"], "before": s["before"], "after": s["after"], "rule": s["rule"]}},
        now="80110")
    da.apply(doc, store(tmp_path, record))
    assert doc.meta["decisions"]["ledger"]["orphaned"] == []
    [node] = doc.root.children
    assert node.text == "\uf0b7\x07Englewood, CO 80110"
    assert [node.text[m.start:m.end] for m in node.marks if m.kind == "fix"] == ["80110"]

    # A later build that already reads the word right has nothing left to do.
    again = flagged(zip_node("\uf0b7\x07Englewood, CO 80110"))
    da.apply(again, store(tmp_path, record, name="again.jsonl"))
    assert len(again.meta["decisions"]["ledger"]["satisfied"]) == 1


TWINS = ("Mail it to \ue001Englewood, CO 8011O by the end of June. "
         "Mail it to \ue002Englewood, CO 8011O by the end of June.")


def twins(text: str = TWINS) -> Document:
    """One OCR node with the same doubted ZIP code twice, each with its suggestion."""
    from reflow.model import Mark
    node = suggested(text, "8011O", "80110", rule="zip-digit")
    at = text.rindex("8011O")
    node.marks.append(Mark(at, at + 5, "doubt", "8011O", "80110"))
    node.fact("ocr-suggestion", Source.OCR, "second", was="8011O", now="80110",
              rule="zip-digit", start=at, end=at + 5, line_box=None)
    return build(node)


def target_of(s: dict) -> dict:
    return {"anchor": s["anchor"], "range": {
        "was": s["was"], "before": s["before"], "after": s["after"], "rule": s["rule"]}}


@pytest.mark.parametrize("which", [0, 1])
def test_a_record_as_read_still_reaches_its_own_place_of_two_that_publish_alike(tmp_path, which):
    """Two flagged words whose surroundings differ only in a character the queue no longer shows.
    A record made when it showed them names one place, and must still reach that one."""
    doc = twins()
    [item] = [i for i in review.items(doc) if i.get("suggestions")]
    suggestions = item["suggestions"]
    assert "\ue001" in suggestions[0]["before"] and "\ue002" in suggestions[1]["before"]
    assert published_json(suggestions[0])["before"] == published_json(suggestions[1])["before"]
    da.apply(doc, store(tmp_path, rec("correct", target=target_of(suggestions[which]), now="80110")))
    assert doc.meta["decisions"]["ledger"]["orphaned"] == []
    [node] = doc.root.children
    at = [TWINS.index("8011O"), TWINS.rindex("8011O")][which]
    assert node.text == TWINS[:at] + "80110" + TWINS[at + 5:]


def test_a_record_from_todays_queue_that_names_two_places_reaches_neither(tmp_path):
    """Copied from the queue as published, the same words are at both places. That holds when
    only one place has the removed character too: read as written the record's words would be
    found once, at the other place, and the wrong word would be changed."""
    for text in (TWINS, TWINS.replace("\ue002", "")):
        doc = twins(text)
        [item] = [i for i in review.items(doc) if i.get("suggestions")]
        unclear = rec("correct", target=target_of(published_json(item)["suggestions"][0]), now="80110")
        da.apply(doc, store(tmp_path, unclear, name=f"unclear-{len(text)}.jsonl"))
        assert [o["reason"] for o in doc.meta["decisions"]["ledger"]["orphaned"]] == ["range-missing"]
        assert doc.root.children[0].text == text


@pytest.mark.parametrize("keep_from", ["today", "earlier"])
def test_a_keep_replaces_a_correction_of_the_same_word_made_from_the_other_queue(tmp_path, keep_from):
    """One flagged word, decided twice: once when the queue showed a private-use character beside
    it, once from the queue as published, in either order. The later record is the decision."""
    doc = flagged(zip_node("\uf0b7\x07Englewood, CO 8011O"))
    [item] = [i for i in review.items(doc) if i.get("suggestions")]
    as_read, as_published = item["suggestions"][0], published_json(item)["suggestions"][0]
    assert as_read["before"] != as_published["before"]
    first, second = (as_read, as_published) if keep_from == "today" else (as_published, as_read)
    correct = rec("correct", target=target_of(first), now="80110")
    keep = rec("keep", target=target_of(second))
    da.apply(doc, store(tmp_path, correct, keep))
    ledger = doc.meta["decisions"]["ledger"]
    assert ledger["orphaned"] == []
    assert [e["kind"] for e in ledger["applied"]] == ["keep"]
    [node] = doc.root.children
    assert node.text == "\uf0b7\x07Englewood, CO 8011O" and node.marks == []
