"""scripts/score_heldout.py: an empty manifest, the numbers it prints, and that it never prints text
from a document."""

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("score_heldout", ROOT / "scripts/score_heldout.py")
score = importlib.util.module_from_spec(_spec)
sys.modules["score_heldout"] = score
_spec.loader.exec_module(score)

LINE = ("dropped=1 altered=2 invented=0 fields=0 dropped_words=5 altered_words=3 invented_words=0 "
        "invented_fields=0 tiny_words=0 source_words=100 candidate_words=98 matched_source_words=92 "
        "matched_candidate_words=95 recall=0.92 precision=0.9694")


def completed(code=0, out=""):
    return subprocess.CompletedProcess([], code, out, "")


@pytest.mark.parametrize("convert, verify, reason", [
    (completed(3, "SECRET text from the document"), None, "convert failed (exit 3)"),
    (completed(), completed(2, "SECRET"), "verify failed (exit 2)"),
    (completed(), completed(0, "SECRET words"), "verify printed no score"),
])
def test_a_failure_prints_a_reason_and_no_text(tmp_path, monkeypatch, convert, verify, reason):
    monkeypatch.setattr(score, "scratch_parent", lambda: str(tmp_path))
    monkeypatch.setattr(score, "run_reflow",
                        lambda *args, timeout: convert if args[0] == "convert" else verify)
    pdf = tmp_path / "doc.pdf"
    pdf.write_bytes(b"%PDF")
    assert score.score_document(pdf, "auto") == reason
    assert list(tmp_path.glob("reflow-score-*")) == []


def test_a_run_prints_one_line_per_document_and_a_total(tmp_path, monkeypatch, capsys):
    pdfs = {name: tmp_path / f"{name}.pdf" for name in ("aa", "bb")}
    monkeypatch.setattr(score, "heldout_documents", lambda: pdfs)
    monkeypatch.setattr(score, "score_document",
                        lambda path, ocr: score.parse_score(LINE) if path.stem == "aa" else "missing")
    assert score.main(["--jobs", "1"]) == 1   # a held-out document that cannot be scored is a failure
    lines = capsys.readouterr().out.strip().splitlines()
    assert lines[0].startswith("aa dropped=1 altered=2") and lines[1] == "bb missing"
    assert lines[2].startswith("total (1 of 2 documents) dropped=1")
