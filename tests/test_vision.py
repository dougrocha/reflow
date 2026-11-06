import base64
import io
import json
import urllib.error
from types import SimpleNamespace

import pytest

from reflow.analyze.vision import (
    EMPTY_THINK,
    AnthropicVision,
    OllamaVision,
    ProviderError,
    ProviderUnavailable,
    VisionImage,
)

WEBP = VisionImage(b"RIFF....WEBP", "image/webp")
SCHEMA = {"type": "object"}


class FakeHttp:
    def __init__(self, reply=None, error=None):
        self.reply, self.error, self.requests = reply, error, []

    def __call__(self, request, timeout=None):
        self.requests.append(request)
        if self.error:
            raise self.error
        return io.BytesIO(json.dumps(self.reply).encode())


def test_the_ollama_chat_request_has_the_image_the_schema_and_thinking_off(monkeypatch):
    fake = FakeHttp({"message": {"content": '{"a": 1}'}, "eval_count": 3, "done_reason": "stop"})
    monkeypatch.setattr("urllib.request.urlopen", fake)
    vision = OllamaVision("gemma4:e4b", host="h:1")
    reply = vision.ask("sys", "prompt", WEBP, SCHEMA, max_tokens=1024)
    assert reply.text == '{"a": 1}' and not reply.truncated
    sent = json.loads(fake.requests[0].data)
    assert fake.requests[0].full_url == "http://h:1/api/chat"
    assert sent["think"] is False and sent["format"] == SCHEMA
    assert sent["messages"][1]["images"] == [base64.b64encode(WEBP.data).decode()]
    assert [m["role"] for m in sent["messages"]] == ["system", "user"]
    assert sent["options"] == {"temperature": 0, "seed": 0, "num_predict": 1024}
    assert reply.usage.tokens_out == 3 and reply.usage.stats == {"eval_count": 3}


def test_raw_text_mode_has_no_schema_no_empty_system_turn_and_the_context_it_is_given(monkeypatch):
    fake = FakeHttp({"message": {"content": "<p>hi</p>"}, "prompt_eval_count": 7, "eval_count": 2})
    monkeypatch.setattr("urllib.request.urlopen", fake)
    reply = OllamaVision("glm-ocr").ask("", "Text Recognition:", WEBP, None, 8192, 16384)
    sent = json.loads(fake.requests[0].data)
    assert "format" not in sent and [m["role"] for m in sent["messages"]] == ["user"]
    assert sent["options"] == {"temperature": 0, "seed": 0, "num_predict": 8192, "num_ctx": 16384}
    assert (reply.text, reply.usage.tokens_in, reply.usage.tokens_out) == ("<p>hi</p>", 7, 2)


def test_a_thinking_only_qwen3_vl_gets_the_empty_think_turn_and_a_cut_answer_is_flagged(monkeypatch):
    fake = FakeHttp({"message": {"content": '{"alt": "A'}, "done_reason": "length"})
    monkeypatch.setattr("urllib.request.urlopen", fake)
    reply = OllamaVision("qwen3-vl:8b").ask("sys", "p", WEBP, SCHEMA)
    assert reply.truncated
    assert json.loads(fake.requests[0].data)["messages"][-1] == {"role": "assistant",
                                                                  "content": EMPTY_THINK}


def test_a_decision_model_goes_to_systemone_and_keeps_its_confidence(monkeypatch):
    reply = {"answers": {"answer": {"type": "choice", "choice": "yes", "confidence": 0.75,
                                    "probabilities": {"yes": 0.75, "no": 0.25}}}, "usage": {}}
    fake = FakeHttp(reply)
    monkeypatch.setattr("urllib.request.urlopen", fake)
    monkeypatch.delenv("OLLAMA_HOST", raising=False)
    vision = OllamaVision("d1:3b")
    reply = vision.choose("decide", "state", WEBP, {"yes": "it is", "no": "it is not"})
    assert (reply.text, reply.confidence) == ("yes", 0.75)
    assert fake.requests[0].full_url == "http://localhost:11434/v1/systemone"


def test_a_missing_model_is_unavailable(monkeypatch):
    missing = urllib.error.HTTPError("u", 404, "nf", {}, io.BytesIO(b'{"error":"model not found"}'))
    monkeypatch.setattr("urllib.request.urlopen", FakeHttp(error=missing))
    with pytest.raises(ProviderUnavailable, match="ollama pull m"):
        OllamaVision("m").ask("s", "p", WEBP, SCHEMA)


class FakeAnthropic:
    def __init__(self, stop_reason="end_turn"):
        self.stop_reason, self.calls = stop_reason, []
        self.messages = self

    def create(self, **kw):
        self.calls.append(kw)
        return SimpleNamespace(stop_reason=self.stop_reason, usage=None,
                               content=[SimpleNamespace(type="text", text='{"a": 1}')])


@pytest.fixture
def sdk(monkeypatch):
    """A stand-in for the optional anthropic package: only its error classes are read."""
    import sys
    import types
    fake = types.ModuleType("anthropic")
    fake.AnthropicError = type("AnthropicError", (Exception,), {})
    fake.AuthenticationError = type("AuthenticationError", (fake.AnthropicError,), {})
    fake.PermissionDeniedError = type("PermissionDeniedError", (fake.AnthropicError,), {})
    monkeypatch.setitem(sys.modules, "anthropic", fake)


def test_the_anthropic_request_carries_the_images_own_media_type(sdk):
    client = FakeAnthropic()
    assert AnthropicVision("m", client).ask("s", "p", WEBP, SCHEMA).text == '{"a": 1}'
    source = client.calls[0]["messages"][0]["content"][0]["source"]
    assert source["media_type"] == "image/webp"


def test_an_anthropic_refusal_is_one_failed_request(sdk):
    with pytest.raises(ProviderError, match="refusal"):
        AnthropicVision("m", FakeAnthropic("refusal")).ask("s", "p", WEBP, SCHEMA)


def test_without_a_schema_the_anthropic_request_asks_for_raw_text(sdk):
    client = FakeAnthropic()
    AnthropicVision("m", client).ask("s", "p", WEBP, None, 16000)
    assert client.calls[0]["output_config"] == {"effort": "low"}
    assert client.calls[0]["max_tokens"] == 16000


def test_nothing_is_touched_when_a_client_is_made(monkeypatch):
    monkeypatch.setattr("urllib.request.urlopen", FakeHttp(error=AssertionError("no I/O")))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    OllamaVision("m"), AnthropicVision("m")
