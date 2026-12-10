import io
import json

import pytest
from PIL import Image
from typer.testing import CliRunner

from conftest import make_pdf
from reflow.analyze import assist, enrich
from reflow.analyze.assist import Region, Transcription, draft, regions
from reflow.analyze.enrich import AltResult
from reflow.analyze.vision import (OllamaVision, ProviderError, ProviderUnavailable, Reply)
from reflow.analyze.review import queue
from reflow.cli import app
from reflow.convert import convert
from reflow.ingest.pages import ingest
from reflow.model import Document, Fact, Node, PageInfo, Role, Source
from reflow.providers import TRANSCRIPTION_MODEL
from reflow.render.site import render_html
from test_ocr import FakeRunner
from testkit import resolving


class FakeModel:
    name = "local"
    cache_id = "fake:1"
    confidence = 0.5
    workers = 1

    def __init__(self, result=Transcription("239.0 g CuSO₄\n= 1.497 mol\n\n[illegible]", True)):
        self.result = result
        self.calls = []
        self.told = []
        self.alt_calls = []

    def transcribe(self, image, media_type, told=""):
        self.calls.append((image, media_type))
        self.told.append(told)
        if isinstance(self.result, Exception):
            raise self.result
        return self.result

    def describe(self, image, media_type, context):
        self.alt_calls.append(context)
        return AltResult("photo", False, "A tree beside a house.", "", False)

    def close(self):
        pass


def png(label: str = "image", dark: int = 2000) -> bytes:
    """A crop with `dark` pixels of ink; `label` makes its bytes its own (in pixels too light to
    be ink)."""
    image = Image.new("L", (100, 100), 255)
    image.putdata([0] * dark + [255] * (10_000 - dark))
    for i, c in enumerate(label.encode()):
        image.putpixel((i, 99), 200 + c % 56)
    buf = io.BytesIO()
    image.save(buf, "PNG")
    return buf.getvalue()


def document():
    return Document(Node(Role.DOC, children=[
        Node(Role.P, page=1, text="OCR baseline"),
        Node(Role.P, page=2, text="Next page")]),
        pages=[PageInfo(1, 612, 792), PageInfo(2, 612, 792)], meta={"lang": "en"})


def test_drafts_keep_baseline_page_bbox_metadata_and_review(tmp_path):
    doc = document()
    region = Region(1, (10, 20, 400, 300), "ocr-empty")
    draft(doc, [(region, png("image"))], FakeModel(), tmp_path / "cache.json")
    drafts = [n for n in doc.root.children if n.source == Source.LLM]
    assert [n.text for n in doc.root.children] == [
        "OCR baseline", "239.0 g CuSO₄\n= 1.497 mol", "[illegible]", "Next page"]
    for node in drafts:
        assert node.page == 1 and node.bbox == (10, 20, 400, 300)
        assert node.attrs["handwritten"] is True
        assert node.attrs["provenance"] == "ai-drafted" and node.attrs["reviewed"] is False
    review = {i["id"]: i for i in queue(doc)}
    for node in drafts:
        assert review[node.id]["label"] == "AI-drafted, not reviewed"
        assert review[node.id]["bbox"] == [10, 20, 400, 300]
    render_html(doc, "Test", tmp_path, page_widths=(800,))
    html = (tmp_path / "index.html").read_text()
    assert html.count('data-provenance="ai-drafted"') == 2
    assert 'data-handwritten="true"' in html and 'data-reviewed="false"' in html
    assert "Handwritten · AI-drafted, not reviewed" in html
    assert "239.0 g CuSO₄<br>= 1.497 mol" in html
    assert Document.from_json(doc.to_json()).to_dict() == doc.to_dict()


def test_failures_preserve_ocr_and_are_reviewed_without_caching(tmp_path):
    doc = document()
    cache = tmp_path / "cache.json"
    stats = draft(doc, [(Region(1, (0, 0, 10, 10), "ocr-empty"), png("image"))],
                  FakeModel(ProviderError("out of memory")), cache)
    assert stats["failed"] == 1
    assert [n.text for n in doc.root.children] == ["OCR baseline", "Next page"]
    assert json.loads(cache.read_text()) == {}
    assert any(i["label"] == "AI transcription failed" and "out of memory" in i["text"]
               for i in queue(doc))


