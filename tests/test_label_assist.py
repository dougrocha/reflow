"""Opt-in label assist (analyze.label_assist). Nothing here calls the network: the provider is a
fake that answers from a script, or the cache is replayed. These test the plumbing (trigger,
contract, geometry check, cache, cap, provenance), not what any model answers."""

import json
from pathlib import Path

import pytest

from reflow.providers import ASSIST_MODELS
from reflow import providers
from reflow.analyze import label_assist as la
from reflow.analyze import vision
from reflow.analyze.confidence import CODES
from reflow.analyze.review import queue
from reflow.analyze.vision import ProviderError, ProviderUnavailable
from reflow.convert import convert
from reflow.model import Document, Fact, Node, PageInfo, Role, Source
from reflow.render.site import render_html
from reflow.run import Options
from reflow.names import ASSIST_CACHE

SAMPLES = Path(__file__).parent.parent / "samples"


def field(box=(100, 200, 200, 214), page=1, **attrs):
    node = Node(Role.FIELD, page=page, bbox=box,
                attrs={"kind": "text", "fid": "f1-1", "name": "f1", "label": "none", **attrs})
    node.fact("label-missing", Source.HEURISTIC, "no tooltip, printed label or cell header")
    return node


def para(text, box, page=1):
    return Node(Role.P, page=page, bbox=box, text=text)


def document(*nodes):
    return Document(Node(Role.DOC, children=list(nodes)), pages=[PageInfo(1, 612, 792)],
                    meta={"sha256": "abc"})


class FakeProvider:
    """Answers from a function of the question; records every call. Not a model."""
    cache_id = "fake-model"

    def __init__(self, answer):
        self.answer = answer
        self.calls = []

    def choose(self, question, image, crop):
        self.calls.append((question, image, crop))
        return self.answer(question) if callable(self.answer) else self.answer


def png(question):
    return b"png", question.crop_box((612, 792))


def run(doc, provider, tmp_path, **kw):
    return la.assist(doc, provider, tmp_path / "cache.json", image_for=png, **kw)


def test_codes_and_source_are_registered():
    assert Source.ASSIST.value == "assist"
    assert CODES["label-assisted"].severity == "warning"
    assert Options().assist_labels is False


def test_an_unnamed_field_takes_the_chosen_caption_and_records_who_chose(tmp_path):
    f = field()
    doc = document(para("First name", (100, 180, 160, 192)), para("Notes", (400, 500, 440, 512)), f)
    provider = FakeProvider("c1")
    stats = run(doc, provider, tmp_path)
    assert stats["accepted"] == 1 and stats["calls"] == 1
    assert f.attrs["aria"] == "First name" and f.attrs["label"] == "assist"
    assert [x.code for x in f.facts] == ["label-assisted"]
    fact = f.facts[0]
    assert fact.source == Source.ASSIST and fact.data["model"] == "fake-model"
    assert fact.data["candidate"] == doc.root.children[0].id
    question, image, crop = provider.calls[0]
    assert [c.text for c in question.candidates] == ["First name"]   # the far one is not offered
    assert image == b"png" and crop[0] < 100 <= 100 < crop[2]


def test_the_assisted_answer_is_a_review_warning_and_is_marked_in_the_html(tmp_path):
    f = field()
    doc = document(para("First name", (100, 180, 160, 192)), f)
    run(doc, FakeProvider("c1"), tmp_path)
    items = queue(doc)
    item = next(i for i in items if i["id"] == f.id)
    assert item["severity"] == "warning" and item["warn"] == "label-assisted"
    render_html(doc, "Test", tmp_path, page_widths=(800,))
    html = "".join(p.read_text() for p in tmp_path.rglob("*.html"))
    assert 'aria-label="First name"' in html and 'data-label-source="assist"' in html


def test_none_leaves_the_field_as_the_rules_had_it(tmp_path):
    f = field()
    doc = document(para("First name", (100, 180, 160, 192)), f)
    stats = run(doc, FakeProvider("none"), tmp_path)
    assert stats["none"] == 1 and stats["accepted"] == 0
    assert "aria" not in f.attrs and f.attrs["label"] == "none"
    assert [x.code for x in f.facts] == ["label-missing"]


def test_an_id_the_model_was_not_offered_is_a_failure_not_a_label(tmp_path):
    f = field()
    doc = document(para("First name", (100, 180, 160, 192)), f)
    stats = run(doc, FakeProvider("c9"), tmp_path)
    assert stats["failed"] == 1 and "aria" not in f.attrs
    assert not (tmp_path / "cache.json").exists() or "c9" not in (tmp_path / "cache.json").read_text()


