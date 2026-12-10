"""An Options is a value: building one touches nothing. The device a model runs on is resolved by
`with_device`, once, where a conversion starts."""


import pytest

import reflow.run as run
from reflow import steps
from reflow.run import Options, OptionsError, with_device


def fake_resolver(monkeypatch, answer="cuda"):
    seen = []

    def resolve(requested):
        seen.append(requested)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(run, "resolve_device", resolve)
    return seen


def test_a_missing_named_gpu_is_an_options_error(monkeypatch):
    fake_resolver(monkeypatch, ValueError("CUDA requested but not available"))
    with pytest.raises(OptionsError, match="CUDA requested"):
        with_device(Options(engine="docling", device="cuda"))
    assert Options(engine="docling", device="cuda").device == "cuda"


def test_the_record_names_the_resolved_device_for_a_model_run(monkeypatch):
    fake_resolver(monkeypatch, "mps")
    assert steps.options_record(Options())["device"] == "auto"
    record = steps.options_record(with_device(Options(engine="hybrid")))
    assert record["device"] == "mps" and "device_requested" not in record