def test_plain_scans_use_ocr_text_first_and_handwriting_flags_crop(tmp_path):
    pdf = make_pdf(tmp_path / "pages.pdf", ["text", "scan", "empty"])
    doc = ingest(pdf)
    assert [(r.page, r.reason) for r, _ in regions(doc, pdf)] == [(2, "ocr-empty")]
    node = Node(Role.P, page=1, bbox=(100, 200, 200, 250), text="OCR flags handwriting",
                attrs={"handwritten": True})
    doc.root.children.append(node)
    selected = regions(doc, pdf)
    assert selected[0][0] == Region(1, (100, 200, 200, 250), "ocr-handwriting", True)
    assert Image.open(io.BytesIO(selected[0][1])).size == (200, 100)


def test_page_handwriting_fact_is_preserved_even_when_model_says_false(tmp_path):
    pdf = make_pdf(tmp_path / "text.pdf", ["text"])
    doc = ingest(pdf)
    doc.pages[0].facts.append(Fact("ocr-page", Source.OCR, data={"handwritten": True}))
    candidates = regions(doc, pdf)
    assert candidates[0][0].handwritten is True
    draft(doc, candidates, FakeModel(Transcription("A handwritten note", False)),
          tmp_path / "cache.json")
    assert doc.root.children[0].attrs["handwritten"] is True
    assert queue(doc)[0]["label"] == "AI-drafted, not reviewed"


def _unread_figure(page, box, handwritten):
    return Node(Role.FIGURE, page=page, bbox=box,
                attrs={"unread": True, "handwritten": handwritten,
                       "kind": "handwriting" if handwritten else "unread-text"})


def test_unread_figures_are_targets_of_their_own(tmp_path):
    pdf = make_pdf(tmp_path / "scan.pdf", ["scan+text"])
    doc = ingest(pdf)
    assert regions(doc, pdf) == []
    grey = _unread_figure(1, (100.0, 200.0, 300.0, 260.0), False)
    pen = _unread_figure(1, (100.0, 400.0, 300.0, 460.0), True)
    doc.root.children += [grey, pen]
    assert [r for r, _ in regions(doc, pdf)] == [
        Region(1, grey.bbox, "unread-figure", False, grey.id),
        Region(1, pen.bbox, "unread-figure", True, pen.id)]


def test_each_draft_sits_right_under_its_own_crop(tmp_path):
    first = _unread_figure(1, (10.0, 20.0, 200.0, 60.0), True)
    second = _unread_figure(1, (10.0, 300.0, 200.0, 340.0), False)
    doc = document()
    doc.root.children[1:1] = [first, Node(Role.P, page=1, text="Between"), second]
    draft(doc, [(Region(1, first.bbox, "unread-figure", True, first.id), png("one")),
                (Region(1, second.bbox, "unread-figure", False, second.id), png("two"))],
          FakeModel(Transcription("Sara Smith", False)), tmp_path / "cache.json")
    texts = [n.text if n.role != Role.FIGURE else n.id for n in doc.root.children]
    assert texts == ["OCR baseline", first.id, "Sara Smith", "Between", second.id, "Sara Smith",
                     "Next page"]
    drafts = [n for n in doc.root.children if n.source == Source.LLM]
    assert [d.attrs["assist_for"] for d in drafts] == [first.id, second.id]
    assert [d.attrs["handwritten"] for d in drafts] == [True, False]
    render_html(doc, "Test", tmp_path, page_widths=(800,))
    assert "Handwritten · AI-drafted, not reviewed" in (tmp_path / "index.html").read_text()


