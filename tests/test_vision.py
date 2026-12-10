import base64
import json

import pytest

from reflow.analyze.vision import OllamaVision, ProviderUnavailable, VisionImage
from testkit import FakeHttp, resolving

WEBP = VisionImage(b"RIFF....WEBP", "image/webp")
SCHEMA = {"type": "object"}


def test_the_ollama_chat_request_has_the_image_the_schema_and_thinking_off(monkeypatch):
    fake = FakeHttp({"message": {"content": '{"a": 1}'}, "eval_count": 3, "done_reason": "stop"})
    monkeypatch.setattr("reflow.analyze.vision.send", fake)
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


def test_a_request_for_this_machine_only_is_never_sent_elsewhere(monkeypatch):
    fake = FakeHttp({"message": {"content": "x"}})
    monkeypatch.setattr("reflow.analyze.vision.send", fake)
    resolving(monkeypatch, {"localhost": ["127.0.0.1"], "10.0.0.5": ["10.0.0.5"]})
    with pytest.raises(ProviderUnavailable, match="this machine"):
        OllamaVision("m", host="10.0.0.5:11434").ask("", "p", WEBP, local_only=True)
    assert fake.requests == []
    assert OllamaVision("m", host="localhost:11434").ask("", "p", WEBP, local_only=True).text == "x"
    assert fake.loopback == [True]
