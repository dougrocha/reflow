"""The OCR stage (phase-next U6): page selection, the atomic rewrite, the facts, the runners.

Tesseract and OCRmyPDF are optional and not needed here: a FakeRunner stamps a text object
onto the requested pages, so the pipeline is tested without an OCR engine.
"""

import importlib
import shutil
import subprocess

import pikepdf
import pypdfium2 as pdfium
import pytest
from conftest import make_pdf
from pikepdf import Dictionary, Name

from reflow.ingest import ingest
from reflow.ingest import ocr as ocr_mod
from reflow.ingest.ocr import (
    OcrmypdfRunner,
    OcrResult,
    OcrUnavailable,
    make_runner,
    needs_ocr,
    ocr_pages,
    record,
)
from reflow.model import Document, Node, PageInfo, PageKind, Role, Source


class FakeRunner:
    """Copies src to dst after stamping a text object onto the requested (1-based) pages."""
    name = "fake"

    def __init__(self, text="Recognized words"):
        self.text = text
        self.calls = []

    def run(self, src, dst, pages, langs):
        self.calls.append((list(pages), langs))
        with pikepdf.open(src) as pdf:
            font = pdf.make_indirect(Dictionary(Type=Name.Font, Subtype=Name.Type1,
                                                BaseFont=Name.Helvetica))
            for n in pages:
                page = pdf.pages[n - 1]
                page.Resources.Font = Dictionary(F9=font)
                stamp = f"BT /F9 12 Tf 72 700 Td ({self.text}) Tj ET\n".encode()
                page.Contents = pdf.make_stream(page.Contents.read_bytes() + stamp)
            pdf.save(dst)


class BrokenRunner:
    name = "broken"

    def run(self, src, dst, pages, langs):
        dst.write_bytes(b"half a file")
        raise RuntimeError("engine crashed")


class AbsentRunner:
    name = "absent"

    def run(self, src, dst, pages, langs):
        raise OcrUnavailable("no engine")


def page_text(path, number):
    pdf = pdfium.PdfDocument(path)
    try:
        page = pdf[number - 1]
        textpage = page.get_textpage()
        try:
            return textpage.get_text_range()
        finally:
            textpage.close()
            page.close()
    finally:
        pdf.close()


@pytest.fixture
def scans(tmp_path):
    return make_pdf(tmp_path / "scans.pdf", ["text", "scan", "scan+text", "scan"])


def blank_doc(kinds):
    pages = [PageInfo(i + 1, 612, 792, kind=k) for i, k in enumerate(kinds)]
    return Document(root=Node(Role.DOC), pages=pages)


