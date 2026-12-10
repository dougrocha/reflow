"""Page vision: a local vision model's answers become proposals, and only a reviewer's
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
from reflow.analyze.decisions import Verdict
from reflow.cli import app
from reflow.convert import convert
from reflow.model import Document, Role
from reflow.names import ASSIST_CACHE, PROPOSAL_DECISIONS_JSON, PROPOSALS_JSON, WORKING_PDF


def question(doc):
    return pv.question_for(doc, doc.pages[0])


CALM = {c.value: False for c in pv.Complexity}   # no complexity flag


def reply(blocks, *flags):
    """A well-formed answer: these block words, and `flags` the page's complexity."""
    return {"blocks": blocks, "complexity": {**CALM, **{f: True for f in flags}}}


# -- the answer is parsed once, and anything outside the closed vocabulary rejects it ------------


# -- answers become proposals; the document is left alone ----------------------------------------


# -- only a reviewer's accept makes an applicable proposal ---------------------------------------


# -- the decisions file is parsed at its boundary too ---------------------------------------------


def test_decisions_round_trip_and_reject_anything_else(tmp_path):
    path = tmp_path / "d.json"
    decided = pr.Decisions({pr.ProposalId("pv-1"): pr.Decided(Verdict.ACCEPT,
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


# -- the pass end to end, with a stub model ------------------------------------------------------


class StubProvider:
    """Calls every heading a label and every paragraph a heading. Not a model."""
    cache_id = "stub-vision"

    def __init__(self):
        self.calls = 0

    def check(self, question, image):
        self.calls += 1
        assert image.startswith(b"\x89PNG")
        return reply([{"id": b.id, "role": "label" if b.role == "heading" else "heading"}
                      for b in question.blocks])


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


IGNORED = {WORKING_PDF, ASSIST_CACHE, PROPOSALS_JSON, PROPOSAL_DECISIONS_JSON}


VISION_FACTS = {"vision-block", "vision-complexity", "vision-dense-tables"}


def _strip(value):
    """`value` without the facts the pass records for review, and without their codes'
    labels (a layout page lists the label of each code it uses). A page leaves out an empty
    list of facts, so one emptied here goes too."""
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            if k == "facts" and isinstance(v, list):
                v = [_strip(f) for f in v if f.get("code") not in VISION_FACTS]
                if v:
                    out[k] = v
            elif k not in VISION_FACTS:
                out[k] = _strip(v)
        return out
    if isinstance(value, list):
        return [_strip(v) for v in value]
    return value


def files(out: Path, version: str | None = None) -> dict[str, object]:
    """Every output file, the page-vision facts left out: the bytes, with this output's version
    stamp read as `version` (the stamp is a digest of the outputs, the facts included), and a
    JSON file parsed. With the facts gone, nothing of the pass may be left."""
    own = json.loads((out / "manifest.json").read_text())["v"]
    out_files: dict[str, object] = {}
    for p in sorted(out.rglob("*")):
        name = p.relative_to(out).as_posix()
        if not p.is_file() or p.relative_to(out).parts[0] in IGNORED:
            continue
        body = p.read_bytes()
        if version:
            body = body.replace(own.encode(), version.encode())
        out_files[name] = _strip(json.loads(body)) if name.endswith(".json") else body
    return out_files


def version(out: Path) -> str:
    return json.loads((out / "manifest.json").read_text())["v"]


def test_unreviewed_or_rejected_proposals_leave_the_output_byte_identical(tmp_path):
    """Done when: a rejected or unreviewed proposal leaves the output identical to a run
    without the pass, apart from the facts the pass records for review, which change no
    role, text or order; an accepted one is applied after the text check."""
    pdf = make_pdf(tmp_path / "report.pdf")
    off = tmp_path / "off"
    convert(pdf, off, page_images=False)
    baseline = files(off)

    on = tmp_path / "on"
    stub = StubProvider()
    summary = convert(pdf, on, page_images=False, assist_page_vision=True,
                      page_vision_provider=stub)
    assert stub.calls == 1
    record = json.loads((on / PROPOSALS_JSON).read_text())
    assert summary.page_vision["proposals"] == len(record["proposals"]) > 0
    assert {p["status"] for p in record["proposals"]} == {"pending"}
    assert files(on, version(off)) == baseline                      # unreviewed

    runner = CliRunner()
    ids = [p["id"] for p in record["proposals"]]
    result = runner.invoke(app, ["review", str(on), *sum((["--reject", i] for i in ids), [])])
    assert result.exit_code == 0, result.output
    convert(pdf, on, page_images=False, assist_page_vision=True)   # replayed from the cache
    assert {p["status"] for p in json.loads((on / PROPOSALS_JSON).read_text())["proposals"]} \
        == {"rejected"}
    assert files(on, version(off)) == baseline                      # rejected

    demote = next(p for p in record["proposals"] if p["change"] == "demote-heading"
                  and p["text"] == "Findings")
    result = runner.invoke(app, ["review", str(on), "--accept", demote["id"]])
    assert result.exit_code == 0, result.output
    convert(pdf, on, page_images=False, assist_page_vision=True)
    statuses = {p["id"]: p["status"]
                for p in json.loads((on / PROPOSALS_JSON).read_text())["proposals"]}
    assert statuses[demote["id"]] == "applied"
    doc = Document.from_json((on / "document.json").read_text())
    node = next(n for n in doc.root.walk() if n.text == "Findings")
    assert node.role == Role.P
    assert pr.text_digest(doc) == pr.text_digest(Document.from_json(
        (off / "document.json").read_text()))
    assert files(on, version(off)) != baseline


def test_an_accept_given_on_other_text_is_not_applied(tmp_path):
    pdf = make_pdf(tmp_path / "report.pdf")
    off, on = tmp_path / "off", tmp_path / "on"
    convert(pdf, off, page_images=False)
    convert(pdf, on, page_images=False, assist_page_vision=True,
            page_vision_provider=StubProvider())
    record = json.loads((on / PROPOSALS_JSON).read_text())
    first = record["proposals"][0]["id"]
    pr.save_decisions(on / PROPOSAL_DECISIONS_JSON, pr.Decisions(
        {pr.ProposalId(first): pr.Decided(Verdict.ACCEPT, pr.TextDigest("0" * 64))}))
    convert(pdf, on, page_images=False, assist_page_vision=True)
    statuses = {p["id"]: p["status"]
                for p in json.loads((on / PROPOSALS_JSON).read_text())["proposals"]}
    assert statuses[first] == "stale"
    assert files(on, version(off)) == files(off)


# -- the reply text itself, and blocks apply can't reach --------------------------


# -- complexity flags as one review item per page; block readings for the inspector only ----


# -- an unread crop, when the model calls OCR text junk and a rule already doubts it -------


SCRAWL = "xq Zr kk w"


