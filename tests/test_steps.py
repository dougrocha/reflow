import dataclasses

import pytest

from reflow import cli, provenance, steps
from reflow.convert import Summary
from reflow.run import Options


def test_every_step_has_a_summary_field_and_a_report_line():
    keys = [step.key for step in steps.STEPS]
    assert len(set(keys)) == len(keys)
    assert set(keys) == set(cli.REPORTS)
    assert set(keys) <= {f.name for f in dataclasses.fields(Summary)}


@pytest.mark.parametrize("options, said", [
    ({"assist": "local", "device": "cpu"}, ["transcriptions by the local assist model"]),
    ({"assist_labels": True, "assist_scan_fields": True, "assist_provider": "anthropic"},
     ["form-field labels, scanned-form fields chosen by anthropic (its default model), and the "
      "assist cache carried over from the previous output"]),
    ({"engine": "direct"},
     ["page transcripts written by claude-haiku-5-5 (prompt base), and the shared cache of its "
      "answers"]),
    ({"polish": True}, ["structural edits proposed by claude-haiku-5-5, and the shared cache of "
                        "its answers"]),
    ({"assist_form_repair": True},
     ["form text OCR left unread, read by ollama (qwen3-vl:8b) for review, with the assist cache "
      "carried over from the previous output"]),
    ({}, []),
])
def test_what_a_record_cannot_pin_down_is_said_once_per_step(options, said):
    assert provenance.uncovered(Options(**options)) == said
