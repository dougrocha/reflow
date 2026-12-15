"""verify on real cases where DocAccess's transcript differs from the PDF: a changed Navajo notice,
three dropped paragraphs, and form fields on PDFs that have none.

The PDFs come from the main checkout's gitignored samples (samples/azblue/site); a test is skipped
when its file is not there. The candidates are excerpts of DocAccess's transcript DOM, saved under
tests/verify/fixtures: they were cut on 2026-10-29 from the transcript DOM saved from DocAccess's
viewer for the azblue samples (kept gitignored under research/ in the main checkout). Each
`-pN.html` is page N's chunk, from its page break to the next; newborn-reporting-form.html and
psych-pa-form.html are whole one-page documents. The OCR tests are skipped without tesseract."""

from pathlib import Path

import checkout
import pytest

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


@pytest.mark.parametrize("name, fixture, page, phrase", [
    ("provider-portal-guide", "provider-portal-guide-p12.html", 12,
     "CHS groups are large, self-insured employer groups"),
    ("sbc-2026-p7950", "sbc-p10.html", 10, "are registered service marks"),
])
def test_a_paragraph_dropped_by_docaccess_is_dropped(name, fixture, page, phrase):
    report = run(name, fixture, {page})
    text = " ".join(f.source_text for f in of(report, "dropped"))
    assert phrase in text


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


