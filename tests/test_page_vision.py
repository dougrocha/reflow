"""Page vision (#218): a local vision model's answers become proposals, and only a reviewer's
accept lets one change the output. Nothing here loads a model: the provider is a stub or the
cache is replayed. These test the contract (closed answers, proposals, review, the text check),
not what a model says."""

import json
from pathlib import Path

import pytest
from conftest import make_text_pdf
from typer.testing import CliRunner

from reflow.analyze import page_vision as pv
from reflow.analyze import proposals as pr
from reflow.analyze.confidence import CODES
from reflow.analyze.sections import nest_sections
from reflow.cli import app
from reflow.convert import convert
from reflow.model import Document, Node, PageInfo, Role
from reflow.run import Options


def head(text, box, role=Role.H2, page=1):
    return Node(role, page=page, bbox=box, text=text)


def para(text, box, page=1):
    return Node(Role.P, page=page, bbox=box, text=text)


def document(*nodes):
    return Document(Node(Role.DOC, children=nest_sections(list(nodes))),
                    pages=[PageInfo(1, 612, 792)], meta={"sha256": "abc"})


def sample():
    return document(head("Report", (72, 40, 300, 60), Role.H1),
                    head("Introduction", (72, 80, 300, 96)),
                    para("This report covers the year.", (72, 100, 500, 112)),
                    head("Form 12-B rev 3", (72, 130, 300, 142)),
                    para("Results", (72, 160, 200, 172)),
                    para("Sales rose in every region.", (72, 180, 500, 192)))


def question(doc):
    return pv.question_for(doc, doc.pages[0])


def ids_by_text(q):
    return {b.snippet: b.id for b in q.blocks}


# -- the answer is parsed once, and anything outside the closed vocabulary rejects it ------------


def test_a_well_formed_answer_parses_to_block_ids_and_fixed_words():
    q = question(sample())
    b = ids_by_text(q)
    answer = pv.parse_answer(q, {"blocks": [{"id": b["Introduction"], "role": "heading"},
                                            {"id": b["Results"], "role": "heading"}]})
    assert answer.roles == {b["Introduction"]: pv.Word.HEADING, b["Results"]: pv.Word.HEADING}


@pytest.mark.parametrize("reply", [
    {"blocks": [{"id": "b2", "role": "heading"}], "note": "Results is a heading"},   # extra key
    {"blocks": [{"id": "b2", "role": "Heading"}]},                 # not a word of the list
    {"blocks": [{"id": "b2", "role": "a section title"}]},         # free text
    {"blocks": [{"id": "b99", "role": "heading"}]},                # an id that was not offered
    {"blocks": [{"id": "b2", "role": "heading", "text": "Results"}]},   # a rewrite attempt
    {"blocks": [{"id": "b2", "role": "heading"}, {"id": "b2", "role": "paragraph"}]},
    {"blocks": [{"id": 2, "role": "heading"}]},
    {"blocks": "b2 heading"},
    {"blocks": [["b2", "heading"]]},
    {},
    ["b2", "heading"],
    "heading",
])
def test_any_other_string_key_or_shape_rejects_the_whole_answer(reply):
    q = question(sample())
    with pytest.raises(pv.AnswerRejected):
        pv.parse_answer(q, reply)


def test_a_rejected_answer_keeps_none_of_its_valid_parts():
    q = question(sample())
    b = ids_by_text(q)
    reply = {"blocks": [{"id": b["Results"], "role": "heading"},
                        {"id": b["Introduction"], "role": "subtitle"}]}
    with pytest.raises(pv.AnswerRejected):
        pv.parse_answer(q, reply)


def test_the_schema_the_model_answers_in_has_no_free_string():
    q = question(sample())

    def strings(node):
        if isinstance(node, dict):
            if node.get("type") == "string":
                yield node
            for v in node.values():
                yield from strings(v)
        elif isinstance(node, list):
            for v in node:
                yield from strings(v)

    found = list(strings(q.schema()))
    assert found and all("enum" in s for s in found)


# -- answers become proposals; the document is left alone ----------------------------------------


