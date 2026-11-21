"""verify on real cases where DocAccess's transcript differs from the PDF: a changed Navajo notice,
three dropped paragraphs, and form fields on PDFs that have none.

The PDFs come from the main checkout's gitignored samples (samples/azblue/site); a test is skipped
when its file is not there. The candidates are excerpts of DocAccess's transcript DOM, saved under
tests/verify/fixtures (see the README there). The OCR tests are skipped without tesseract."""

from pathlib import Path

import checkout
import pytest

from reflow.ingest import witness
from reflow.verify import report as out
from reflow.verify.run import Options, verify

REPO = Path(__file__).resolve().parents[2]
FIXTURES = Path(__file__).parent / "fixtures"
SITE = "samples/azblue/site"


def pdf(name: str) -> Path:
    path = checkout.sample(REPO, f"{SITE}/{name}.pdf")
    if not path.exists():
        pytest.skip(f"{path} is not in this checkout (it is gitignored)")
    return path


def run(name: str, fixture: str, pages: set[int] | None = None, ocr: str = "never"):
    return verify(pdf(name), FIXTURES / fixture, Options(frozenset(pages) if pages else None, ocr))


needs_tesseract = pytest.mark.skipif(not witness.available(), reason="tesseract is not installed")


def of(report, kind):
    return [f for f in report.findings if f.kind == kind]


def test_the_navajo_notice_changed_by_docaccess_is_altered():
    report = run("tucson-member-guide", "tucson-member-guide-p24.html", {24})
    hits = [f for f in of(report, "altered")
            if f.source_text.startswith("Díí kwe'é atah nílínigíí")]
    [hit] = hits
    assert hit.page == 24
    assert hit.candidate_text.startswith("Dííkwíí'e átah nilįnigįí")
    assert "[-" in hit.diff and "{+" in hit.diff
    assert out.exit_code(report) == 1


def test_the_hsa_hold_harmless_sentence_dropped_by_docaccess_is_dropped():
    report = run("tucson-employee-booklet", "tucson-employee-booklet-p21.html", {21})
    text = " ".join(f.source_text for f in of(report, "dropped"))
    assert "agree to hold the City harmless" in text
    assert sum(f.words for f in of(report, "dropped")) >= 50
    assert not of(report, "altered") and not of(report, "invented")
    assert out.exit_code(report) == 1


def test_the_chs_paragraph_dropped_by_docaccess_is_dropped():
    report = run("provider-portal-guide", "provider-portal-guide-p12.html", {12})
    text = " ".join(f.source_text for f in of(report, "dropped"))
    assert "CHS groups are large, self-insured employer groups" in text


def test_the_sbc_trademark_line_dropped_by_docaccess_is_dropped():
    report = run("sbc-2026-p7950", "sbc-p10.html", {10})
    text = " ".join(f.source_text for f in of(report, "dropped"))
    assert "are registered service marks" in text


def test_a_fillable_form_has_as_many_controls_as_widgets_and_nothing_is_flagged():
    report = run("psych-pa-form", "psych-pa-form.html")
    assert report.summary["fields"] == {"source": 37, "candidate": 37, "invented": 0}
    assert of(report, "invented-field") == []


def test_a_flat_form_with_typed_inputs_has_invented_fields():
    report = run("newborn-reporting-form", "newborn-reporting-form.html")
    assert report.summary["fields"] == {"source": 0, "candidate": 36, "invented": 36}
    [finding] = of(report, "invented-field")
    assert (finding.page, finding.words) == (1, 36)
    assert out.exit_code(report) == 1


def test_a_candidate_checked_with_no_ocr_has_single_witness_findings():
    report = run("tucson-employee-booklet", "tucson-employee-booklet-p21.html", {21})
    assert {f.confidence for f in of(report, "dropped")} == {"medium"}
    assert {f.witnesses for f in of(report, "dropped")} == {("pdftotext",)}


@needs_tesseract
def test_ocr_confirms_the_drop_with_a_second_witness():
    report = run("tucson-employee-booklet", "tucson-employee-booklet-p21.html", {21}, ocr="auto")
    dropped = of(report, "dropped")
    assert dropped and {f.confidence for f in dropped} == {"high"}
    assert {f.witnesses for f in dropped} == {("pdftotext", "tesseract")}
    assert report.pages[0].witnesses == ("pdftotext", "tesseract")


@needs_tesseract
def test_ocr_confirms_the_navajo_alteration():
    report = run("tucson-member-guide", "tucson-member-guide-p24.html", {24}, ocr="auto")
    [hit] = [f for f in of(report, "altered") if f.source_text.startswith("Díí kwe'é atah")]
    assert hit.witnesses == ("pdftotext", "tesseract")
    assert hit.confidence == "high"


@needs_tesseract
def test_text_in_an_image_that_docaccess_transcribed_is_supported_by_ocr():
    report = run("provider-portal-guide", "provider-portal-guide-p12.html", {12}, ocr="auto")
    assert of(report, "supported-by-ocr")
    assert not of(report, "invented")