def test_existing_alt_and_decorative_figures_are_never_sent_to_model(tmp_path):
    missing = Node(Role.FIGURE, page=1, attrs={"needs": "alt"})
    tagged = Node(Role.FIGURE, page=1, attrs={"alt": "Human description", "needs": "alt"})
    decor = Node(Role.FIGURE, page=1, attrs={"decorative": True, "needs": "alt"})
    fact_only = Node(Role.FIGURE, page=1)
    fact_only.fact("alt-missing", Source.HEURISTIC)
    unflagged = Node(Role.FIGURE, page=1)
    doc = Document(Node(Role.DOC, children=[missing, tagged, decor, fact_only, unflagged]),
                   pages=[PageInfo(1, 612, 792)], meta={"lang": "en"})
    doc.ensure_unique_ids()
    image = tmp_path / "image.png"
    image.write_bytes(b"image")
    model = FakeModel()
    stats = enrich.enrich_figures(doc, {n.id: image for n in doc.root.children}, model)
    # Identical images with identical context share one model answer.
    assert len(model.alt_calls) == 1 and stats["described"] + stats["cached"] == 2
    assert tagged.attrs["alt"] == "Human description"
    assert "provenance" not in decor.attrs and "provenance" not in unflagged.attrs
    assert all(i["severity"] == "warning" for i in queue(doc) if i["id"] == fact_only.id)
    render_html(doc, "Test", tmp_path, page_widths=(800,))
    assert (tmp_path / "index.html").read_text().count('data-provenance="ai-drafted"') == 2


def test_convert_off_by_default_then_ocr_before_assist_and_cache_survives_staging(tmp_path, monkeypatch):
    model = FakeModel()
    names = []

    def factory(name, **kw):
        names.append(name)
        return model if name == "ollama" else enrich.NoneProvider()

    monkeypatch.setattr("reflow.pipeline.make_provider", factory)
    runner = FakeRunner("1234 #%&")
    monkeypatch.setattr("reflow.prepare.make_runner", lambda _: runner)
    transcribe = model.transcribe

    def after_ocr(image, media_type, told=""):
        assert runner.calls and runner.calls[-1][0] == [1]
        return transcribe(image, media_type, told)

    monkeypatch.setattr(model, "transcribe", after_ocr)
    pdf = make_pdf(tmp_path / "scan.pdf", ["scan"])
    out = tmp_path / "out"
    convert(pdf, out, page_images=False)
    assert names == ["none"] and model.calls == []
    convert(pdf, out, assist="local", page_images=False)
    doc = Document.from_json((out / "document.json").read_text())
    assert doc.meta["ai_assist"] == {"provider": "local", "drafted": 1, "cached": 0, "rejected": 0,
                                     "failed": 0, "lines": {"drafted": 0, "cached": 0,
                                                            "unchanged": 0, "rejected": 0,
                                                            "failed": 0}}
    assert doc.pages[0].facts[0].code == "ocr-page"
    assert any("1234" in (n.text or "") for n in doc.root.walk())
    assert len(model.calls) == 1
    convert(pdf, out, assist="local", page_images=False)
    assert len(model.calls) == 1
    doc = Document.from_json((out / "document.json").read_text())
    assert doc.meta["ai_assist"]["cached"] == 1
    assert any(i["label"] == "AI-drafted, not reviewed"
               for i in json.loads((out / "review.json").read_text()))


def test_cli_assist_uses_fake_model_and_reports_drafts(tmp_path, monkeypatch):
    model = FakeModel()
    monkeypatch.setattr("reflow.pipeline.make_provider", lambda name, **kw: model)
    monkeypatch.setattr("reflow.prepare.make_runner", lambda _: FakeRunner("1234 #%&"))
    pdf = make_pdf(tmp_path / "scan.pdf", ["scan"])
    out = tmp_path / "out"
    result = CliRunner().invoke(app, ["convert", str(pdf), "-o", str(out), "--assist", "local",
                                      "--jobs", "1", "--no-page-images"])
    assert result.exit_code == 0, result.output
    doc = Document.from_json((out / "document.json").read_text())
    assert doc.meta["ai_assist"]["drafted"] == 1 and len(model.calls) == 1
    assert "AI transcription (local): 1 drafted" in " ".join(result.output.split())