def test_heading_disagreements_become_proposals_and_change_nothing():
    doc = sample()
    before = doc.to_json()
    q = question(doc)
    b = ids_by_text(q)
    answer = pv.parse_answer(q, {"blocks": [
        {"id": b["Report"], "role": "paragraph"},             # the title (h1) is never proposed
        {"id": b["Introduction"], "role": "heading"},         # agrees
        {"id": b["Form 12-B rev 3"], "role": "label"},        # a heading it reads as a label
        {"id": b["Results"], "role": "heading"},              # a paragraph it reads as a heading
        {"id": b["Sales rose in every region."], "role": "list"}]})   # not about headings
    got = pv.proposals_for(doc, q, answer, model="stub")
    assert sorted((p.change, p.was, p.word, p.text) for p in got) == [
        (pr.Change.DEMOTE_HEADING, Role.H2, pv.Word.LABEL, "Form 12-B rev 3"),
        (pr.Change.PROMOTE_HEADING, Role.P, pv.Word.HEADING, "Results")]
    assert all(p.document_text == pr.text_digest(doc) for p in got)
    assert doc.to_json() == before


def test_a_proposal_id_is_stable_across_runs_and_names_its_change():
    a = pr.Proposal.make(pr.Change.DEMOTE_HEADING, "n1", 1, Role.H2, pv.Word.LABEL, "x",
                         pr.TextDigest("d1"), "m")
    b = pr.Proposal.make(pr.Change.DEMOTE_HEADING, "n1", 1, Role.H2, pv.Word.NOISE, "x",
                         pr.TextDigest("d2"), "m")
    c = pr.Proposal.make(pr.Change.PROMOTE_HEADING, "n1", 1, Role.H2, pv.Word.HEADING, "x",
                         pr.TextDigest("d1"), "m")
    assert a.id == b.id != c.id


# -- only a reviewer's accept makes an applicable proposal ---------------------------------------


def demotion(doc):
    q = question(doc)
    b = ids_by_text(q)
    answer = pv.parse_answer(q, {"blocks": [{"id": b["Form 12-B rev 3"], "role": "label"}]})
    (proposal,) = pv.proposals_for(doc, q, answer, model="stub")
    return proposal


def test_an_accepted_proposal_cannot_be_made_without_a_decision():
    proposal = demotion(sample())
    with pytest.raises(TypeError):
        pr.Accepted(proposal, proposal.document_text, object())
    with pytest.raises(TypeError):
        pr.Accepted(proposal, proposal.document_text)   # type: ignore[call-arg]


def test_review_sorts_proposals_by_decision():
    doc = sample()
    proposal = demotion(doc)
    accept = pr.Decisions({proposal.id: pr.Decided(pr.Verdict.ACCEPT, proposal.document_text)})
    reject = pr.Decisions({proposal.id: pr.Decided(pr.Verdict.REJECT, proposal.document_text)})
    assert pr.review([proposal], pr.Decisions({})).accepted == []
    assert pr.review([proposal], reject).accepted == []
    assert pr.review([proposal], reject).status[proposal.id] is pr.Status.REJECTED
    assert pr.review([proposal], pr.Decisions({})).status[proposal.id] is pr.Status.PENDING
    (accepted,) = pr.review([proposal], accept).accepted
    assert pr.review([proposal], accept).status == {}
    assert accepted.proposal is proposal


def test_an_accepted_proposal_applies_only_when_the_text_is_unchanged():
    doc = sample()
    proposal = demotion(doc)
    text = pr.text_digest(doc)
    (accepted,) = pr.review([proposal], pr.Decisions(
        {proposal.id: pr.Decided(pr.Verdict.ACCEPT, text)})).accepted
    assert pr.apply(doc, accepted) is pr.Status.APPLIED
    node = next(n for n in doc.root.walk() if n.text == "Form 12-B rev 3")
    assert node.role == Role.P
    assert [f.code for f in node.facts] == ["vision-accepted"]
    assert pr.text_digest(doc) == text


def test_an_accepted_proposal_on_changed_text_is_stale_and_changes_nothing():
    doc = sample()
    proposal = demotion(doc)
    (accepted,) = pr.review([proposal], pr.Decisions(
        {proposal.id: pr.Decided(pr.Verdict.ACCEPT, proposal.document_text)})).accepted
    para_node = next(n for n in doc.root.walk() if n.text == "This report covers the year.")
    para_node.text = "This report covers the year 2025."   # OCR read the page differently
    before = doc.to_json()
    assert pr.apply(doc, accepted) is pr.Status.STALE
    assert doc.to_json() == before


def test_an_accepted_proposal_whose_block_changed_role_is_stale():
    doc = sample()
    proposal = demotion(doc)
    (accepted,) = pr.review([proposal], pr.Decisions(
        {proposal.id: pr.Decided(pr.Verdict.ACCEPT, proposal.document_text)})).accepted
    next(n for n in doc.root.walk() if n.text == "Form 12-B rev 3").role = Role.P
    assert pr.apply(doc, accepted) is pr.Status.STALE


