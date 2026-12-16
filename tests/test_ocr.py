"""The OCR stage (phase-next U6): page selection, the atomic rewrite, the facts, the runners.

Tesseract and OCRmyPDF are optional and not needed here: a FakeRunner stamps a text object
onto the requested pages, so the pipeline is tested without an OCR engine.
"""

import importlib
import json
import os
import random
import shutil
import subprocess
from pathlib import Path

import pikepdf
import pypdfium2 as pdfium
import pytest
from conftest import make_pdf
from pikepdf import Dictionary, Name
from PIL import Image, ImageDraw

from reflow.ingest import ocr_trust
from reflow.ingest.ocr import (
    OcrmypdfRunner,
    OcrPage,
    OcrPlan,
    make_runner,
    needs_ocr,
    ocr_pages,
    record,
)
from reflow.ingest.pages import ingest
from reflow.model import PageKind

W, H = 612, 792


class FakeRunner:
    """Copies src to dst after stamping a text object onto the requested (1-based) pages."""
    name = "fake"
    grades = False

    def __init__(self, text="Recognized words"):
        self.text = text
        self.calls = []

    def environment(self, langs):
        return "fake engine data"

    def run(self, src, dst, plan, langs, evidence):
        pages = sorted(plan.pages)
        self.calls.append((pages, langs))
        with pikepdf.open(src) as pdf:
            font = pdf.make_indirect(Dictionary(Type=Name.Font, Subtype=Name.Type1,
                                                BaseFont=Name.Helvetica))
            for n in pages:
                page = pdf.pages[n - 1]
                page.Resources.Font = Dictionary(F9=font)
                stamp = f"BT /F9 12 Tf 72 700 Td ({self.text}) Tj ET\n".encode()
                page.Contents = pdf.make_stream(page.Contents.read_bytes() + stamp)
            pdf.save(dst)


def write_grade(evidence, page, mode, text="Recognized words", conf=92):
    """The evidence file the grading plugin writes for `page`: `text`'s words, READ."""
    words = tuple(ocr_trust.Word((300 + 200 * i, 360, 480 + 200 * i, 410), w, conf,
                                 ocr_trust.Grade.READ, None, 1.0, layer_text=w)
                  for i, w in enumerate(text.split()))
    grade = ocr_trust.PageGrade(page, mode, (2550, 3300), words)
    (Path(evidence) / f"{page}.json").write_text(json.dumps(grade.to_dict()))


class BrokenRunner:
    name = "broken"
    grades = False

    def environment(self, langs):
        return None

    def run(self, src, dst, plan, langs, evidence):
        dst.write_bytes(b"half a file")
        raise RuntimeError("engine crashed")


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


