"""The opt-in stage cache: hits, invalidation by stage code, and corrupt entries."""

from pathlib import Path

import pikepdf

from reflow import stagecache
from reflow.stagecache import CachedRunner, code_hash, load_extract, save_extract


def _pdf(path: Path, pages: int = 1) -> Path:
    with pikepdf.new() as pdf:
        for _ in range(pages):
            pdf.add_blank_page()
        pdf.save(path)
    return path


class FakeRunner:
    name = "fake"

    def __init__(self) -> None:
        self.calls = 0

    def run(self, src, dst, pages, langs) -> None:
        self.calls += 1
        _pdf(Path(dst), 2)


def test_extract_hit_and_miss(tmp_path):
    pdf, root = _pdf(tmp_path / "a.pdf"), tmp_path / "cache"
    assert load_extract(root, pdf, "none", []) is None
    save_extract(root, pdf, "none", [], ([1, 2], {0: []}))
    assert load_extract(root, pdf, "none", []) == ([1, 2], {0: []})
    assert load_extract(root, pdf, "ocrmypdf", [3]) is None   # other OCR outcome
    other = _pdf(tmp_path / "b.pdf", 2)
    assert load_extract(root, other, "none", []) is None      # other PDF bytes


def test_extract_invalidated_by_extract_code(tmp_path, monkeypatch):
    pdf, root = _pdf(tmp_path / "a.pdf"), tmp_path / "cache"
    save_extract(root, pdf, "none", [], "value")
    monkeypatch.setattr(stagecache, "code_hash", lambda entries, root=None: "changed")
    assert load_extract(root, pdf, "none", []) is None


def test_extract_code_hash_ignores_analysis_but_sees_extraction(tmp_path):
    pkg = tmp_path / "reflow"
    (pkg / "extract").mkdir(parents=True)
    (pkg / "analyze").mkdir()
    for d in (pkg, pkg / "extract", pkg / "analyze"):
        (d / "__init__.py").write_text("")
    (pkg / "extract" / "a.py").write_text("from reflow.extract import b\n")
    (pkg / "extract" / "b.py").write_text("X = 1\n")
    (pkg / "analyze" / "c.py").write_text("Y = 1\n")
    before = code_hash(("reflow.extract.a",), tmp_path)
    (pkg / "analyze" / "c.py").write_text("Y = 2\n")
    assert code_hash(("reflow.extract.a",), tmp_path) == before
    (pkg / "extract" / "b.py").write_text("X = 2\n")
    assert code_hash(("reflow.extract.a",), tmp_path) != before


def test_real_stage_closure_excludes_analysis_and_render():
    names = {p.relative_to(stagecache.PACKAGE_ROOT).as_posix() for p in
             stagecache.closure(stagecache.EXTRACT_ENTRIES)}
    assert "reflow/extract/parallel.py" in names
    assert not {n for n in names if n.startswith(("reflow/analyze/engine", "reflow/analyze/headings", "reflow/render"))}


def test_corrupt_extract_entry_is_ignored(tmp_path):
    pdf, root = _pdf(tmp_path / "a.pdf"), tmp_path / "cache"
    save_extract(root, pdf, "none", [], "value")
    entry = stagecache._extract_entry(root, pdf, "none", [])
    entry.write_bytes(entry.read_bytes()[:5])   # truncated
    assert load_extract(root, pdf, "none", []) is None
    assert not entry.exists()
    entry.write_bytes(b"not a pickle")
    assert load_extract(root, pdf, "none", []) is None


def test_partial_temp_files_are_not_entries(tmp_path):
    pdf, root = _pdf(tmp_path / "a.pdf"), tmp_path / "cache"
    save_extract(root, pdf, "none", [], "value")
    entry = stagecache._extract_entry(root, pdf, "none", [])
    assert not [p for p in entry.parent.iterdir() if p.name.startswith(".")]


def test_ocr_runner_hit_and_corrupt_entry(tmp_path):
    pdf, root = _pdf(tmp_path / "a.pdf"), tmp_path / "cache"
    inner = FakeRunner()
    runner = CachedRunner(inner, root, pdf)
    runner.run(pdf, tmp_path / "o1.pdf", [1], ("eng",))
    runner.run(pdf, tmp_path / "o2.pdf", [1], ("eng",))
    assert inner.calls == 1
    with pikepdf.open(tmp_path / "o2.pdf") as out:
        assert len(out.pages) == 2
    runner.run(pdf, tmp_path / "o3.pdf", [1], ("deu",))   # other languages
    assert inner.calls == 2
    for entry in [p for p in (root / "ocr").rglob("*") if p.is_file()]:
        entry.write_bytes(b"garbage")
    runner.run(pdf, tmp_path / "o4.pdf", [1], ("eng",))   # corrupt entries are redone
    assert inner.calls == 3
    with pikepdf.open(tmp_path / "o4.pdf"):
        pass
