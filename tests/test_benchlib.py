"""scripts/benchlib: what the benchmark scripts share."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import benchlib  # noqa: E402


def test_the_ollama_host_is_the_one_the_product_uses(monkeypatch):
    monkeypatch.setenv("OLLAMA_HOST", "10.0.0.5")
    assert benchlib.ollama_host() == "http://10.0.0.5:11434"
    assert benchlib.ollama_host("box:9") == "http://box:9"
    monkeypatch.delenv("OLLAMA_HOST")
    assert benchlib.ollama_host() == "http://localhost:11434"