def test_a_promotion_takes_the_level_of_the_heading_before_it():
    doc = sample()
    q = question(doc)
    b = ids_by_text(q)
    answer = pv.parse_answer(q, {"blocks": [{"id": b["Results"], "role": "heading"}]})
    (proposal,) = pv.proposals_for(doc, q, answer, model="stub")
    (accepted,) = pr.review([proposal], pr.Decisions(
        {proposal.id: pr.Decided(pr.Verdict.ACCEPT, proposal.document_text)})).accepted
    assert pr.apply(doc, accepted) is pr.Status.APPLIED
    sections = [c for c in doc.root.children if c.role == Role.SECTION]
    assert [s.children[0].text for s in sections] == ["Introduction", "Form 12-B rev 3",
                                                       "Results"]
    assert sections[-1].children[0].role == Role.H2


# -- the decisions file is parsed at its boundary too ---------------------------------------------


def test_decisions_round_trip_and_reject_anything_else(tmp_path):
    path = tmp_path / "d.json"
    decided = pr.Decisions({pr.ProposalId("pv-1"): pr.Decided(pr.Verdict.ACCEPT,
                                                              pr.TextDigest("a" * 64))})
    pr.save_decisions(path, decided)
    assert pr.load_decisions(path) == decided
    assert pr.load_decisions(tmp_path / "missing.json") == pr.Decisions({})
    for bad in ({"pv-1": {"verdict": "yes", "text": "a" * 64}},
                {"pv-1": {"verdict": "accept"}},
                {"pv-1": {"verdict": "accept", "text": "a" * 64, "note": "looks right"}},
                ["pv-1"]):
        path.write_text(json.dumps(bad))
        with pytest.raises(ValueError):
            pr.load_decisions(path)


def test_codes_are_registered():
    assert CODES["vision-accepted"].severity is None


def test_options_default_off_and_check_the_cap():
    assert Options().assist_page_vision is False
    with pytest.raises(ValueError):
        Options(assist_page_vision_max_pages=-1)


# -- the pass end to end, with a stub model ------------------------------------------------------


class StubProvider:
    """Calls every heading a label and every paragraph a heading. Not a model."""
    cache_id = "stub-vision"

    def __init__(self):
        self.calls = 0

    def check(self, question, image):
        self.calls += 1
        assert image.startswith(b"\x89PNG")
        return {"blocks": [{"id": b.id, "role": "label" if b.role == "heading" else "heading"}
                           for b in question.blocks]}


def make_pdf(path: Path) -> Path:
    return make_text_pdf(path, [[
        (72, 60, 22, "Annual Report", "B"),
        (72, 120, 15, "Background", "B"),
        (72, 150, 11, "The council met four times this year to review the budget and the plan."),
        (72, 166, 11, "Each meeting was open to the public and recorded in the minutes kept."),
        (72, 210, 15, "Findings", "B"),
        (72, 240, 11, "Spending stayed within the budget, and the reserve grew by a small amount."),
        (72, 256, 11, "No new borrowing was needed, and every project finished within its year."),
    ]])


IGNORED = {"working.pdf", "ai-assist-cache.json", pv.PROPOSALS_JSON, pr.DECISIONS_JSON}


def files(out: Path) -> dict[str, bytes]:
    return {p.relative_to(out).as_posix(): p.read_bytes() for p in sorted(out.rglob("*"))
            if p.is_file() and p.relative_to(out).parts[0] not in IGNORED}