def test_token_limit_is_a_reviewable_failure_without_gpu(tmp_path, monkeypatch):
    class Cut:
        cache_id = "fake"

        def ask(self, *args, **kw):
            return Reply('{"text":"cut off', True)

    provider = enrich.ModelProvider("local", Cut())
    doc = document()
    stats = draft(doc, [(Region(1, (0, 0, 10, 10), "ocr-empty"), png("image"))],
                  provider, tmp_path / "cache.json")
    assert stats["rejected"] == 1   # a cut-off reading, read twice
    assert any("cut-off" in i["text"] and "token limit" in i["text"] for i in queue(doc))


class FakeOllama:
    """vision.send for one Ollama /api/chat reply; keeps what was sent, and whether it could
    connect only to this machine."""

    def __init__(self, reply):
        self.reply, self.sent, self.loopback = reply, [], []

    def __call__(self, request, timeout=None, loopback=False):
        self.sent.append(json.loads(request.data))
        self.loopback.append(loopback)
        return io.BytesIO(json.dumps(self.reply).encode())


# -- the checks on a reading of an unread crop (#343) ------------------------------------------

def test_a_reading_is_checked_against_its_crop():
    ok = "5/30/25 Austin, Texas"
    assert assist.check(ok, 2000, writing=True) == []
    # Nothing but the prompt's marker, or nothing at all, reads no writing.
    assert assist.check("[illegible]\n[illegible]", 2000, writing=True) == ["nothing"]
    assert assist.check("", 2000, writing=True) == ["nothing"]
    # ...which is a valid reading of a whole page with no text.
    assert assist.check("", 2000, writing=False) == []
    # A repetition loop: a run of words back to back, more than three times.
    assert assist.check("87/88-1 87/88-1 87/88-1 87/88-1", 2000, writing=True) == ["repeated"]
    loop = "| Allstate | 5127 Orange Ave. |\n" + "| Apple Press | Advance Design |\n" * 4
    assert assist.check(loop, 20_000, writing=True) == ["repeated"]
    assert assist.check("| 0 | 0 | 0 | 0 | 0 |", 2000, writing=True) == []   # too short to loop
    # More letters than the crop's ink can hold: 80 pixels hold at most 20.
    assert assist.check("x" * 21, 80, writing=True) == ["invented"]
    assert assist.check("x" * 20, 80, writing=True) == []


def unread_page(*kinds):
    crops = [Node(Role.FIGURE, page=1, bbox=(10.0, 20.0 + 100 * i, 200.0, 60.0 + 100 * i),
                  attrs={"unread": True, "kind": "handwriting", "handwritten": True,
                         "alt": "Handwriting, not transcribed."}) for i, _ in enumerate(kinds)]
    doc = document()
    doc.root.children[1:1] = crops
    doc.ensure_unique_ids()
    return doc, [(Region(1, c.bbox, "unread-figure", True, c.id), png(c.id)) for c in crops]


class Answers(FakeModel):
    """Answers in turn, the last one again once they run out."""

    def __init__(self, *answers):
        super().__init__()
        self.answers = list(answers)

    def transcribe(self, image, media_type, told=""):
        self.result = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        return super().transcribe(image, media_type, told)


def test_a_rejected_crop_is_read_once_more_told_why_and_a_passing_reading_goes_under_it(tmp_path):
    doc, candidates = unread_page("handwriting")
    model = Answers(Transcription("[illegible]", True), Transcription("Sara Smith", True))
    stats = draft(doc, candidates, model, tmp_path / "cache.json")
    crop, below = doc.root.children[1], doc.root.children[2]
    assert model.told == ["", "Read it again: the last answer read no text."]
    assert stats == {"drafted": 1, "cached": 0, "rejected": 0, "failed": 0}
    assert below.text == "Sara Smith" and below.attrs["assist_for"] == crop.id
    assert crop.attrs["reading"] == "drafted" and crop.attrs["alt"] == "Handwriting."
    render_html(doc, "Test", tmp_path, page_widths=(800,))
    html = (tmp_path / "index.html").read_text()
    assert "Not transcribed" not in html and "Handwritten · AI-drafted, not reviewed" in html
    # A replay reaches the same verdict from the cache, with no call.
    again, candidates = unread_page("handwriting")
    replay = Answers(Transcription("never asked", True))
    assert draft(again, candidates, replay, tmp_path / "cache.json")["cached"] == 1
    assert replay.calls == [] and again.root.children[2].text == "Sara Smith"


