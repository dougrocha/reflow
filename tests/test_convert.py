import hashlib
import json

import pytest

from conftest import make_pdf
from reflow import run as run_module
from reflow.analyze import review
from reflow.convert import PDFIUM_LOCK, Summary, convert, convert_many
from reflow.model import Document


def test_reconvert_removes_the_old_trace(tmp_path):
    pdf = make_pdf(tmp_path / "one.pdf", ["text"])
    out = tmp_path / "out"
    # Left over from an earlier conversion: a single-file trace and a page the new run lacks.
    (out / "trace").mkdir(parents=True)
    (out / "trace.json").write_text("{}")
    (out / "trace" / "0099.json").write_text("{}")

    convert(pdf, out, page_images=False)

    assert not (out / "trace.json").exists()
    assert not (out / "trace" / "0099.json").exists()
    assert (out / "trace" / "0001.json").exists()


def test_bad_options_leave_the_previous_output_alone(tmp_path):
    out = tmp_path / "out"
    convert(make_pdf(tmp_path / "one.pdf", ["first"]), out, page_images=False)
    before = {p: p.read_bytes() for p in out.rglob("*") if p.is_file()}

    with pytest.raises(ValueError, match="unknown engine"):
        convert(make_pdf(tmp_path / "two.pdf", ["second"]), out, engine="invalid")

    assert {p: p.read_bytes() for p in out.rglob("*") if p.is_file()} == before
    assert [p.name for p in tmp_path.iterdir() if p.name.startswith(".")] == []


def test_a_failed_conversion_keeps_the_previous_output(tmp_path, monkeypatch):
    out = tmp_path / "out"
    convert(make_pdf(tmp_path / "one.pdf", ["first"]), out, page_images=False)
    before = {p: p.read_bytes() for p in out.rglob("*") if p.is_file()}

    def broken(*args, **kwargs):
        raise RuntimeError("layout failed")
    monkeypatch.setattr("reflow.analyze.engine.analyze", broken)
    with pytest.raises(RuntimeError):
        convert(make_pdf(tmp_path / "two.pdf", ["second"]), out, page_images=False)

    assert {p: p.read_bytes() for p in out.rglob("*") if p.is_file()} == before
    assert [p.name for p in tmp_path.iterdir() if p.name.startswith(".")] == []


def test_reconvert_drops_files_the_new_output_does_not_have(tmp_path):
    out = tmp_path / "out"
    convert(make_pdf(tmp_path / "two.pdf", ["first", "second"]), out)
    assert (out / "pages" / "0002.webp").exists()
    (out / "figures").mkdir()
    (out / "figures" / "p0001-0.webp").write_bytes(b"old figure")
    (out / "alt-text-cache.json").write_text('{"kept": true}')

    convert(make_pdf(tmp_path / "one.pdf", ["only"]), out, page_images=False)

    assert not (out / "pages").exists()
    assert not (out / "figures" / "p0001-0.webp").exists()
    assert (out / "alt-text-cache.json").exists()


def test_refuses_an_output_holding_other_files(tmp_path):
    out = tmp_path / "mine"
    out.mkdir()
    (out / "notes.txt").write_text("not a conversion")

    with pytest.raises(ValueError, match="notes.txt"):
        convert(make_pdf(tmp_path / "one.pdf", ["text"]), out, page_images=False)

    assert [p.name for p in out.iterdir()] == ["notes.txt"]


def test_pdfium_lock_is_the_one_in_run():
    assert PDFIUM_LOCK is run_module.PDFIUM_LOCK


def test_convert_returns_a_summary_derived_from_the_document(tmp_path):
    pdf = make_pdf(tmp_path / "one.pdf", ["text"], title="Hello Title")
    summary = convert(pdf, tmp_path / "out", page_images=False)
    assert isinstance(summary, Summary)
    assert (summary.title, summary.title_origin, summary.title_suspect) == ("Hello Title", "meta", False)
    assert (summary.pages, summary.figures, summary.tables, summary.engine) == (1, 0, 0, "heuristic")
    assert set(summary.review) == {"errors", "warnings", "pages"}
    assert "prior" in summary.facts and summary.ocr.runner == "none" and summary.ocr_missing == 0
    assert summary.alt_text["provider"] == "none" and summary.alt_text_errors == []
    assert {"ingest", "extract", "layout", "figures", "alt_text", "publish"} <= set(summary.seconds)
    untitled = convert(make_pdf(tmp_path / "plain.pdf", ["text"]), tmp_path / "out2",
                       page_images=False)
    assert (untitled.title, untitled.title_origin) == ("plain", "filename")


def test_publish_writes_every_derived_file_once(tmp_path):
    pdf = make_pdf(tmp_path / "one.pdf", ["text"])
    out = tmp_path / "out"
    convert(pdf, out, page_images=False)

    assert (out / "layout" / "0001.json").is_file()
    assert (out / "working.pdf").is_file()
    assert (out / "original.pdf").read_bytes() == pdf.read_bytes()
    body = (out / "document.json").read_bytes()
    manifest = json.loads((out / "manifest.json").read_text())
    assert manifest["v"] == hashlib.sha256(body).hexdigest()[:12]
    doc = Document.from_json(body.decode("utf-8"))
    assert json.loads((out / "review.json").read_text()) == review.items(doc)
    assert [p.label for p in doc.pages] == ["1"]
    assert doc.root.attrs["title"] == "one"


def test_bad_ocr_mode_is_rejected_before_any_work(tmp_path):
    with pytest.raises(ValueError, match="unknown OCR mode"):
        convert(make_pdf(tmp_path / "one.pdf", ["text"]), tmp_path / "out", ocr="tesseract")
    assert not (tmp_path / "out").exists()


def _digests(root):
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*")) if p.is_file() and p.name != "working.pdf"}


def test_convert_many_on_one_pool_matches_serial_output(tmp_path):
    a = make_pdf(tmp_path / "a.pdf", ["text", "text", "text"])
    b = make_pdf(tmp_path / "b.pdf", ["text", "empty"], title="Bee")
    convert(a, tmp_path / "ref-a", jobs=1, page_images=False)
    convert(b, tmp_path / "ref-b", jobs=1, page_images=False)
    results = convert_many([(a, tmp_path / "a"), (b, tmp_path / "b")], jobs=2, chunk_pages=1,
                           page_images=False)
    assert [r.ok for r in results] == [True, True]
    assert results[1].summary.title == "Bee"
    for name in ("a", "b"):
        assert _digests(tmp_path / name) == _digests(tmp_path / f"ref-{name}")