def test_an_answer_the_geometry_contradicts_is_rejected(tmp_path):
    f = field()
    # 80 points right of the field: close enough to be offered, too far to be its caption.
    doc = document(para("Far caption", (280, 200, 340, 212)), f)
    stats = run(doc, FakeProvider("c1"), tmp_path)
    assert stats["rejected"] == 1 and stats["accepted"] == 0
    assert "aria" not in f.attrs and f.facts[0].code == "label-missing"


def test_a_field_with_a_tooltip_or_a_printed_label_is_never_asked(tmp_path):
    named = Node(Role.FIELD, page=1, bbox=(100, 200, 200, 214),
                 attrs={"kind": "text", "label": "tooltip", "aria": "Name"})
    printed = Node(Role.FIELD, page=1, bbox=(100, 300, 200, 314), text="City",
                   attrs={"kind": "text", "label": "printed"})
    doc = document(para("Name", (100, 180, 160, 192)), named, printed)
    provider = FakeProvider("c1")
    assert run(doc, provider, tmp_path)["asked"] == 0 and not provider.calls


def test_a_guessed_name_is_asked_only_with_a_real_choice_and_may_be_kept(tmp_path):
    guessed = Node(Role.FIELD, page=1, bbox=(100, 200, 200, 214),
                   attrs={"kind": "text", "label": "printed-nearby", "aria": "Social security number"})
    lone = document(para("Employer number", (100, 180, 160, 192)), guessed)
    # The guess is offered as a candidate too, so one neighbour is already a choice of two.
    q = la.questions(lone)
    assert [c.text for c in q[0].candidates] == ["Employer number", "Social security number"]
    stats = run(lone, FakeProvider("c2"), tmp_path)
    assert stats["confirmed"] == 1 and guessed.attrs["label"] == "printed-nearby"
    assert not any(f.code == "label-assisted" for f in guessed.facts)
    # With nothing nearby to choose from, there is no question at all.
    empty = Node(Role.FIELD, page=1, bbox=(100, 200, 200, 214),
                 attrs={"kind": "text", "label": "cell-header", "aria": "Header"})
    assert la.questions(document(empty)) == []


def test_answers_are_cached_by_pdf_page_question_model_and_prompt_version(tmp_path, monkeypatch):
    def build():
        f = field()
        return document(para("First name", (100, 180, 160, 192)), f), f

    doc, _ = build()
    provider = FakeProvider("c1")
    run(doc, provider, tmp_path)
    assert len(provider.calls) == 1
    # Replay: no provider at all, same answer applied.
    again, f2 = build()
    stats = run(again, None, tmp_path, model="fake-model")
    assert stats["cached"] == 1 and stats["calls"] == 0 and f2.attrs["aria"] == "First name"
    # Another model, another PDF, another question text or another prompt version is a miss.
    other, f3 = build()
    assert run(other, None, tmp_path, model="other-model")["skipped"] == 1
    assert "aria" not in f3.attrs
    changed, f4 = build()
    changed.meta["sha256"] = "different"
    assert run(changed, None, tmp_path, model="fake-model")["skipped"] == 1
    moved, _ = build()
    moved.root.children[0].set_text("Given name")
    assert run(moved, None, tmp_path, model="fake-model")["skipped"] == 1
    q = la.questions(build()[0])[0]
    keys = {la.cache_key("abc", q, "m"), la.cache_key("abc", q, "n")}
    monkeypatch.setattr(la, "PROMPT_VERSION", la.PROMPT_VERSION + 1)
    keys.add(la.cache_key("abc", q, "m"))
    assert len(keys) == 3
    monkeypatch.undo()
    stored = json.loads((tmp_path / "cache.json").read_text())
    assert next(iter(stored.values()))["prompt_version"] == la.PROMPT_VERSION


def test_calls_per_document_are_capped_and_the_rest_left_to_the_rules(tmp_path):
    fields = [field(box=(100, 200 + 100 * i, 200, 214 + 100 * i), name=f"f{i}") for i in range(3)]
    doc = document(*[para(f"Caption {i}", (100, 180 + 100 * i, 160, 192 + 100 * i))
                     for i in range(3)], *fields)
    provider = FakeProvider("c1")
    stats = run(doc, provider, tmp_path, max_calls=2)
    assert stats["calls"] == 2 and stats["skipped"] == 1 and len(provider.calls) == 2
    assert [("aria" in f.attrs) for f in fields] == [True, True, False]
    assert run(doc, FakeProvider("c1"), tmp_path, max_calls=0)["calls"] == 0


