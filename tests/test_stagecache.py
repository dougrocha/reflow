"""The opt-in stage cache: hits, invalidation by stage code, and corrupt entries."""

import json
import shutil
from pathlib import Path

import pikepdf
from conftest import extract_cached
from testkit import blank_pdf

from reflow import identity, stagecache
from reflow.ingest.ocr import OcrPage, OcrPlan
from reflow.stagecache import CachedRunner


class FakeRunner:
    name = "fake"
    grades = False

    def __init__(self) -> None:
        self.calls = 0

    def environment(self, langs):
        return "fake engine data"

    def run(self, src, dst, plan, langs, evidence) -> None:
        self.calls += 1
        blank_pdf(Path(dst), 2)
        for n in plan.pages:   # word evidence, as the grading plugin leaves it
            (Path(evidence) / f"{n}.json").write_text(f'{{"page": {n}, "run": {self.calls}}}')


def test_extract_is_invalidated_by_its_code_and_by_a_package_upgrade(tmp_path, monkeypatch):
    pdf, root = blank_pdf(tmp_path / "a.pdf"), tmp_path / "cache"
    extract_cached(root, pdf, pdf)
    assert extract_cached(root, pdf, pdf)[1] is True
    with monkeypatch.context() as m:
        m.setattr(stagecache, "code_hash", lambda entries, root=None: "changed")
        assert extract_cached(root, pdf, pdf)[1] is False
    assert extract_cached(root, pdf, pdf)[1] is True
    monkeypatch.setattr(identity, "tool_key", lambda: "pdfminer.six=newer")
    assert extract_cached(root, pdf, pdf)[1] is False


PLAN = OcrPlan({1: OcrPage("no-text", "redo")})


def _evidence(tmp_path, name):
    path = tmp_path / name
    path.mkdir()
    return path


def test_ocr_runner_hit_and_corrupt_entry(tmp_path):
    pdf, root = blank_pdf(tmp_path / "a.pdf"), tmp_path / "cache"
    inner = FakeRunner()
    runner = CachedRunner(inner, root, pdf)
    runner.run(pdf, tmp_path / "o1.pdf", PLAN, ("eng",), _evidence(tmp_path, "e1"))
    runner.run(pdf, tmp_path / "o2.pdf", PLAN, ("eng",), _evidence(tmp_path, "e2"))
    assert inner.calls == 1
    with pikepdf.open(tmp_path / "o2.pdf") as out:
        assert len(out.pages) == 2
    runner.run(pdf, tmp_path / "o3.pdf", PLAN, ("deu",), _evidence(tmp_path, "e3"))   # other languages
    assert inner.calls == 2
    for entry in [p for p in (root / "ocr").rglob("working.pdf")]:
        entry.write_bytes(b"garbage")
    runner.run(pdf, tmp_path / "o4.pdf", PLAN, ("eng",), _evidence(tmp_path, "e4"))   # corrupt: redone
    assert inner.calls == 3
    with pikepdf.open(tmp_path / "o4.pdf"):
        pass


def _prepare(pdf: Path, stage: Path, root: Path | None, **extra):
    from reflow.prepare import prepare
    from reflow.run import Options, Workers
    stage.mkdir(parents=True, exist_ok=True)
    return prepare(pdf, stage, Options(ocr="none", stage_cache=root, **extra),
                          Workers.serial())


def test_ingest_keyed_on_bytes_and_name(tmp_path):
    from conftest import make_pdf
    pdf, root = make_pdf(tmp_path / "a.pdf", ["text"]), tmp_path / "cache"
    other = make_pdf(tmp_path / "b.pdf", ["text", "text"])
    assert _prepare(pdf, tmp_path / "s1", root).doc.meta["page_count"] == 1
    assert _prepare(other, tmp_path / "s2", root).doc.meta["page_count"] == 2
    copy = tmp_path / "renamed.pdf"
    copy.write_bytes(pdf.read_bytes())
    assert _prepare(copy, tmp_path / "s3", root).doc.meta["filename"] == "renamed.pdf"
    assert _prepare(pdf, tmp_path / "s4", root).doc.meta["filename"] == "a.pdf"


