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


def test_an_empty_manifest_says_so_and_exits_0(monkeypatch, capsys):
    monkeypatch.setattr(score, "heldout_documents", lambda: {})
    assert score.main([]) == 0
    assert capsys.readouterr().out.strip() == (
        "no held-out documents; see samples/heldout/README.md")


def test_the_manifest_rows_map_to_files_under_the_fetch_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(score.fetch_heldout, "files_dir", lambda: tmp_path)
    got = score.heldout_documents()
    assert got and all(path == tmp_path / f"{doc_id}.pdf" for doc_id, path in got.items())


def test_the_tuning_corpus_is_the_page_check_documents():
    docs = score.tuning_documents()
    assert {"fw9", "resnet", "az-tucson-member-guide"} <= set(docs)
    assert len(docs) >= 70


def test_a_document_is_converted_checked_and_its_folder_deleted(tmp_path, monkeypatch):
    seen = {}
    monkeypatch.setattr(score, "scratch_parent", lambda: str(tmp_path))

    def fake(*args, timeout):
        if args[0] == "convert":
            seen["out"] = Path(args[args.index("-o") + 1])
            assert seen["out"].parent == tmp_path and seen["out"].is_dir()
            return completed()
        assert args[0] == "verify" and "--score" in args and args[1] == str(pdf)
        return completed(1, LINE + "\n")

    monkeypatch.setattr(score, "run_reflow", fake)
    pdf = tmp_path / "doc.pdf"
    pdf.write_bytes(b"%PDF")
    got = score.score_document(pdf, "auto")
    assert got["altered_words"] == 3 and got["recall"] == 0.92
    assert not seen["out"].exists()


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


def test_a_missing_file_is_missing():
    assert score.score_document(Path("/nonexistent/x.pdf"), "auto") == "missing"


def test_the_total_recomputes_recall_and_precision_from_words():
    a, b = score.parse_score(LINE), score.parse_score(LINE.replace("source_words=100", "source_words=300")
                                                      .replace("matched_source_words=92", "matched_source_words=292"))
    total = score.total([a, b])
    assert total["source_words"] == 400 and total["recall"] == round(384 / 400, 4)
    assert score.line("total", total).startswith("total dropped=2 altered=4")


def test_a_run_prints_one_line_per_document_and_a_total(tmp_path, monkeypatch, capsys):
    pdfs = {name: tmp_path / f"{name}.pdf" for name in ("aa", "bb")}
    monkeypatch.setattr(score, "heldout_documents", lambda: pdfs)
    monkeypatch.setattr(score, "score_document",
                        lambda path, ocr: score.parse_score(LINE) if path.stem == "aa" else "missing")
    assert score.main(["--jobs", "1"]) == 1   # a held-out document that cannot be scored is a failure
    lines = capsys.readouterr().out.strip().splitlines()
    assert lines[0].startswith("aa dropped=1 altered=2") and lines[1] == "bb missing"
    assert lines[2].startswith("total (1 of 2 documents) dropped=1")