def test_an_unavailable_provider_stops_but_keeps_answers_already_paid_for(tmp_path):
    fields = [field(box=(100, 200 + 100 * i, 200, 214 + 100 * i), name=f"f{i}") for i in range(2)]
    doc = document(*[para(f"Caption {i}", (100, 180 + 100 * i, 160, 192 + 100 * i))
                     for i in range(2)], *fields)

    def answer(question):
        if question.page and len(provider.calls) > 1:
            raise ProviderUnavailable("no key")
        return "c1"

    provider = FakeProvider(answer)
    with pytest.raises(ProviderUnavailable):
        run(doc, provider, tmp_path)
    assert len(json.loads((tmp_path / "cache.json").read_text())) == 1


def test_the_structured_reply_must_name_an_offered_id():
    q = la.questions(document(para("A", (100, 180, 160, 192)), field()))[0]
    assert q.schema()["properties"]["candidate"]["enum"] == ["c1", "none"]
    assert la.parse_answer('{"candidate": "c1"}', q) == "c1"
    assert la.parse_answer('{"candidate": "none"}', q) == "none"
    for bad in ("A", '{"candidate": "A"}', '{"candidate": "c2"}', '{"label": "c1"}', "[]"):
        with pytest.raises(ProviderError):
            la.parse_answer(bad, q)


def test_the_request_text_is_exactly_the_documented_fields():
    f = field(tooltip="Applicant", name="topmost.name")
    q = la.questions(document(para("Name", (100, 180, 160, 192)), f))[0]
    sent = json.loads(q.prompt((88, 168, 212, 226)))
    assert set(sent) == {"control", "image", "candidates"}
    assert set(sent["control"]) == {"kind", "pdf_name", "pdf_tooltip", "box"}
    assert set(sent["candidates"][0]) == {"id", "text", "box"}
    assert sent["control"]["pdf_name"] == "topmost.name"


def test_the_anthropic_provider_needs_the_sdk_only_when_it_asks():
    provider = la.AnthropicLabelProvider()   # constructing it imports nothing
    try:
        import anthropic  # noqa: F401
    except ImportError:
        q = la.questions(document(para("A", (100, 180, 160, 192)), field()))[0]
        with pytest.raises(ProviderUnavailable, match="anthropic package"):
            provider.choose(q, b"png", (0, 0, 1, 1))
    assert provider.cache_id == ASSIST_MODELS["anthropic"] == "claude-haiku-5-5"


def test_options_reject_a_negative_cap():
    with pytest.raises(ValueError):
        Options(assist_labels_max_calls=-1)


@pytest.mark.skipif(not (SAMPLES / "fw9.pdf").exists(), reason="sample missing")
def test_convert_is_off_by_default_and_replays_from_the_cache_when_on(tmp_path, monkeypatch):
    pdf = SAMPLES / "fw9.pdf"
    off = convert(pdf, tmp_path / "off", page_images=False)
    assert off.label_assist == {} and "label_assist" not in off.seconds
    assert "label-assisted" not in off.facts
    assert "label_assist" not in json.loads((tmp_path / "off/document.json").read_text())["meta"]

    provider = FakeProvider("c1")
    first = convert(pdf, tmp_path / "on", page_images=False, assist_labels=True,
                    label_provider=provider)
    assert first.label_assist["calls"] == len(provider.calls) > 0
    assert first.label_assist["model"] == ASSIST_MODELS["ollama"]
    saved = json.loads((tmp_path / "on" / ASSIST_CACHE).read_text())
    assert len(saved) == first.label_assist["calls"]

    # Second run, same output directory: the carried cache answers; no provider may be built.
    def refuse(*a, **k):
        raise AssertionError("the network provider must not be created or asked")

    monkeypatch.setattr(la.AnthropicLabelProvider, "choose", refuse)
    monkeypatch.setattr(la.AnthropicLabelProvider, "choose", refuse)
    second = convert(pdf, tmp_path / "on", page_images=False, assist_labels=True)
    assert second.label_assist["calls"] == 0
    assert second.label_assist["cached"] == first.label_assist["calls"]
    assert second.facts == first.facts


def test_facts_roundtrip_with_the_assist_source():
    fact = Fact("label-assisted", Source.ASSIST, "d", {"model": "m"})
    assert Fact.from_dict(fact.to_dict()) == fact