def test_a_page_with_unread_crops_sends_them_not_the_page_and_a_signature_only_when_asked(tmp_path):
    pdf = make_pdf(tmp_path / "scan.pdf", ["scan+text"])
    doc = ingest(pdf)
    doc.pages[0].facts.append(Fact("scan-noisy", Source.HEURISTIC, ""))
    pen = _unread_figure(1, (100.0, 400.0, 300.0, 460.0), True)
    signature = Node(Role.FIGURE, page=1, bbox=(100.0, 500.0, 300.0, 560.0),
                     attrs={"unread": True, "kind": "signature", "handwritten": True,
                            "signs": "Jane Doe"})
    doc.root.children += [pen, signature]
    assert [r for r, _ in regions(doc, pdf)] == [Region(1, pen.bbox, "unread-figure", True, pen.id)]
    assert [r for r, _ in regions(doc, pdf, signatures=True)] == [
        Region(1, pen.bbox, "unread-figure", True, pen.id),
        Region(1, signature.bbox, "signature", True, signature.id, "Jane Doe")]
    # A page whose only crop is a signature is not sent whole either.
    doc.root.children.remove(pen)
    assert regions(doc, pdf) == []
    assert [r.reason for r, _ in regions(doc, pdf, signatures=True)] == ["signature"]


# -- a signature's name (#345) -------------------------------------------------------------------

# Words a form prints on or under a signature line that name no one (the verifier's list).
ROLES = ["President", "Secretary", "Date", "Signature", "Print Name", "Applicant", "Witness",
         "Title", "Owner", "Name", "Applicant Signature", "Signature Date", "Owner Title",
         "Witness Signature", "Speaker of the House", "President of the Senate", "Chief Executive",
    "Chief Executive Officer", "Chief Financial Officer", "Please sign below", "Please Below",
    "Authorized Representative", "Full Legal Name", "Sign Here", "Board Member"]
# A model's way of saying it read no name.
NON_ANSWERS = ["Unknown", "No signature", "Not legible", "Cannot read", "Can't read", "Unreadable",
               "[illegible]", "illegible", "Sara [illegible]", "None", "N/A", "No name", "Unclear"]


def test_a_signature_is_named_only_when_its_printed_line_has_the_name_in_a_name_field():
    assert assist.signer("Sara Dieinger", "Name: Sara Dieringer") == "Sara Dieringer"  # as printed
    assert assist.signer("Angela  Elliott\n", "Print Name: Angela Elliott") == "Angela Elliott"
    assert assist.signer("angela elliott", "Printed Name Angela Elliott") == "Angela Elliott"
    assert assist.signer("J. Smith", "By: John Smith, Treasurer") == "J. Smith"
    assert assist.signer("Jane Doe", "Name of Applicant: Jane Doe") == "Jane Doe"
    # Printed words with no name field could be a role as well as a name: no name.
    for printed in ("Angela Elliott", "Angela Elliott, Secretary", "Managing Attorney",
                    "Human Resources"):
        assert assist.signer(printed, printed) is None, printed
    # The name is the field's own value: a blank field names no one, whatever follows it.
    for printed in ("Name: ______ Title: Managing Attorney", "Name: Title: Managing Attorney",
                    "Name ______ Managing Attorney", "Print Name: (please print) Managing Attorney"):
        assert assist.signer("Managing Attorney", printed) is None, printed
    # No printed name: "Signature" alone, however the model reads it. These are the verifier's
    # confident readings of real crops: another signer's label (0.907) and a misreading (0.82).
    for reading in ("Angela Elliott", "King", "Sara Dienger", "Phil King"):
        assert assist.signer(reading) is None and assist.signer(reading, "President") is None
    assert assist.signer("Jane Roe", "Jane Doe") is None
    assert assist.signer("Tan Parker", "Phil King") is None


