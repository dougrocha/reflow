"""A page-check session's workers share what the session must not cache (corpus.py RUN_ID):
one worker converts it and the others read it, and `discard_run` removes it at the end. Fast
and unmarked, so the default run includes them."""

from __future__ import annotations

from types import SimpleNamespace

import pytest


def _fake_convert_many(monkeypatch, calls, *, failed=None, error=None):
    """A conversion that writes one entry per document, or fails with `error`."""
    import reflow.convert

    def fake(docs, **kwargs):
        results = []
        for _, out_dir in docs:
            calls.append(out_dir)
            if error is not None:
                results.append(SimpleNamespace(ok=False, error=error,
                                               traceback_text=f"Traceback: {error}"))
                continue
            out_dir.mkdir(parents=True)
            (out_dir / "manifest.json").write_text("{}")
            (out_dir / "marker").write_text("converted")
            ocr = SimpleNamespace(runner="tesseract", failed=failed or {})
            results.append(SimpleNamespace(ok=True, error=None, summary=SimpleNamespace(
                ocr=ocr, seconds={}, pages=1, model="")))
        return results

    monkeypatch.setattr(reflow.convert, "convert_many", fake)


def test_a_session_converts_a_timed_out_conversion_once_and_caches_it_for_no_other(
        tmp_path, monkeypatch):
    import corpus

    monkeypatch.setattr(corpus, "CACHE_ROOT", tmp_path)
    monkeypatch.setenv(corpus.RUN_ID, "run1")
    calls = []
    _fake_convert_many(monkeypatch, calls, failed={1: "TimeoutExpired: timed out after 300 s"})
    corpus.Corpus(quick=False).prepare(["scan"])          # one worker converts
    other = corpus.Corpus(quick=False)                     # another worker of the session
    other.prepare(["scan"])
    assert len(calls) == 1
    assert (other.doc("scan").out_dir / "marker").read_text() == "converted"

    monkeypatch.setenv(corpus.RUN_ID, "run2")
    corpus.Corpus(quick=False).prepare(["scan"])
    assert len(calls) == 2   # another session converts again: nothing was cached

    corpus.discard_run("run1")
    corpus.discard_run("run2")
    assert not list(tmp_path.glob("*/.*unpublished*"))


def test_a_session_converts_a_failing_document_once_and_every_worker_raises_its_failure(
        tmp_path, monkeypatch):
    import corpus

    monkeypatch.setattr(corpus, "CACHE_ROOT", tmp_path)
    monkeypatch.setenv(corpus.RUN_ID, "run1")
    calls = []
    _fake_convert_many(monkeypatch, calls, error=RuntimeError("the PDF has no pages"))
    corpus.Corpus(quick=False).prepare(["scan"])
    other = corpus.Corpus(quick=False)
    other.prepare(["scan"])
    assert len(calls) == 1
    with pytest.raises(RuntimeError, match="scan: conversion failed") as failure:
        other.doc("scan")
    assert "the PDF has no pages" in str(failure.value.__cause__)

    corpus.discard_run("run1")
    assert not list(tmp_path.glob("*/.*unpublished*"))
    monkeypatch.setenv(corpus.RUN_ID, "run2")
    corpus.Corpus(quick=False).prepare(["scan"])
    assert len(calls) == 2   # the next session tries again