def test_ollama_is_the_default_provider_and_anthropic_the_only_other():
    assert Options().assist_provider == providers.DEFAULT_ASSIST_PROVIDER == "ollama"
    assert Options().assist_model is None and Options().assist_model_id == ASSIST_MODELS["ollama"]
    assert Options(assist_provider="anthropic").assist_model_id == "claude-haiku-5-5"
    assert Options(assist_model="m").assist_model_id == "m"
    provider = la.make_provider("anthropic", "some-model")
    assert isinstance(provider, la.AnthropicLabelProvider) and provider.cache_id == "some-model"
    assert isinstance(la.make_provider("ollama"), la.OllamaLabelProvider)
    with pytest.raises(ValueError):
        la.make_provider("claude-cli")
    with pytest.raises(ValueError):
        Options(assist_provider="claude-cli")
    assert not hasattr(Options(), "assist_labels_provider")
    with pytest.raises(ValueError):
        Options(assist_model=" ")


class FakeHttp:
    """Stands in for urllib.request.urlopen: records the request, returns or raises."""

    def __init__(self, reply=None, error=None):
        self.reply, self.error, self.requests = reply, error, []

    def __call__(self, request, timeout=None):
        import io
        self.requests.append((request, timeout))
        if self.error:
            raise self.error
        return io.BytesIO(json.dumps(self.reply).encode())


def ollama_question():
    return la.questions(document(para("A", (100, 180, 160, 192)), field()))[0]


def test_the_ollama_request_carries_the_image_the_schema_and_a_fixed_seed(monkeypatch):
    fake = FakeHttp({"message": {"content": '{"candidate": "c1"}'}})
    monkeypatch.setattr("urllib.request.urlopen", fake)
    monkeypatch.setenv("OLLAMA_HOST", "box:9999")
    q = ollama_question()
    assert la.OllamaLabelProvider("m").choose(q, b"PNG", (0, 0, 1, 1)) == "c1"
    request, _ = fake.requests[0]
    sent = json.loads(request.data)
    assert request.full_url == "http://box:9999/api/chat"
    assert sent["model"] == "m" and sent["stream"] is False and sent["format"] == q.schema()
    assert sent["options"] == {"temperature": 0, "seed": 0}
    import base64
    assert sent["messages"][1]["images"] == [base64.b64encode(b"PNG").decode()]


def test_ollama_default_host(monkeypatch):
    monkeypatch.delenv("OLLAMA_HOST", raising=False)
    assert la.OllamaLabelProvider().url() == "http://localhost:11434/api/chat"
    assert la.OllamaLabelProvider(host="http://h:1/").url() == "http://h:1/api/chat"


def test_ollama_replies_outside_the_enum_are_failed_questions(monkeypatch):
    q = ollama_question()
    for content in ('{"candidate": "c9"}', "free text", '{"other": 1}', ""):
        monkeypatch.setattr("urllib.request.urlopen", FakeHttp({"message": {"content": content}}))
        with pytest.raises(ProviderError):
            la.OllamaLabelProvider("m").choose(q, b"png", (0, 0, 1, 1))


def test_ollama_down_or_model_missing_is_unavailable(monkeypatch):
    import io
    import urllib.error
    q = ollama_question()
    monkeypatch.setattr("urllib.request.urlopen",
                        FakeHttp(error=urllib.error.URLError(ConnectionRefusedError())))
    with pytest.raises(ProviderUnavailable, match="ollama serve"):
        la.OllamaLabelProvider("m").choose(q, b"png", (0, 0, 1, 1))
    missing = urllib.error.HTTPError("u", 404, "nf", {}, io.BytesIO(b'{"error":"model \'m\' not found"}'))
    monkeypatch.setattr("urllib.request.urlopen", FakeHttp(error=missing))
    with pytest.raises(ProviderUnavailable, match="ollama pull m"):
        la.OllamaLabelProvider("m").choose(q, b"png", (0, 0, 1, 1))
    monkeypatch.setattr("urllib.request.urlopen", FakeHttp(error=TimeoutError()))
    with pytest.raises(ProviderError):
        la.OllamaLabelProvider("m").choose(q, b"png", (0, 0, 1, 1))


def test_the_anthropic_provider_without_a_key_is_unavailable(monkeypatch):
    pytest.importorskip("anthropic")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    q = la.questions(document(para("A", (100, 180, 160, 192)), field()))[0]
    with pytest.raises(ProviderUnavailable, match="ANTHROPIC_API_KEY"):
        la.AnthropicLabelProvider().choose(q, b"png", (0, 0, 1, 1))