def test_a_role_or_form_word_is_never_a_name():
    for role in ROLES:
        assert assist.signer(role, role) is None, role
        assert assist.signer(role, f"{role} Jane Doe") is None, role
        assert assist.signer(role, f"Name: {role}") is None, role
    assert assist.signer("Chief Executive", "Chief Executive Officer") is None
    assert assist.signer("Please Below", "Please sign below") is None
    # A name with a role in it is not a name either.
    assert assist.signer("Jane President", "Name: Jane Doe, President") is None
    assert assist.signer("Mr. Doe", "Name: Mr. John Doe") is None


def test_a_first_name_alone_is_never_a_name():
    assert assist.signer("John", "Name: John Smith") is None
    assert assist.signer("Smith", "Name: John Smith") is None
    assert assist.signer("John John", "Name: John Smith") is None   # one printed word, one word
    assert assist.signer("John", "Name: John") is None
    assert assist.signer("J. S.", "Name: John Smith") is None


def test_a_non_answer_is_never_a_name():
    for answer in NON_ANSWERS:
        assert assist.signer(answer, answer) is None, answer
        assert assist.signer(answer, f"{answer} Jane Doe") is None, answer
    for answer in ["", "UtaScore 40", "B o frrr r", "Signed by: Sara", "A B C D E",
                   "Phil\nKing\nKing\nKing\nKing"]:
        assert assist.signer(answer, answer) is None, answer


class Namer(FakeModel):
    """A local model that reads signatures: each answer in turn."""

    def __init__(self, *answers):
        super().__init__()
        self.answers, self.named = list(answers), []

    def read_signature(self, image, media_type):
        self.named.append(image)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def signature_page(*signs):
    crops = [Node(Role.FIGURE, page=1, bbox=(10.0, 20.0 + 100 * i, 200.0, 60.0 + 100 * i),
                  attrs={"unread": True, "kind": "signature", "handwritten": True,
                         "alt": "Signature."}) for i, _ in enumerate(signs)]
    doc = document()
    doc.root.children[1:1] = crops
    doc.ensure_unique_ids()
    return doc, [(Region(1, c.bbox, "signature", True, c.id, s), png(c.id))
                 for c, s in zip(crops, signs, strict=True)]


def test_a_signature_named_by_the_model_has_its_name_drafted_under_it(tmp_path):
    doc, candidates = signature_page("Print Name: Angela Elliott", "Secretary")
    model = Namer("Angela Elliott", "Phil Rina")
    stats = draft(doc, candidates, model, tmp_path / "cache.json")
    assert stats == {"drafted": 1, "cached": 0, "rejected": 1, "failed": 0}
    assert model.calls == []           # a signature is asked for its name, never transcribed
    named, below, unnamed = doc.root.children[1:4]
    assert below.text == "Angela Elliott" and below.attrs["assist_for"] == named.id
    assert below.attrs["provenance"] == "ai-drafted" and below.attrs["handwritten"] is True
    assert [named.attrs["reading"], unnamed.attrs["reading"]] == ["drafted", "rejected"]
    assert unnamed.attrs["why"][-1] == "reading: rejected ('Phil Rina', no printed name like it)"
    assert [n.attrs["alt"] for n in (named, unnamed)] == ["Signature.", "Signature."]
    assert any(i["id"] == below.id and i["label"] == "AI-drafted, not reviewed" for i in queue(doc))
    render_html(doc, "Test", tmp_path, page_widths=(800,))
    html = (tmp_path / "index.html").read_text()
    assert "Not transcribed" not in html and html.count('aria-label="Signature."') == 2
    assert "Handwritten · AI-drafted, not reviewed" in html and "Phil Rina" not in html
    # A replay names it from the cache, with no call.
    again, candidates = signature_page("Print Name: Angela Elliott", "Secretary")
    replay = Namer()
    assert draft(again, candidates, replay, tmp_path / "cache.json")["cached"] == 1
    assert replay.named == [] and again.root.children[2].text == "Angela Elliott"


