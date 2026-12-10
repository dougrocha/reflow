"""Fields on scanned forms (analyze.scan_fields). Nothing here calls a model or needs an OCR
engine: the scan is a small image-only PDF with an invisible text layer, the raster rules
(analyze.scan_rules) are replaced by fixed candidates, and the provider is a fake or the cache
is replayed. These test the plumbing (eligibility, the question, the checks, the cache, the cap,
provenance, rendering, the flags), not what a model says or what the rules find."""

import json
import re
from pathlib import Path

import pikepdf
from conftest import make_pdf
from pikepdf import Dictionary, Name

from reflow.providers import ASSIST_MODELS
from reflow.analyze import scan_fields as sf
from reflow.analyze.vision import Reply
from reflow.analyze import scan_rules as sr
from reflow.analyze.confidence import CODES
from reflow.convert import convert
from reflow.names import ASSIST_CACHE

Shape, Doubt = sr.Shape, sr.Doubt


def scan_pdf(path: Path, lines=None) -> Path:
    """One image-only page with an invisible text layer, as OCRmyPDF leaves it: (x, top, text)."""
    lines = lines or [(72, 100, "First name"), (72, 160, "Last name"),
                      (72, 220, "I agree to the terms")]
    pdf = pikepdf.new()
    font = pdf.make_indirect(Dictionary(Type=Name.Font, Subtype=Name.Type1,
                                        BaseFont=Name.Helvetica))
    image = pikepdf.Stream(pdf, b"\xff" * 10000, Type=Name.XObject, Subtype=Name.Image,
                           Width=100, Height=100, ColorSpace=Name.DeviceGray,
                           BitsPerComponent=8)
    page = pdf.add_blank_page(page_size=(612, 792))
    page.Resources = Dictionary(Font=Dictionary(F1=font), XObject=Dictionary(Im0=image))
    ops = "q 612 0 0 792 0 0 cm /Im0 Do Q\n"
    for x, top, text in lines:
        ops += f"BT 3 Tr /F1 12 Tf {x} {792 - top - 10} Td ({text}) Tj ET\n"
    page.Contents = pdf.make_stream(ops.encode())
    pdf.save(path, static_id=True)  # same bytes each call, so the assist cache key holds
    return path


FIRST = sr.Candidate(1, Shape.UNDERLINE, (72, 113, 300, 124))
LAST = sr.Candidate(1, Shape.UNDERLINE, (72, 173, 300, 184), doubts=frozenset({Doubt.LONG_RULE}))
AGREE = sr.Candidate(1, Shape.SQUARE, (56, 220, 68, 232), doubts=frozenset({Doubt.INK_INSIDE}))


def found(monkeypatch, *candidates):
    """The rules find `candidates` on every page they are asked about."""
    asked = []

    def detect(pdf, number, lines):
        asked.append(number)
        return [c for c in candidates if c.page == number]

    monkeypatch.setattr(sr, "detect", detect)
    monkeypatch.setattr(sr, "scrub", lambda lines, kept: list(lines))
    return asked


class FakeProvider:
    """Answers scan-field questions from `answer` (a string or a function of the question) and
    every other question with "none"; records every call. Not a model."""
    cache_id = "fake-model"

    def __init__(self, answer="field"):
        self.answer = answer
        self.calls = []
        self.images = []

    def choose(self, question, image, crop):
        self.calls.append(question)
        self.images.append(image)
        if not isinstance(question, sf.ScanFieldQuestion):
            return Reply("none")
        return Reply(self.answer(question) if callable(self.answer) else self.answer)

    def scan_calls(self):
        return [q for q in self.calls if isinstance(q, sf.ScanFieldQuestion)]


def convert_scan(tmp_path, **options):
    pdf = scan_pdf(tmp_path / "scan.pdf")
    return convert(pdf, tmp_path / "out", ocr="none", page_images=False, **options)


def document_json(tmp_path):
    return json.loads((tmp_path / "out/document.json").read_text())