def test_corrupt_ingest_entries_are_misses(tmp_path):
    from conftest import make_pdf
    pdf, root = make_pdf(tmp_path / "a.pdf", ["text"]), tmp_path / "cache"
    _prepare(pdf, tmp_path / "s1", root)
    (entry,) = [d for d in (root / "ingest").rglob("*") if d.is_dir()
                and (d / "doc.pkl").exists()]
    for damage in (lambda: (entry / "doc.pkl").write_bytes(b"junk"),
                   lambda: (entry / "working.pdf").write_bytes(b"junk"),
                   lambda: (entry / "doc.pkl").unlink()):
        damage()
        run = _prepare(pdf, tmp_path / "s2", root)   # read again, entry rewritten
        assert run.doc.meta["page_count"] == 1
        with pikepdf.open(tmp_path / "s2" / "working.pdf"):
            pass
        assert (entry / "doc.pkl").exists()
        assert _prepare(pdf, tmp_path / "s3", root).doc.meta["page_count"] == 1


def test_ingest_not_cached_with_a_password(tmp_path):
    from conftest import make_pdf
    pdf = make_pdf(tmp_path / "a.pdf", ["text"], password="pw")
    root = tmp_path / "cache"
    _prepare(pdf, tmp_path / "s1", root, password="pw")
    assert not (root / "ingest").exists()


def test_page_reads_are_keyed_by_the_working_copy_they_parse(tmp_path, monkeypatch):
    from conftest import make_tagged_pdf

    from reflow.extract import pagecontent
    from reflow.extract.pagecontent import PageReader
    source, root = make_tagged_pdf(tmp_path / "t.pdf"), tmp_path / "cache"
    parsed = []
    real = pagecontent.read_pages
    monkeypatch.setattr(pagecontent, "read_pages",
                        lambda p, numbers, words=False: parsed.append(Path(p).name)
                        or real(p, numbers, words))
    first = tmp_path / "first.pdf"
    shutil.copyfile(source, first)
    PageReader(first, jobs=1, stage=(root, source)).get([1])
    restored = tmp_path / "restored.pdf"   # from the ingest or OCR entry: the same bytes
    shutil.copyfile(first, restored)
    PageReader(restored, jobs=1, stage=(root, source)).get([1])
    assert parsed == ["first.pdf"]
    redone = tmp_path / "redone.pdf"       # written again: qpdf gives it a fresh /ID
    with pikepdf.open(first) as pdf:
        pdf.save(redone)
    assert redone.read_bytes() != first.read_bytes()
    PageReader(redone, jobs=1, stage=(root, source)).get([1])
    assert parsed == ["first.pdf", "redone.pdf"]


def _published(out: Path) -> tuple[str, str]:
    """(document.json, manifest "v") of a conversion."""
    return (out / "document.json").read_text(), json.loads((out / "manifest.json").read_text())["v"]


def test_an_ocr_run_again_is_never_read_through_an_old_extraction(tmp_path, monkeypatch):
    # OCR output differs from run to run. With the OCR entry gone (eviction goes entry by entry)
    # OCR runs again with the same runner on the same pages; extraction and the page reads must
    # parse the copy it wrote, not hit with the reading of the copy the evicted entry held.
    from conftest import make_pdf
    from test_ocr import FakeRunner as StampingRunner

    from reflow.convert import convert
    pdf, root = make_pdf(tmp_path / "scan.pdf", ["text", "scan"]), tmp_path / "cache"
    runner = StampingRunner("first reading")
    monkeypatch.setattr("reflow.prepare.make_runner", lambda _: runner)
    convert(pdf, tmp_path / "one", page_images=False, stage_cache=root)
    assert "first reading" in _published(tmp_path / "one")[0]
    shutil.rmtree(root / "ocr")
    shutil.rmtree(root / "model")   # else the model it built is rendered again (reflow.saved)
    runner.text = "second reading"
    convert(pdf, tmp_path / "two", page_images=False, stage_cache=root)
    text, _ = _published(tmp_path / "two")
    assert "second reading" in text and "first reading" not in text
    assert runner.calls == [([2], ("eng",))] * 2


def test_cached_and_uncached_conversions_publish_the_same_version(tmp_path, monkeypatch):
    from conftest import make_pdf
    from test_ocr import FakeRunner as StampingRunner

    from reflow.analyze import engine
    from reflow.convert import convert
    pdf, root = make_pdf(tmp_path / "doc.pdf", ["text", "scan", "text"]), tmp_path / "cache"
    monkeypatch.setattr("reflow.prepare.make_runner", lambda _: StampingRunner())
    extracted = []
    real = engine.extract_document
    monkeypatch.setattr(engine, "extract_document",
                        lambda *a, **k: extracted.append(1) or real(*a, **k))
    published = {name: (convert(pdf, tmp_path / name, page_images=False, stage_cache=cache),
                        _published(tmp_path / name))[1]
                 for name, cache in (("off", None), ("cold", root), ("warm", root))}
    assert len(extracted) == 2   # the warm conversion read every stage from the cache
    assert published["off"] == published["cold"] == published["warm"]