def test_needs_ocr_picks_scanned_and_poor_mixed(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", ["text", "scan", "scan+text"])
    doc = ingest(path)
    assert [p.kind for p in doc.pages] == [PageKind.BORN_DIGITAL, PageKind.SCANNED,
                                           PageKind.MIXED]
    assert needs_ocr(doc, path) == [2]


def test_needs_ocr_redoes_a_mixed_page_with_a_junk_text_layer(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", ["scan+text"])
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        page = pdf.pages[0]
        page.Contents = pdf.make_stream(
            b"q 612 0 0 792 0 0 cm /Im0 Do Q\nBT /F1 12 Tf 72 720 Td (1234 5678 #%&) Tj ET\n")
        pdf.save(path)
    doc = ingest(path)
    assert doc.pages[0].kind is PageKind.MIXED
    assert needs_ocr(doc, path) == [1]


def test_needs_ocr_is_empty_for_a_born_digital_document(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", ["text", "text", "empty"])
    assert needs_ocr(ingest(path), path) == []


def test_ocr_pages_stamps_text_on_the_requested_pages_only(scans):
    runner = FakeRunner()
    result = ocr_pages(scans, [2, 4], runner, langs=("eng", "por"))
    assert runner.calls == [([2, 4], ("eng", "por"))]
    assert (result.attempted, result.done, result.failed) == ([2, 4], [2, 4], {})
    assert result.runner == "fake"
    assert "Recognized words" in page_text(scans, 2)
    assert "Recognized words" in page_text(scans, 4)
    assert "Recognized words" not in page_text(scans, 1)
    assert not scans.with_suffix(".ocr.tmp").exists()


def test_ocr_makes_scanned_pages_readable_by_ingest(scans):
    before = ingest(scans)
    scanned = needs_ocr(before, scans)
    assert scanned == [2, 4]
    ocr_pages(scans, scanned, FakeRunner())
    after = ingest(scans)
    assert after.pages[1].kind is PageKind.MIXED
    assert needs_ocr(after, scans) == []


def test_ocr_pages_without_a_runner_writes_nothing(scans):
    before = scans.read_bytes()
    result = ocr_pages(scans, [2, 4], None)
    assert (result.attempted, result.done, result.failed) == ([2, 4], [], {})
    assert result.runner == "none"
    assert scans.read_bytes() == before
    assert not scans.with_suffix(".ocr.tmp").exists()


def test_ocr_pages_with_an_unavailable_engine_writes_nothing(scans):
    before = scans.read_bytes()
    result = ocr_pages(scans, [2], AbsentRunner())
    assert (result.attempted, result.done, result.failed) == ([2], [], {})
    assert result.runner == "unavailable"
    assert scans.read_bytes() == before


def test_ocr_pages_failure_is_all_or_nothing(scans):
    before = scans.read_bytes()
    result = ocr_pages(scans, [2, 4], BrokenRunner())
    assert result.done == []
    assert result.attempted == [2, 4]
    assert list(result.failed) == [0]
    assert "engine crashed" in result.failed[0]
    assert scans.read_bytes() == before
    assert not scans.with_suffix(".ocr.tmp").exists()


def test_ocr_pages_with_no_pages_does_not_call_the_runner(scans):
    runner = FakeRunner()
    result = ocr_pages(scans, [], runner)
    assert runner.calls == []
    assert result.done == []


def test_record_writes_page_and_document_facts():
    doc = blank_doc([PageKind.BORN_DIGITAL, PageKind.SCANNED, PageKind.SCANNED,
                     PageKind.SCANNED])
    result = OcrResult(attempted=[2, 3, 4], done=[2], runner="ocrmypdf")
    record(doc, result, [2, 3, 4])
    assert [f.code for f in doc.pages[0].facts] == []
    (done,) = doc.pages[1].facts
    assert (done.code, done.source, done.detail) == (
        "ocr-page", Source.OCR, "text recognized by ocrmypdf")
    for page in doc.pages[2:]:
        (missing,) = page.facts
        assert (missing.code, missing.source, missing.detail) == (
            "ocr-missing", Source.HEURISTIC, "image-only page, no text layer")
    (summary,) = doc.root.facts
    assert (summary.code, summary.detail) == ("ocr-doc", "2 image-only pages without text")


def test_record_without_a_runner_flags_every_scanned_page():
    doc = blank_doc([PageKind.SCANNED, PageKind.SCANNED])
    record(doc, OcrResult(attempted=[1, 2]), [1, 2])
    assert [f.code for f in doc.pages[0].facts] == ["ocr-missing"]
    assert [f.code for f in doc.root.facts] == ["ocr-doc"]


def test_record_adds_no_document_fact_when_everything_was_recognized():
    doc = blank_doc([PageKind.SCANNED])
    record(doc, OcrResult(attempted=[1], done=[1], runner="fake"), [1])
    assert [f.code for f in doc.pages[0].facts] == ["ocr-page"]
    assert doc.root.facts == []


def test_ocrmypdf_runner_without_module_or_binary_is_unavailable(monkeypatch, tmp_path):
    def no_module(name, *args, **kwargs):
        raise ImportError(name)

    monkeypatch.setattr(importlib, "import_module", no_module)
    monkeypatch.setattr(shutil, "which", lambda name, *a, **k: None)
    with pytest.raises(OcrUnavailable):
        OcrmypdfRunner().run(tmp_path / "a.pdf", tmp_path / "b.pdf", [1], ("eng",))
    assert not OcrmypdfRunner.available()


def test_ocrmypdf_runner_uses_the_module_when_importable(monkeypatch, tmp_path):
    calls = []

    class FakeModule:
        @staticmethod
        def ocr(src, dst, **kwargs):
            calls.append((src, dst, kwargs))

    monkeypatch.setattr(ocr_mod, "_import_ocrmypdf", lambda: FakeModule)
    OcrmypdfRunner().run(tmp_path / "a.pdf", tmp_path / "b.pdf", [1, 3, 4, 5], ("eng", "por"))
    assert calls == [(tmp_path / "a.pdf", tmp_path / "b.pdf", {
        "pages": "1,3-5", "force_ocr": True, "output_type": "pdf",
        "language": "eng+por", "progress_bar": False})]


def test_ocrmypdf_runner_falls_back_to_the_binary(monkeypatch, tmp_path):
    seen = []
    monkeypatch.setattr(ocr_mod, "_import_ocrmypdf", lambda: None)
    monkeypatch.setattr(shutil, "which", lambda name, *a, **k: "/usr/bin/ocrmypdf")
    monkeypatch.setattr(subprocess, "run", lambda cmd, **kw: seen.append((cmd, kw)))
    OcrmypdfRunner().run(tmp_path / "a.pdf", tmp_path / "b.pdf", [2, 3, 7], ("eng",))
    ((command, options),) = seen
    assert command == ["/usr/bin/ocrmypdf", "--pages", "2-3,7", "--force-ocr",
                       "--output-type", "pdf", "-l", "eng",
                       str(tmp_path / "a.pdf"), str(tmp_path / "b.pdf")]
    assert options["check"] is True


def test_make_runner_modes(monkeypatch):
    monkeypatch.setattr(OcrmypdfRunner, "available", staticmethod(lambda: False))
    assert make_runner("none") is None
    assert make_runner("auto") is None
    with pytest.raises(OcrUnavailable):
        make_runner("ocrmypdf")
    monkeypatch.setattr(OcrmypdfRunner, "available", staticmethod(lambda: True))
    assert isinstance(make_runner("auto"), OcrmypdfRunner)
    assert isinstance(make_runner("ocrmypdf"), OcrmypdfRunner)
    with pytest.raises(ValueError):
        make_runner("tesseract")


def test_real_ocrmypdf_recognizes_a_scanned_page(tmp_path):
    if not OcrmypdfRunner.available():
        pytest.skip("ocrmypdf is not installed (module or binary)")
    if shutil.which("tesseract") is None:
        pytest.skip("tesseract is not installed")
    path = make_pdf(tmp_path / "scan.pdf", ["scan"])
    doc = ingest(path)
    result = ocr_pages(path, needs_ocr(doc, path), make_runner("ocrmypdf"))
    assert result.failed == {}
    assert result.done == [1]