# -- the wrapped-caption trigger -------------------------------------------------------------


def printed(text, kind="text", **attrs):
    return Node(Role.FIELD, page=1, bbox=(100, 200, 200, 214), text=text,
                attrs={"kind": kind, "name": "f", "label": "printed", **attrs})


def test_a_printed_label_that_is_the_tail_of_a_wrapped_caption_is_asked_about():
    assert la.is_fragment(printed("code (if any)"))
    assert la.is_fragment(printed("entity’s name on line 2.)"))
    assert not la.is_fragment(printed("Social security number"))
    assert not la.is_fragment(printed("Name (as shown)"))
    assert not la.is_fragment(printed("yes", kind="checkbox"))
    assert not la.is_fragment(printed("code (if any)", aria="Exemption code"))
    assert not la.is_fragment(printed("code (if any)", label="tooltip"))
    assert not la.is_fragment(printed("a Qualified tips. If your total income is less than $150,000"))
    assert la.is_fragment(printed("a person who is a spouse"))


def test_a_fragment_label_is_offered_back_as_the_rules_guess_and_can_be_replaced(tmp_path):
    f = printed("code (if any)")
    doc = document(para("Exemption code", (100, 170, 190, 182)),
                   para("Other caption", (100, 150, 190, 162)), f)
    q = la.questions(doc)[0]
    assert [c.text for c in q.candidates][-1] == "code (if any)"
    stats = run(doc, FakeProvider("c1"), tmp_path)
    assert stats["accepted"] == 1 and f.attrs["aria"] == "Exemption code"
    kept = document(para("Exemption code", (100, 170, 190, 182)),
                    para("Other caption", (100, 150, 190, 162)), printed("code (if any)"))
    stats = la.assist(kept, FakeProvider("c3"), tmp_path / "other.json", image_for=png)
    assert stats["confirmed"] == 1


def test_a_long_caption_is_offered_whole_but_sent_clipped_with_exact_ids(tmp_path):
    long = ("Name of entity/individual. For a sole proprietor or disregarded entity, enter the "
            "owner's name on line 1, and enter the business/disregarded entity's name on line 2 "
            "(see instructions for the reasons).")
    assert 160 < len(long) <= la.MAX_CANDIDATE_CHARS
    q = la.questions(document(para(long, (100, 180, 500, 192)), field()))[0]
    cand = q.candidates[0]
    assert cand.text == long and cand.id == "c1"
    sent = json.loads(q.prompt((88, 168, 512, 226)))["candidates"][0]
    assert sent["id"] == "c1" and len(sent["text"]) <= la.SENT_CANDIDATE_CHARS
    assert sent["text"].startswith("Name of entity") and sent["text"].endswith("reasons).")
    doc = document(para(long, (100, 180, 500, 192)), field())
    run(doc, FakeProvider("c1"), tmp_path)
    assert next(n for n in doc.root.walk() if n.role == Role.FIELD).attrs["aria"] == long
    assert la.clip("short") == "short"


# -- decision models (Ollama /v1/systemone) ---------------------------------------------------


def decision_reply(choice, confidence=0.947, key=vision.DECISION_QUESTION):
    probs = {"c1": 0.99, "none": 0.01} if choice == "c1" else {"c1": 0.1, "none": 0.9}
    return {"model": "clef-flash:9b", "usage": {"input_tokens": 486, "output_tokens": 3},
            "answers": {key: {"type": "choice", "choice": choice, "probabilities": probs,
                              "confidence": confidence}}}


def test_the_decision_model_table_is_keyed_on_the_name_without_its_tag():
    assert vision.is_decision_model("clef-flash:9b") and vision.is_decision_model("d1:3b")
    assert vision.is_decision_model("D1") and not vision.is_decision_model("qwen3-vl:8b")
    assert not vision.is_decision_model("d10:3b")


