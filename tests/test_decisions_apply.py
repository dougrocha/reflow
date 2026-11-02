"""Applying a reviewer's decisions to the model (#103): identity, dismissals, orphans, the ledger,
and the corrections, keeps and alt texts that still match. Built from real Node and Document
objects and stores written by the test writer, so a record is read the way a real one is."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import decisions_kit as kit
from reflow.analyze import confidence, decisions as d, review
from reflow.analyze.anchors import anchor_of
from reflow.analyze.ocr_words import flag
from reflow.model import Document, Fact, Node, PageInfo, Role, Source

PDF = "a1" * 32
OTHER = "b2" * 32
BOX = (72.0, 100.0, 300.0, 112.0)
ZIP = "Englewood, CO 8011O"
NOW = "2026-10-28T09:14:03Z"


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
    return {"v": 1, "id": kit.mint_id(), "at": NOW, "pdf": pdf, "kind": kind, **fields}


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


# -- the registry ------------------------------------------------------------------------------


def test_the_six_decision_codes_are_registered():
    for code in ("reviewed-correction", "reviewed-kept", "reviewed-alt"):
        spec = confidence.CODES[code]
        assert (spec.weight, spec.severity) == (0, None)
    for code in ("decision-orphaned", "decisions-other-pdf", "decisions-unreadable"):
        spec = confidence.CODES[code]
        assert (spec.severity, spec.scope) == ("warning", "doc")


# -- the ledger --------------------------------------------------------------------------------


def test_a_missing_store_gives_an_empty_ledger_and_changes_nothing_else(tmp_path):
    doc = build(zip_node())
    before = unchanged_but_decisions(doc)
    d.apply(doc, d.read(tmp_path / "none.jsonl"))
    ledger = doc.meta["decisions"]["ledger"]
    assert ledger["v"] == 1 and ledger["source"] == {"sha256": PDF}
    assert all(ledger[k] == [] for k in ("applied", "satisfied", "dismissed", "refused",
                                         "orphaned", "stale", "proposals"))
    assert ledger["store"]["id"] is None and ledger["store"]["error"] is None
    assert unchanged_but_decisions(doc) == before


def test_the_ledger_counts_what_the_store_holds(tmp_path):
    snap = store(tmp_path, rec("dismiss", findings=["f" * 16]),
                 rec("future", v=2), {"v": 1, "id": "x", "kind": "keep"})
    doc = build()
    d.apply(doc, snap)
    s = doc.meta["decisions"]["ledger"]["store"]
    assert s["id"] == snap.store and s["bytes"] == snap.bytes and s["lines"] == snap.lines
    assert s["unsupported"] == [{"id": s["unsupported"][0]["id"], "v": 2, "kind": "future"}]
    assert len(s["invalid"]) == 1


def test_a_store_that_could_not_be_read_is_one_warning(tmp_path):
    path = tmp_path / "s.jsonl"
    path.write_text("not a header\n", encoding="utf-8")
    doc = build()
    d.apply(doc, d.read(path))
    assert doc.meta["decisions"]["ledger"]["store"]["error"] == "no-header"
    [fact] = [f for f in doc.root.facts if f.code == "decisions-unreadable"]
    assert fact.source == Source.HUMAN
    assert [i["warn"] for i in review.items(doc)] == ["decisions-unreadable"]


def test_a_torn_tail_or_an_unreadable_line_is_the_same_warning(tmp_path):
    for junk in (b'{"v": 1, "id"', b"[1, 2]\n"):
        path = tmp_path / f"s{len(junk)}.jsonl"
        kit.new_store(path, "doc")
        with open(path, "ab") as f:
            f.write(junk)
        doc = build()
        d.apply(doc, d.read(path))
        assert [f.code for f in doc.root.facts] == ["decisions-unreadable"]


def test_the_ledger_is_written_from_explicit_fields_so_a_reviewer_name_never_reaches_it(tmp_path):
    doc = build(zip_node())
    other = rec("dismiss", OTHER, findings=["f" * 16], by="doug@example.com", email="x@y.z")
    future = rec("future", by="doug@example.com")
    future["v"] = 2
    d.apply(doc, store(tmp_path, other, future))
    text = json.dumps(doc.meta["decisions"]["ledger"])
    assert "@" not in text and '"by"' not in text and '"email"' not in text


# -- the PDF identity --------------------------------------------------------------------------


def test_a_decision_made_on_another_pdf_is_orphaned_and_the_document_warned_once(tmp_path):
    doc = flagged(zip_node())
    [fp] = [f["id"] for i in review.items(doc) for f in i["findings"]][:1]
    records = [correction(doc, pdf=OTHER), rec("keep", OTHER, target={
        "anchor": anchor_of(zip_node()).to_dict(), "range": {
            "was": "8011O", "before": "CO ", "after": "", "rule": "zip-digit"}}),
        dismiss(fp, pdf=OTHER)]
    before = unchanged_but_decisions(doc)
    d.apply(doc, store(tmp_path, *records))
    ledger = doc.meta["decisions"]["ledger"]
    assert [o["reason"] for o in ledger["orphaned"]] == ["other-pdf"] * 3
    assert ledger["applied"] == [] and ledger["dismissed"] == []
    assert [f.code for f in doc.root.facts].count("decisions-other-pdf") == 1
    assert unchanged_but_decisions(doc) == before


def test_other_pdf_orphans_are_in_the_queue_with_their_own_items(tmp_path):
    doc = flagged(zip_node())
    c = correction(doc, pdf=OTHER)
    d.apply(doc, store(tmp_path, c))
    items = review.items(doc)
    [orphan] = [i for i in items if i["role"] == "decision"]
    assert orphan["id"] == f"decision:{c['id']}" and orphan["warn"] == "decision-orphaned"
    assert orphan["severity"] == "warning" and orphan["page"] == 1
    assert orphan["bbox"] == list(BOX) and orphan["pageSize"] == [612, 792]
    assert "8011O" in orphan["text"] and "80110" in orphan["text"]
    assert orphan["reasons"] == ["other-pdf"]
    assert [i["warn"] for i in items if i["role"] == "doc"] == ["decisions-other-pdf"]


def test_an_orphan_on_a_page_the_document_lacks_still_has_an_item(tmp_path):
    doc = flagged(zip_node())
    c = correction(doc, pdf=OTHER)
    c["target"]["anchor"]["page"] = 99
    d.apply(doc, store(tmp_path, c))
    [orphan] = [i for i in review.items(doc) if i["role"] == "decision"]
    assert orphan["page"] is None and orphan["bbox"] is None and orphan["targets"] == []


def test_one_matching_record_among_twenty_others_applies(tmp_path):
    doc = build(Node(Role.P, page=1, bbox=BOX, text="Fee schedule",
                     facts=[Fact("unfinished-sentence", Source.HEURISTIC, "stops")]))
    [fp] = finding_ids(doc).values()
    many = [dismiss(f"{i:016x}", pdf=OTHER) for i in range(20)]
    d.apply(doc, store(tmp_path, *many[:10], dismiss(fp), *many[10:]))
    ledger = doc.meta["decisions"]["ledger"]
    assert [x["finding"] for x in ledger["dismissed"]] == [fp]
    assert len(ledger["orphaned"]) == 20
    assert not [i for i in review.items(doc) if i["role"] == "p"]


def test_a_reattach_makes_the_old_pdfs_records_eligible_again(tmp_path):
    doc = build(Node(Role.P, page=1, bbox=BOX, text="Fee schedule",
                     facts=[Fact("unfinished-sentence", Source.HEURISTIC, "stops")]))
    [fp] = finding_ids(doc).values()
    link = rec("reattach", PDF, **{"from": OTHER, "to": PDF})
    d.apply(doc, store(tmp_path, dismiss(fp, pdf=OTHER), link))
    ledger = doc.meta["decisions"]["ledger"]
    assert [x["finding"] for x in ledger["dismissed"]] == [fp] and ledger["orphaned"] == []
    assert not [f for f in doc.root.facts if f.code == "decisions-other-pdf"]


def test_a_document_without_a_hash_applies_nothing(tmp_path):
    doc = build(sha="")
    doc.meta.pop("sha256")
    d.apply(doc, store(tmp_path, dismiss("f" * 16)))
    assert [o["reason"] for o in doc.meta["decisions"]["ledger"]["orphaned"]] == ["other-pdf"]


# -- dismissals --------------------------------------------------------------------------------


def stops(text="Fee schedule", page=1, box=BOX) -> Node:
    return Node(Role.P, page=page, bbox=box, text=text,
                facts=[Fact("unfinished-sentence", Source.HEURISTIC, "stops mid-sentence")])


def test_a_dismissed_warning_leaves_the_queue_and_the_ledger_names_it(tmp_path):
    doc = build(stops())
    [fp] = finding_ids(doc).values()
    d.apply(doc, store(tmp_path, dismiss(fp)))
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
    d.apply(doc, store(tmp_path, dismiss(ids["unfinished-sentence"])))
    [item] = review.items(doc)
    assert item["warn"] == "ocr-image-text"
    assert [f["code"] for f in item["findings"]] == ["ocr-image-text"]
    assert item["targets"] == []


def test_a_dismissed_warning_on_a_node_with_an_error_leaves_the_error_item(tmp_path):
    node = stops()
    node.fact("dropped-ligature", Source.HEURISTIC, "missing fi")
    doc = build(node)
    ids = finding_ids(doc)
    d.apply(doc, store(tmp_path, dismiss(ids["unfinished-sentence"])))
    [item] = review.items(doc)
    assert item["severity"] == "error"


def test_an_error_cannot_be_dismissed(tmp_path):
    node = Node(Role.P, page=1, bbox=BOX, text="Fee schedule",
                facts=[Fact("dropped-ligature", Source.HEURISTIC, "missing fi")])
    doc = build(node)
    [fp] = finding_ids(doc).values()
    d.apply(doc, store(tmp_path, dismiss(fp)))
    [item] = review.items(doc)
    assert item["severity"] == "error"
    ledger = doc.meta["decisions"]["ledger"]
    assert ledger["refused"] == [{"id": ledger["refused"][0]["id"], "finding": fp,
                                  "reason": "refused-error"}]
    assert ledger["dismissed"] == [] and doc.meta["decisions"]["dismissed"] == []


def test_a_decision_warning_cannot_be_dismissed(tmp_path):
    doc = build()
    d.apply(doc, store(tmp_path, dismiss("f" * 16, pdf=OTHER)))
    [fp] = [f["id"] for i in review.items(doc) for f in i["findings"]]
    d.apply(doc, store(tmp_path, dismiss("f" * 16, pdf=OTHER), dismiss(fp), name="t.jsonl"))
    ledger = doc.meta["decisions"]["ledger"]
    assert [r["reason"] for r in ledger["refused"]] == ["refused-error"]
    assert [i["warn"] for i in review.items(doc)] == ["decisions-other-pdf"]


def test_a_finding_whose_evidence_changed_comes_back_and_the_old_dismissal_is_stale(tmp_path):
    first = build(stops())
    [fp] = finding_ids(first).values()
    again = build(Node(Role.P, page=1, bbox=BOX, text="Fee schedule",
                       facts=[Fact("unfinished-sentence", Source.HEURISTIC, "stops at a comma")]))
    snap = store(tmp_path, dismiss(fp))
    d.apply(again, snap)
    assert [i["warn"] for i in review.items(again)] == ["unfinished-sentence"]
    [entry] = again.meta["decisions"]["ledger"]["stale"]
    assert entry["finding"] == fp and entry["kind"] == "dismiss"


def test_a_page_with_two_warnings_and_one_dismissed_keeps_the_other_reason(tmp_path):
    facts = [Fact("scan-noisy", Source.HEURISTIC, "grainy"),
             Fact("ocr-band-missing", Source.HEURISTIC, "band")]
    doc = build()
    doc.pages[0].facts = facts
    ids = finding_ids(doc)
    d.apply(doc, store(tmp_path, dismiss(ids["scan-noisy"])))
    [item] = review.items(doc)
    assert item["warn"] == "ocr-band-missing" and item["reasons"] == [
        confidence.CODES["ocr-band-missing"].label]
    assert item["targets"] == [] and [f["code"] for f in item["findings"]] == ["ocr-band-missing"]


def test_a_dismissed_group_leaves_its_members_and_a_new_member_comes_back(tmp_path):
    def member(i, text=None):
        return Node(Role.P, page=1, bbox=(72.0, 100.0 + 30 * i, 300.0, 112.0 + 30 * i),
                    text=text or f"Block number {i}", source=Source.OCR,
                    facts=[Fact("ocr-image-text", Source.OCR, "from an image")])
    doc = build(member(0), member(1))
    [group] = review.items(doc)
    assert "group" in group
    d.apply(doc, store(tmp_path, dismiss(*[f["id"] for f in group["findings"]])))
    assert review.items(doc) == []
    later = build(member(0), member(1), member(2))
    d.apply(later, store(tmp_path, dismiss(*[f["id"] for f in group["findings"]]), name="t"))
    [back] = review.items(later)
    assert [f["code"] for f in back["findings"]] == ["ocr-image-text"]
    assert "group" not in back and back["bbox"][1] == 160.0


def test_a_dismissed_low_confidence_item_leaves_the_queue(tmp_path):
    table = Node(Role.TABLE, page=1, bbox=(10.0, 20.0, 110.0, 40.0), confidence=0.4)
    doc = build(table)
    [item] = review.items(doc)
    assert item["warn"] == "low-confidence"
    d.apply(doc, store(tmp_path, dismiss(item["findings"][0]["id"])))
    assert review.items(doc) == []


ENGLISH = ("the and of to is are with for that this from which have has were was be it a in "
           "on as by an at or not but all can their there would about more other into than ") * 6


def test_a_dismissed_language_item_leaves_the_queue(tmp_path):
    doc = build(Node(Role.P, page=1, text=ENGLISH), lang="es")
    [item] = review.items(doc)
    assert item["warn"] == "language-mismatch"
    d.apply(doc, store(tmp_path, dismiss(item["findings"][0]["id"])))
    assert review.items(doc) == []


def test_an_undone_dismissal_does_not_apply(tmp_path):
    doc = build(stops())
    [fp] = finding_ids(doc).values()
    first = dismiss(fp)
    d.apply(doc, store(tmp_path, first, rec("undo", of=first["id"])))
    assert [i["warn"] for i in review.items(doc)] == ["unfinished-sentence"]
    assert doc.meta["decisions"]["ledger"]["stale"] == []


# -- revert, and applying twice ----------------------------------------------------------------


def test_apply_twice_equals_apply_once(tmp_path):
    doc = build(stops())
    [fp] = finding_ids(doc).values()
    snap = store(tmp_path, dismiss(fp), dismiss("e" * 16, pdf=OTHER))
    d.apply(doc, snap)
    once = doc.to_json()
    d.apply(doc, snap)
    assert doc.to_json() == once


def test_revert_of_apply_is_the_model_it_started_from(tmp_path):
    doc = flagged(zip_node(), stops("Fee schedule", box=(72.0, 200.0, 300.0, 212.0)))
    [fp] = [f["id"] for i in review.items(doc) for f in i["findings"]
            if f["code"] == "unfinished-sentence"]
    start = doc.to_json()
    d.apply(doc, store(tmp_path, dismiss(fp), correction(doc, pdf=OTHER)))
    assert doc.to_json() != start
    d.revert(doc)
    assert doc.to_json() == start


def test_a_non_matching_decision_changes_nothing_but_its_orphan_record(tmp_path):
    doc = flagged(zip_node())
    c = correction(doc)
    c["target"]["range"]["was"] = "gone"        # the word is no longer there
    c["target"]["range"]["before"] = c["target"]["range"]["after"] = ""
    before = unchanged_but_decisions(doc)
    d.apply(doc, store(tmp_path, c))
    assert unchanged_but_decisions(doc) == before
    assert [o["reason"] for o in doc.meta["decisions"]["ledger"]["orphaned"]] == ["range-missing"]
    assert [f.code for f in doc.root.facts] == ["decision-orphaned"]