def fields(doc_json):
    out = []

    def walk(node):
        if node["role"] == "field":
            out.append(node)
        for child in node.get("children", []):
            walk(child)

    walk(doc_json["root"])
    return out


def codes(node):
    return [f["code"] for f in node.get("facts", [])]


# -- options and the flags -------------------------------------------------------------------


# -- flag off: nothing runs, nothing changes ---------------------------------------------------


def test_flags_off_never_import_or_run_the_pass(tmp_path, monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("the scan-field pass must not run with the flags off")

    monkeypatch.setattr(sf, "run_pass", refuse)
    monkeypatch.setattr(sr, "detect", refuse)
    summary = convert_scan(tmp_path)
    assert summary.scan_fields == {} and "scan_fields" not in summary.seconds
    doc = document_json(tmp_path)
    assert "scan_fields" not in doc["meta"] and fields(doc) == []
    assert not any("scan-fields" in codes(p) for p in doc["pages"])
    assert "data-field-source" not in (tmp_path / "out/index.html").read_text()


def test_a_document_without_scans_reads_the_same_with_the_flag_on(tmp_path, monkeypatch):
    found(monkeypatch, FIRST)
    pdf = make_pdf(tmp_path / "text.pdf", ["text", "text"])
    convert(pdf, tmp_path / "off", ocr="none", page_images=False)
    on = convert(pdf, tmp_path / "on", ocr="none", page_images=False, scan_fields=True)
    assert on.scan_fields["pages"] == 0 and on.scan_fields["injected"] == 0
    for name in ["index.html", "chunks/0001.html", "toc.json", "review.json"]:
        read = [re.sub(rb"\?v=[0-9a-f]+", b"", (tmp_path / d / name).read_bytes())
                for d in ("off", "on")]   # the asset version hashes the document, meta included
        assert read[0] == read[1], name


# -- eligibility -------------------------------------------------------------------------------


# -- rules only --------------------------------------------------------------------------------


def test_certain_candidates_become_fields_and_are_never_asked(tmp_path, monkeypatch):
    certain = sr.Candidate(1, Shape.UNDERLINE, (72, 173, 300, 184))
    asked = found(monkeypatch, FIRST, certain, AGREE)
    provider = FakeProvider()
    summary = convert_scan(tmp_path, scan_fields=True, label_provider=provider)
    assert asked == [1] and provider.calls == []
    stats = summary.scan_fields
    assert (stats["mode"], stats["model"], stats["pages"]) == ("rules", "", 1)
    assert (stats["certain"], stats["doubtful"], stats["injected"]) == (2, 1, 2)
    assert (stats["asked"], stats["calls"], stats["skipped"]) == (0, 0, 0)

    doc = document_json(tmp_path)
    nodes = fields(doc)
    assert [n["attrs"]["kind"] for n in nodes] == ["text", "text"]   # the doubtful square is left out
    assert [n["text"] for n in nodes] == ["First name", "Last name"]
    for n in nodes:
        assert n["attrs"]["detected"] == "rules" and n["attrs"]["name"] == ""
        assert "field-assisted" not in codes(n)
    assert doc["meta"]["scan_fields"] == stats
    assert not (tmp_path / "out" / ASSIST_CACHE).exists()


def test_a_page_the_rules_fail_on_is_skipped_logged_and_reviewed_and_the_conversion_goes_on(
        tmp_path, monkeypatch, caplog):
    def broken(pdf, number, lines):
        raise ZeroDivisionError("integer modulo by zero")

    monkeypatch.setattr(sr, "detect", broken)
    with caplog.at_level("WARNING", logger="reflow.analyze.scan_fields"):
        summary = convert_scan(tmp_path, scan_fields=True)
    assert summary.scan_fields["errors"] == 1 and summary.scan_fields["pages"] == 0
    assert summary.scan_fields["injected"] == 0
    assert fields(document_json(tmp_path)) == []
    record = next(r for r in caplog.records if "page 1" in r.getMessage())
    assert record.exc_info and record.exc_info[0] is ZeroDivisionError
    page = document_json(tmp_path)["pages"][0]
    fact = next(f for f in page["facts"] if f["code"] == "scan-fields-skipped")
    assert "ZeroDivisionError" in fact["detail"]
    review = json.loads((tmp_path / "out/review.json").read_text())
    item = next(i for i in review if i["id"] == "page:1")
    assert item["severity"] == "warning" and item["label"] == CODES["scan-fields-skipped"].label


# -- the model ---------------------------------------------------------------------------------


def test_doubtful_candidates_are_asked_only_in_assist_mode(tmp_path, monkeypatch):
    found(monkeypatch, FIRST, LAST, AGREE)
    provider = FakeProvider(lambda q: "checkbox" if q.candidate.shape is Shape.SQUARE else "field")
    summary = convert_scan(tmp_path, assist_scan_fields=True, label_provider=provider)
    stats = summary.scan_fields
    assert stats["mode"] == "assist" and stats["model"] == ASSIST_MODELS["ollama"]
    assert (stats["certain"], stats["doubtful"], stats["asked"], stats["calls"]) == (1, 2, 2, 2)
    assert (stats["accepted"], stats["injected"]) == (2, 3)
    assert {q.candidate for q in provider.scan_calls()} == {LAST, AGREE}   # never the certain one

    doc = document_json(tmp_path)
    by_source = {n["attrs"]["fid"]: n["attrs"]["detected"] for n in fields(doc)}
    assert by_source == {"f1-0": "rules", "f1-1": "assist", "f1-2": "assist"}
    assisted = [n for n in fields(doc) if n["attrs"]["detected"] == "assist"]
    for n in assisted:
        fact = next(f for f in n["facts"] if f["code"] == "field-assisted")
        assert fact["source"] == "assist" and fact["data"]["model"] == ASSIST_MODELS["ollama"]
    last = next(n for n in assisted if n["attrs"]["kind"] == "text")
    fact = next(f for f in last["facts"] if f["code"] == "field-assisted")
    assert fact["data"]["shape"] == "underline" and fact["data"]["doubts"] == ["long-rule"]
    assert "field-assisted" not in codes(next(n for n in fields(doc) if n["attrs"]["fid"] == "f1-0"))
    page_fact = next(f for f in doc["pages"][0]["facts"] if f["code"] == "scan-fields")
    assert page_fact["data"] == {"fields": 3, "assisted": 2}
    cache = json.loads((tmp_path / "out" / ASSIST_CACHE).read_text())
    entries = [e for e in cache.values() if e["kind"] == "scan-field"]
    assert len(entries) == 2 and {e["answer"] for e in entries} == {"field", "checkbox"}
    assert all(e["prompt_version"] == sf.SCAN_PROMPT_VERSION and e["model"] == ASSIST_MODELS["ollama"]
               for e in entries)


def test_judge_checks_the_answer_against_the_shape_the_rules_measured():
    assert sf.judge(LAST, "field") == "accepted"
    assert sf.judge(AGREE, "checkbox") == "accepted"
    assert sf.judge(LAST, "checkbox") == "rejected"   # a checkbox on a non-square
    assert sf.judge(AGREE, "field") == "rejected"     # a text field on a square
    comb = sr.Candidate(1, Shape.COMB, (0, 0, 100, 18), cells=5)
    assert sf.judge(comb, "field") == "accepted" and sf.judge(comb, "checkbox") == "rejected"
    ring = sr.Candidate(1, Shape.CIRCLE, (56, 220, 62, 226), doubts=frozenset({Doubt.INK_INSIDE}))
    assert ring.kind == "checkbox"
    assert sf.judge(ring, "checkbox") == "accepted" and sf.judge(ring, "field") == "rejected"
    for candidate in (LAST, AGREE):
        assert sf.judge(candidate, "label") == "dropped"


# -- the cache key -----------------------------------------------------------------------------