def image_pdf(path, texts=(), *, marks=(), photo=False, form=False, extra=b""):
    """One Letter page: a full-page image (white paper, or grey noise when `photo`) with black
    rectangles `marks` ((x0, top, x1, bottom) in points), under `texts`: (x, top, size, text,
    render mode) drawn in Helvetica, inside a form XObject when `form`. `extra` is appended to
    the page's content stream."""
    image = Image.new("L", (W // 4, H // 4), 255)
    if photo:
        rng = random.Random(7)
        image.putdata([rng.randrange(256) for _ in range(image.width * image.height)])
    draw = ImageDraw.Draw(image)
    for x0, top, x1, bottom in marks:
        draw.rectangle((x0 // 4, top // 4, x1 // 4 - 1, bottom // 4 - 1), fill=0)
    pdf = pikepdf.new()
    font = pdf.make_indirect(Dictionary(Type=Name.Font, Subtype=Name.Type1,
                                        BaseFont=Name.Helvetica))
    xobject = pikepdf.Stream(pdf, image.tobytes(), Type=Name.XObject, Subtype=Name.Image,
                             Width=image.width, Height=image.height,
                             ColorSpace=Name.DeviceGray, BitsPerComponent=8)
    words = "\n".join(f"BT {mode} Tr /F1 {pt} Tf {x} {H - top - pt} Td ({text}) Tj ET"
                      for x, top, pt, text, mode in texts).encode()
    page = pdf.add_blank_page(page_size=(W, H))
    resources = Dictionary(Font=Dictionary(F1=font), XObject=Dictionary(Im0=xobject))
    if form:
        resources.XObject.Fm0 = pikepdf.Stream(
            pdf, words, Type=Name.XObject, Subtype=Name.Form, BBox=[0, 0, W, H],
            Resources=Dictionary(Font=Dictionary(F1=font)))
        words = b"q /Fm0 Do Q"
    page.Resources = resources
    page.Contents = pdf.make_stream(b"q 612 0 0 792 0 0 cm /Im0 Do Q\n" + words + b"\n" + extra)
    pdf.save(path)
    return path


def plan_of(path):
    return needs_ocr(ingest(path), path)


# An invisible layer down the top half of a page image, and ink under it that no character
# covers: a page whose layer was not found would be a textless band.
LAYER = [(72, 100 + 40 * i, 12, "Recognized words of an old layer", 3) for i in range(8)]
UNDER = [(72, 600, 540, 620)]


@pytest.mark.parametrize("extra, form", [([], False), ([(300, 760, 10, "iii", 0)], False),
                                         ([], True)], ids=["layer", "folio", "form-xobject"])
def test_a_readable_invisible_layer_over_a_page_image_is_kept(tmp_path, extra, form):
    path = image_pdf(tmp_path / "a.pdf", LAYER + extra, marks=UNDER, form=form)
    assert ingest(path).pages[0].kind is PageKind.MIXED
    assert plan_of(path).pages == {}
    visible = image_pdf(tmp_path / "b.pdf", [line[:4] + (0,) for line in LAYER], marks=UNDER)
    assert plan_of(visible).pages[1].reason == "textless-band"


def test_a_tagged_document_has_no_textless_band(tmp_path):
    # OCRmyPDF writes no tag tree: OCR on one page would strip the whole document's tags.
    path = image_pdf(tmp_path / "a.pdf", [(72, 30, 24, "Committee Report Title", 0)],
                     marks=[(72, 200, 540, 220)])
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        pdf.Root.StructTreeRoot = pdf.make_indirect(Dictionary(Type=Name.StructTreeRoot))
        pdf.save(path)
    assert plan_of(path).pages == {}


def scan_plan(*pages):
    return OcrPlan({n: OcrPage("no-text", "redo") for n in pages})


def test_needs_ocr_picks_scanned_and_poor_mixed(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", ["text", "scan", "scan+text"])
    doc = ingest(path)
    assert [p.kind for p in doc.pages] == [PageKind.BORN_DIGITAL, PageKind.SCANNED,
                                           PageKind.MIXED]
    # make_pdf's page image is black: the band under page 3's one line holds ink and no text.
    plan = needs_ocr(doc, path)
    assert plan.pages[2] == OcrPage("no-text", "redo")
    assert (plan.pages[3].reason, sorted(plan.pages)) == ("textless-band", [2, 3])


def test_ocr_pages_stamps_text_on_the_requested_pages_only(scans):
    runner = FakeRunner()
    result = ocr_pages(scans, scan_plan(2, 4), runner, langs=("eng", "por"))
    assert runner.calls == [([2, 4], ("eng", "por"))]
    assert (result.attempted, result.done, result.failed) == ([2, 4], [2, 4], {})
    assert result.runner == "fake"
    assert "Recognized words" in page_text(scans, 2)
    assert "Recognized words" in page_text(scans, 4)
    assert "Recognized words" not in page_text(scans, 1)
    assert not scans.with_suffix(".ocr.tmp").exists()


def test_ocr_pages_without_a_runner_writes_nothing(scans):
    before = scans.read_bytes()
    result = ocr_pages(scans, scan_plan(2, 4), None)
    assert (result.attempted, result.done, result.failed) == ([2, 4], [], {})
    assert result.runner == "none"
    assert scans.read_bytes() == before
    assert not scans.with_suffix(".ocr.tmp").exists()


def test_ocr_pages_failure_is_all_or_nothing(scans):
    before = scans.read_bytes()
    result = ocr_pages(scans, scan_plan(2, 4), BrokenRunner())
    assert result.done == []
    assert result.attempted == [2, 4]
    assert list(result.failed) == [0]
    assert "engine crashed" in result.failed[0]
    assert scans.read_bytes() == before
    assert not scans.with_suffix(".ocr.tmp").exists()


class SlowRunner(FakeRunner):
    """Grades its pages, but is stopped at its time limit on `slow`: as OCRmyPDF does, it writes
    those with no text and reports success."""
    grades = True

    def __init__(self, *slow):
        super().__init__()
        self.slow = slow

    def run(self, src, dst, plan, langs, evidence):
        read = {n: page for n, page in plan.pages.items() if n not in self.slow}
        super().run(src, dst, OcrPlan(read), langs, evidence)
        for n in [*plan.pages, *plan.keep]:
            if n in self.slow:
                grade = ocr_trust.PageGrade(n, "redo", (2550, 3300), (), timed_out=True)
                (evidence / f"{n}.json").write_text(json.dumps(grade.to_dict()))
            else:
                write_grade(evidence, n, "redo")


def test_a_page_ocr_ran_out_of_time_on_is_listed_and_the_others_keep_their_text(scans):
    doc = ingest(scans)
    result = ocr_pages(scans, scan_plan(2, 4), SlowRunner(4))
    assert (result.done, list(result.failed)) == ([2], [4])
    assert "Recognized words" in page_text(scans, 2)
    record(doc, result)
    facts = {p.number: [(f.code, f.detail) for f in p.facts if f.code.startswith("ocr-")] for p in doc.pages}
    assert [code for code, _ in facts[2]] == ["ocr-page"]
    assert facts[4] == [("ocr-missing", "OCR ran out of time on this page, so its text was not read")]


def test_a_kept_text_layer_is_not_graded_by_a_reading_that_never_finished(scans):
    result = ocr_pages(scans, OcrPlan({2: OcrPage("no-text", "redo")}, keep=(3,)), SlowRunner(3))
    assert (result.done, list(result.failed)) == ([2], [3])
    assert sorted(ocr_trust.read_sidecar(scans).pages) == [2]


@pytest.mark.parametrize("words, stopped, timed_out", [
    ("", True, True), ("", False, False),   # a blank page is read in seconds
    ("<span class='ocrx_word' id='w1' title='bbox 10 10 60 30; x_wconf 95'>Name</span>", True, False)])
def test_only_a_page_with_no_word_after_the_whole_time_limit_was_not_read(tmp_path, words, stopped, timed_out):
    image, hocr = tmp_path / "p.png", tmp_path / "000001_ocr_hocr.hocr"
    Image.new("RGB", (200, 100), "white").save(image)
    hocr.write_text(f"<html><body><div class='ocr_page'><span class='ocr_line' title='bbox 10 10 60 30'>{words}</span></div></body></html>")
    grade = ocr_trust.grade_page(image, hocr, "redo", tmp_path, drop=False, stopped=stopped)
    assert grade.timed_out is timed_out
    assert ocr_trust.read_evidence(tmp_path / "1.json") == grade


BOTH = OcrPlan({1: OcrPage("unreadable-text", "force"), 3: OcrPage("no-text", "redo"),
                4: OcrPage("unreadable-text", "redo"), 5: OcrPage("textless-band", "redo")})


def ocrmypdf_module(monkeypatch, module):
    """Install `module` as the importable ocrmypdf, or make it not importable when None."""
    real = importlib.import_module

    def import_module(name, *args, **kwargs):
        if name != "ocrmypdf":
            return real(name, *args, **kwargs)
        if module is None:
            raise ImportError(name)
        return module

    monkeypatch.setattr(importlib, "import_module", import_module)


def test_ocrmypdf_runner_uses_the_module_force_first_then_redo(monkeypatch, tmp_path):
    calls = []

    class FakeModule:
        @staticmethod
        def ocr(src, dst, **kwargs):
            calls.append((src, dst, kwargs))
            dst.write_bytes(b"%PDF")
            return 0

    ocrmypdf_module(monkeypatch, FakeModule)
    src, dst = tmp_path / "a.pdf", tmp_path / "b.pdf"
    OcrmypdfRunner().run(src, dst, BOTH, ("eng", "por"), tmp_path)
    middle = tmp_path / "b.force.tmp"
    common = {"pdf_renderer": "fpdf2", "output_type": "pdf", "language": "eng+por",
              "progress_bar": False, "plugins": [OcrmypdfRunner.PLUGIN],
              "reflow_evidence": str(tmp_path), "reflow_drop": "on"}
    assert calls == [(src, middle, {"pages": "1", "force_ocr": True, **common}),
                     (middle, dst, {"pages": "3-5", "redo_ocr": True, **common})]
    assert not middle.exists()


@pytest.mark.parametrize("already, expected", [(None, "1"), ("3", "3")])
def test_an_ocrmypdf_pass_gives_tesseract_one_thread_unless_a_limit_is_set(
        monkeypatch, tmp_path, already, expected):
    # OCRmyPDF reads OMP_THREAD_LIMIT when it plans a run, and its tesseract processes inherit
    # it: the binary is run with the environment the pass leaves.
    seen = []
    monkeypatch.setattr(subprocess, "run",
                        lambda command, **kw: seen.append(kw.get("env", os.environ).get("OMP_THREAD_LIMIT")))
    if already is None:
        monkeypatch.delenv("OMP_THREAD_LIMIT", raising=False)
    else:
        monkeypatch.setenv("OMP_THREAD_LIMIT", already)
    OcrmypdfRunner._pass(None, "ocrmypdf", tmp_path / "a.pdf", tmp_path / "b.pdf", "force", "1",
                         "eng", tmp_path)
    assert seen == [expected]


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


# End to end through reflow.prepare, with OcrmypdfRunner driving a fake ocrmypdf module that
# stamps "<mode> words" onto the pages of each pass.

def _spec_pages(spec):
    out = []
    for part in spec.split(","):
        first, _, last = part.partition("-")
        out += range(int(first), int(last or first) + 1)
    return out


class StampingModule:
    """A stand-in for the ocrmypdf module: copies src to dst with "<mode> words" stamped on the
    pages of the pass, raises `fail` on the pass of that mode, or returns the exit code 4
    (an invalid output PDF, which ocrmypdf.ocr returns) after writing it on the `reject` pass."""

    def __init__(self, fail=None, error=RuntimeError("redo crashed"), reject=None):
        self.calls, self.fail, self.error, self.reject = [], fail, error, reject

    def ocr(self, src, dst, *, pages, **kwargs):
        mode = "force" if kwargs.get("force_ocr") else "redo"
        self.calls.append((Path(src), Path(dst), mode, pages))
        if mode == self.fail:
            raise self.error
        FakeRunner(f"{mode} words").run(src, dst, scan_plan(*_spec_pages(pages)), (), None)
        for n in _spec_pages(pages):     # what the grading plugin writes (ingest.ocr_trust)
            write_grade(Path(kwargs["reflow_evidence"]), n, mode, f"{mode} words")
        return 4 if mode == self.reject else 0


def merge(path, parts):
    out = pikepdf.new()
    for part in parts:
        with pikepdf.open(part) as pdf:
            out.pages.extend(pdf.pages)
    out.save(path)
    return path


TITLE = (72, 30, 24, "Committee Report Title", 0)
BODY = (72, 400, 12, "A line of the letter body", 0)


@pytest.fixture
def planned(tmp_path):
    """Page 1 unreadable-text/force, 2 no-text/redo, 3 a kept invisible layer (not in the plan),
    4 textless-band/redo with two bands."""
    parts = [image_pdf(tmp_path / "p1.pdf", [(72, 100, 12, "ab 12345 67890 #%& 1234 5678 99", 0)]),
             image_pdf(tmp_path / "p2.pdf", marks=[(72, 200, 540, 220)]),
             image_pdf(tmp_path / "p3.pdf", LAYER, marks=UNDER),
             image_pdf(tmp_path / "p4.pdf", [TITLE, BODY],
                       marks=[(72, 200, 540, 220), (72, 600, 540, 620)])]
    return merge(tmp_path / "planned.pdf", parts)


def prepare_with(monkeypatch, tmp_path, pdf, module=None, ocr="auto"):
    """reflow.prepare with OcrmypdfRunner over `module` (no runner when None); returns the Run
    and the working copy's bytes just before OCR."""
    from reflow import prepare as prepare_module
    from reflow.run import Options, Workers

    ocrmypdf_module(monkeypatch, module)
    monkeypatch.setattr(prepare_module, "make_runner",
                        lambda name: OcrmypdfRunner() if module is not None else None)
    before = {}
    real = prepare_module.ocr_pages

    def spy(working, plan, runner, *args):
        before["bytes"], before["plan"] = working.read_bytes(), plan
        return real(working, plan, runner, *args)

    monkeypatch.setattr(prepare_module, "ocr_pages", spy)
    stage = tmp_path / "stage"
    stage.mkdir()
    run = prepare_module.prepare(pdf, stage, Options(ocr=ocr), Workers.serial())
    return run, before


def page_facts(run, n):
    return [f for f in run.doc.pages[n - 1].facts]


def test_prepare_runs_force_then_redo_on_the_force_output(monkeypatch, tmp_path, planned):
    module = StampingModule()
    run, _ = prepare_with(monkeypatch, tmp_path, planned, module)
    # Page 3's own layer is kept: a pass of its own reads it for its grades only.
    assert [(mode, pages) for _, _, mode, pages in module.calls] == [
        ("force", "1"), ("redo", "2,4"), ("redo", "3")]
    assert not any(dst.exists() for _, dst, _, _ in module.calls)   # no pass leaves its file
    assert "force words" in page_text(run.working, 1)   # the redo pass kept the forced page
    assert "redo words" in page_text(run.working, 2)
    assert run.ocr.done == [1, 2, 4] and run.ocr.failed == {}
    expected = {1: ("unreadable-text", "force"), 2: ("no-text", "redo"),
                4: ("textless-band", "redo")}
    bands = [v for box in run.ocr.plan.pages[4].region_boxes for v in box]
    for n, (reason, mode) in expected.items():
        (fact,) = page_facts(run, n)
        assert (fact.code, fact.detail) == ("ocr-page", "text recognized by ocrmypdf")
        assert fact.data == {"reason": reason, "mode": mode,
                             **({"region_boxes": bands} if n == 4 else {})}
    assert page_facts(run, 3) == [] and "redo words" not in page_text(run.working, 3)


def test_a_failing_redo_pass_leaves_the_working_copy_and_flags_by_reason(monkeypatch, tmp_path,
                                                                        planned):
    run, before = prepare_with(monkeypatch, tmp_path, planned, StampingModule(fail="redo"))
    assert run.working.read_bytes() == before["bytes"]
    assert run.ocr.done == [] and "redo crashed" in run.ocr.failed[0]
    codes = {n: [f.code for f in page_facts(run, n)] for n in (1, 2, 3, 4)}
    assert codes == {1: ["ocr-missing"], 2: ["ocr-missing"], 3: [], 4: ["ocr-band-missing"]}
    (band,) = page_facts(run, 4)
    assert band.data["region_boxes"] == [v for box in run.ocr.plan.pages[4].region_boxes
                                         for v in box]
    assert [f.code for f in run.doc.root.facts if f.code == "ocr-doc"] == ["ocr-doc"]
    assert sorted(p.name for p in run.working.parent.iterdir()
                  if p.suffix == ".tmp" or ".tmp" in p.name) == []


def test_an_output_ocrmypdf_returns_as_invalid_leaves_the_working_copy(monkeypatch, tmp_path,
                                                                       planned):
    run, before = prepare_with(monkeypatch, tmp_path, planned, StampingModule(reject="redo"))
    assert run.working.read_bytes() == before["bytes"]
    assert run.ocr.done == [] and run.ocr.failed[0].startswith("RuntimeError: ocrmypdf exited 4")


def test_a_photo_under_a_title_is_redone_and_keeps_its_title(monkeypatch, tmp_path):
    module = StampingModule()
    pdf = image_pdf(tmp_path / "a.pdf", [(72, 20, 24, "Annual Report Title", 0)], photo=True)
    run, _ = prepare_with(monkeypatch, tmp_path, pdf, module)
    assert [(mode, pages) for _, _, mode, pages in module.calls] == [("redo", "1")]
    assert run.ocr.plan.pages[1].reason == "textless-band"
    text = page_text(run.working, 1)
    assert "Annual Report Title" in text and "redo words" in text


# --------------------------------------------------------------------------- render order