def test_ollama_reads_a_signature_only_on_this_machine(monkeypatch):
    fake = FakeOllama({"message": {"content": "Angela Elliott\n"}, "done_reason": "stop"})
    monkeypatch.setattr("reflow.analyze.vision.send", fake)
    monkeypatch.delenv("OLLAMA_HOST", raising=False)
    resolving(monkeypatch, {"localhost": ["127.0.0.1", "::1"], "10.0.0.5": ["10.0.0.5"],
                            "127.a.8.8.8.8.nip.io": ["8.8.8.8"]})
    assert assist.OllamaTranscriber(TRANSCRIPTION_MODEL).read_signature(b"png", "image/png") == (
        "Angela Elliott")
    sent = fake.sent[0]
    assert sent["messages"][0]["content"] == assist.SIGNATURE_PROMPT and "format" not in sent
    assert "logprobs" not in sent and sent["options"]["temperature"] == 0
    assert fake.loopback == [True]
    # Asked directly, past assist.names_signatures, a server elsewhere still gets no signature.
    for host in ("http://10.0.0.5:11434", "127.a.8.8.8.8.nip.io:11434"):
        for transcriber in (assist.OllamaTranscriber(TRANSCRIPTION_MODEL, host=host),
                            enrich.ModelProvider("ollama", OllamaVision(TRANSCRIPTION_MODEL, host=host))):
            with pytest.raises(ProviderUnavailable, match="this machine"):
                transcriber.read_signature(b"png", "image/png")
    assert len(fake.sent) == 1


# -- a reading that holds math (#346) ---------------------------------------------------------

def test_a_drafted_formula_is_math_under_its_crop_with_the_reading_still_there_to_check(tmp_path):
    doc, candidates = unread_page("handwriting", "handwriting")
    model = Answers(Transcription(r"$T_f = -7.48^\circ\mathrm{C}$", True),
                    Transcription(r"$\begin{x}$ 1.39 and $\frac{1}{2}$", True))
    draft(doc, candidates, model, tmp_path / "cache.json")
    drafts = [n for n in doc.root.walk() if n.source == Source.LLM]
    assert [n.text for n in drafts] == [r"$T_f = -7.48^\circ\mathrm{C}$",
                                        r"$\begin{x}$ 1.39 and $\frac{1}{2}$"]
    render_html(doc, "Test", tmp_path, page_widths=(800,))
    html = (tmp_path / "index.html").read_text()
    assert ("<math><msub><mi>T</mi><mi>f</mi></msub><mo>=</mo><mo>-</mo>"
            "<msup><mn>7.48</mn><mo>°</mo></msup><mi mathvariant=\"normal\">C</mi></math>") in html
    # Still a draft: its badge, its crop and its provenance stay. A formula that does not read
    # keeps the text the model wrote, escaped.
    assert html.count('data-provenance="ai-drafted"') == 2
    assert html.count("Handwritten · AI-drafted, not reviewed") == 2
    assert r"$\begin{x}$ 1.39 and <math><mfrac>" in html
    assert "Not transcribed" not in html
    assert Document.from_json(doc.to_json()).to_dict() == doc.to_dict()


def test_a_readings_math_is_not_markup_whatever_the_model_wrote(tmp_path):
    doc, candidates = unread_page("handwriting")
    model = Answers(Transcription(r"$\text{<img src=x onerror=alert(1)>}$ <script>x</script> $y$", True))
    draft(doc, candidates, model, tmp_path / "cache.json")
    render_html(doc, "Test", tmp_path, page_widths=(800,))
    html = (tmp_path / "index.html").read_text()
    assert "<img src=x" not in html and "<script>x" not in html
    assert "<mtext>&lt;img src=x onerror=alert(1)&gt;</mtext>" in html