def test_unreviewed_or_rejected_proposals_leave_the_output_byte_identical(tmp_path):
    """Done when (#218): a rejected or unreviewed proposal leaves the output identical to a run
    without the pass; an accepted one is applied after the text check."""
    pdf = make_pdf(tmp_path / "report.pdf")
    off = tmp_path / "off"
    convert(pdf, off, page_images=False)
    baseline = files(off)

    on = tmp_path / "on"
    stub = StubProvider()
    summary = convert(pdf, on, page_images=False, assist_page_vision=True,
                      page_vision_provider=stub)
    assert stub.calls == 1
    record = json.loads((on / pv.PROPOSALS_JSON).read_text())
    assert summary.page_vision["proposals"] == len(record["proposals"]) > 0
    assert {p["status"] for p in record["proposals"]} == {"pending"}
    assert files(on) == baseline                                    # unreviewed

    runner = CliRunner()
    ids = [p["id"] for p in record["proposals"]]
    result = runner.invoke(app, ["review", str(on), *sum((["--reject", i] for i in ids), [])])
    assert result.exit_code == 0, result.output
    convert(pdf, on, page_images=False, assist_page_vision=True)   # replayed from the cache
    assert {p["status"] for p in json.loads((on / pv.PROPOSALS_JSON).read_text())["proposals"]} \
        == {"rejected"}
    assert files(on) == baseline                                    # rejected

    demote = next(p for p in record["proposals"] if p["change"] == "demote-heading"
                  and p["text"] == "Findings")
    result = runner.invoke(app, ["review", str(on), "--accept", demote["id"]])
    assert result.exit_code == 0, result.output
    convert(pdf, on, page_images=False, assist_page_vision=True)
    statuses = {p["id"]: p["status"]
                for p in json.loads((on / pv.PROPOSALS_JSON).read_text())["proposals"]}
    assert statuses[demote["id"]] == "applied"
    doc = Document.from_json((on / "document.json").read_text())
    node = next(n for n in doc.root.walk() if n.text == "Findings")
    assert node.role == Role.P
    assert pr.text_digest(doc) == pr.text_digest(Document.from_json(
        (off / "document.json").read_text()))
    assert files(on) != baseline


def test_an_accept_given_on_other_text_is_not_applied(tmp_path):
    pdf = make_pdf(tmp_path / "report.pdf")
    off, on = tmp_path / "off", tmp_path / "on"
    convert(pdf, off, page_images=False)
    convert(pdf, on, page_images=False, assist_page_vision=True,
            page_vision_provider=StubProvider())
    record = json.loads((on / pv.PROPOSALS_JSON).read_text())
    first = record["proposals"][0]["id"]
    pr.save_decisions(on / pr.DECISIONS_JSON, pr.Decisions(
        {pr.ProposalId(first): pr.Decided(pr.Verdict.ACCEPT, pr.TextDigest("0" * 64))}))
    convert(pdf, on, page_images=False, assist_page_vision=True)
    statuses = {p["id"]: p["status"]
                for p in json.loads((on / pv.PROPOSALS_JSON).read_text())["proposals"]}
    assert statuses[first] == "stale"
    assert files(on) == files(off)


def test_a_rejected_answer_makes_no_proposal_and_is_counted(tmp_path):
    class Chatty(StubProvider):
        def check(self, question, image):
            reply = super().check(question, image)
            reply["blocks"][0]["role"] = "the title of the report"
            return reply

    pdf = make_pdf(tmp_path / "report.pdf")
    summary = convert(pdf, tmp_path / "on", page_images=False, assist_page_vision=True,
                      page_vision_provider=Chatty())
    assert summary.page_vision["proposals"] == 0
    assert summary.page_vision["answers_rejected"] == 1


def test_review_lists_proposals_and_refuses_an_unknown_id(tmp_path):
    pdf = make_pdf(tmp_path / "report.pdf")
    on = tmp_path / "on"
    convert(pdf, on, page_images=False, assist_page_vision=True,
            page_vision_provider=StubProvider())
    runner = CliRunner()
    listed = runner.invoke(app, ["review", str(on)])
    assert listed.exit_code == 0 and "Findings" in listed.output and "pending" in listed.output
    bad = runner.invoke(app, ["review", str(on), "--accept", "pv-nope"])
    assert bad.exit_code != 0
    assert not (on / pr.DECISIONS_JSON).exists()


# -- review round 1: the reply text itself, and blocks apply can't reach --------------------------


@pytest.mark.parametrize("content", [
    'Here is my answer: {"blocks": [{"id": "b2", "role": "heading"}]}',
    '{"blocks": [{"id": "b2", "role": "the title", "role": "heading"}]}',
])
def test_the_ollama_reply_is_read_whole_and_strictly(content, monkeypatch):
    provider = pv.OllamaPageProvider("qwen3-vl:8b")
    monkeypatch.setattr(provider.vision, "post",
                        lambda payload: {"message": {"content": content}, "done_reason": "stop"})
    with pytest.raises(pv.ProviderError):
        provider.check(question(sample()), b"png")


def test_a_block_inside_a_box_is_offered_but_never_proposed():
    boxed = head("Notice", (72, 210, 300, 222))
    doc = sample()
    doc.root.children.append(Node(Role.BOX, page=1, bbox=(60, 200, 520, 260), children=[boxed]))
    q = question(doc)
    b = ids_by_text(q)
    answer = pv.parse_answer(q, {"blocks": [{"id": b["Notice"], "role": "label"}]})
    assert pv.proposals_for(doc, q, answer, model="stub") == []