def test_a_decision_model_is_asked_one_choice_question_on_the_systemone_endpoint(monkeypatch):
    fake = FakeHttp(decision_reply("c1"))
    monkeypatch.setattr("urllib.request.urlopen", fake)
    monkeypatch.delenv("OLLAMA_HOST", raising=False)
    q = ollama_question()
    provider = la.OllamaLabelProvider("clef-flash:9b")
    assert provider.choose(q, b"PNG", (0, 0, 1, 1)) == "c1"
    request, _ = fake.requests[0]
    sent = json.loads(request.data)
    assert request.full_url == "http://localhost:11434/v1/systemone"
    import base64
    assert sent["model"] == "clef-flash:9b" and sent["images"] == [base64.b64encode(b"PNG").decode()]
    assert sent["state"] == q.prompt((0, 0, 1, 1))
    asked = sent["questions"][vision.DECISION_QUESTION]
    assert asked["type"] == "choice" and list(asked["criteria"]) == ["c1", "none"]
    assert asked["criteria"]["c1"] == "A" and q.system_prompt in asked["instructions"]
    assert "messages" not in sent and "format" not in sent
    assert provider.last_confidence == pytest.approx(0.947)
    assert provider.last_stats["usage"] == {"input_tokens": 486, "output_tokens": 3}


def test_a_chat_model_keeps_the_chat_endpoint_with_thinking_off(monkeypatch):
    fake = FakeHttp({"message": {"content": '{"candidate": "none"}'}, "eval_count": 4,
                     "prompt_eval_count": 90, "eval_duration": 7, "model": "x"})
    monkeypatch.setattr("urllib.request.urlopen", fake)
    provider = la.OllamaLabelProvider("qwen3-vl:8b")
    assert provider.choose(ollama_question(), b"PNG", (0, 0, 1, 1)) == "none"
    assert json.loads(fake.requests[0][0].data)["think"] is False
    assert provider.last_confidence is None
    assert provider.last_stats == {"eval_count": 4, "prompt_eval_count": 90, "eval_duration": 7}


def test_a_thinking_only_tag_gets_an_empty_think_turn_so_it_answers(monkeypatch):
    assert vision.needs_empty_think("qwen3-vl:8b") and vision.needs_empty_think("Qwen3-VL:30b")
    assert not vision.needs_empty_think("qwen3-vl:8b-instruct") and not vision.needs_empty_think("gemma4:12b")
    sent = la.OllamaLabelProvider("qwen3-vl:8b").payload(ollama_question(), b"PNG", (0, 0, 1, 1))
    assert sent["messages"][-1] == {"role": "assistant", "content": vision.EMPTY_THINK}
    other = la.OllamaLabelProvider("gemma4:12b").payload(ollama_question(), b"PNG", (0, 0, 1, 1))
    assert [m["role"] for m in other["messages"]] == ["system", "user"]


def test_bad_decision_replies_are_failed_questions(monkeypatch):
    q = ollama_question()
    bad = [decision_reply("c9"), decision_reply("c1", key="other"), {"answers": {}}, [],
           {"answers": {vision.DECISION_QUESTION: {"type": "score", "score": 1}}}]
    for reply in bad:
        monkeypatch.setattr("urllib.request.urlopen", FakeHttp(reply))
        with pytest.raises(ProviderError):
            la.OllamaLabelProvider("d1:3b").choose(q, b"png", (0, 0, 1, 1))


def test_a_missing_confidence_is_none(monkeypatch):
    reply = decision_reply("none")
    del reply["answers"][vision.DECISION_QUESTION]["confidence"]
    monkeypatch.setattr("urllib.request.urlopen", FakeHttp(reply))
    provider = la.OllamaLabelProvider("d1:3b")
    assert provider.choose(ollama_question(), b"png", (0, 0, 1, 1)) == "none"
    assert provider.last_confidence is None


def test_the_confidence_is_recorded_in_the_cache_and_on_the_fact_and_survives_replay(
        monkeypatch, tmp_path):
    monkeypatch.setattr("urllib.request.urlopen", FakeHttp(decision_reply("c1", 0.8123)))
    f = field()
    doc = document(para("First name", (100, 180, 160, 192)), f)
    stats = run(doc, la.OllamaLabelProvider("clef-flash:9b"), tmp_path)
    assert stats["accepted"] == 1 and f.facts[0].data["confidence"] == 0.812
    cached = list(json.loads((tmp_path / "cache.json").read_text()).values())
    assert cached[0]["confidence"] == 0.812
    g = field()
    again = document(para("First name", (100, 180, 160, 192)), g)
    assert run(again, None, tmp_path, model="clef-flash:9b")["cached"] == 1
    assert g.facts[0].data["confidence"] == 0.812


def test_a_provider_without_a_confidence_leaves_the_fact_without_one(tmp_path):
    f = field()
    run(document(para("First name", (100, 180, 160, 192)), f), FakeProvider("c1"), tmp_path)
    assert "confidence" not in f.facts[0].data
