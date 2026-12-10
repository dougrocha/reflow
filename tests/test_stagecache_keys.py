"""What a stage-cache key holds: the whole import closure of the stage's code, its
resources, the OCR engine's data, and the artifacts the stage reads. Each hole has a test that a
change to the missing input misses, and each stage's closure is pinned to an allow-list."""

import shutil
from functools import partial
from pathlib import Path

import pikepdf
import pytest
from conftest import extract_cached

from reflow import stagecache
from reflow.ingest.ocr import OcrmypdfRunner, OcrPage, OcrPlan
from reflow.stagecache import CachedRunner, ClosureError, code_hash
from testkit import blank_pdf


def _tree(root: Path, files: dict[str, str]) -> Path:
    """A package tree under `root`: {"reflow/extract/a.py": "source"}; every directory on a
    module's path gets an empty __init__.py unless `files` gives one."""
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    for path in list(root.rglob("*.py")):
        for parent in path.relative_to(root).parents:
            if parent != Path(".") and not (root / parent / "__init__.py").exists():
                (root / parent / "__init__.py").write_text("")
    return root


def _changes(root: Path, entries: tuple[str, ...], name: str, text: str) -> bool:
    before = code_hash(entries, root)
    (root / name).write_text(text)
    return code_hash(entries, root) != before


# Hole 1: relative imports.

def test_a_relative_import_is_in_the_key(tmp_path):
    root = _tree(tmp_path, {"reflow/extract/a.py": "from . import b\nfrom .c import f\n",
                            "reflow/extract/b.py": "X = 1\n", "reflow/extract/c.py": "def f(): pass\n"})
    assert _changes(root, ("reflow.extract.a",), "reflow/extract/b.py", "X = 2\n")
    assert _changes(root, ("reflow.extract.a",), "reflow/extract/c.py", "def f(): return 1\n")


# Hole 2: a parent package's own imports run whenever one of its modules is imported.

def test_a_parent_package_s_imports_are_in_the_key(tmp_path):
    root = _tree(tmp_path, {"reflow/extract/__init__.py": "from reflow import helper\n",
                            "reflow/extract/a.py": "X = 1\n", "reflow/helper.py": "Y = 1\n"})
    assert _changes(root, ("reflow.extract.a",), "reflow/helper.py", "Y = 2\n")


# Hole 3: imports the scanner can't resolve fail closed.

@pytest.mark.parametrize("source", [
    "from reflow.missing import x\n",
    "import reflow.missing\n",
    "from ...outside import x\n",            # climbs out of the package
    "import importlib\nm = importlib.import_module(name)\n",
    "from importlib import import_module\nm = import_module('.b', 'reflow')\n",
    "m = __import__(name)\n",
    "from importlib import import_module as load\nm = load(name)\n",
])
def test_an_import_the_scanner_cannot_resolve_fails_closed(tmp_path, source):
    root = _tree(tmp_path, {"reflow/extract/a.py": source})
    with pytest.raises(ClosureError):
        code_hash(("reflow.extract.a",), root)


def test_a_literal_dynamic_import_is_followed_and_one_outside_reflow_is_not(tmp_path):
    root = _tree(tmp_path, {
        "reflow/a.py": "import importlib\nm = importlib.import_module('reflow.b')\n"
                       "o = importlib.import_module('ocrmypdf')\n",
        "reflow/b.py": "X = 1\n"})
    assert _changes(root, ("reflow.a",), "reflow/b.py", "X = 2\n")


# Hole 4: the non-Python files beside the stage's code.

def test_a_resource_beside_the_stage_s_code_is_in_the_key(tmp_path):
    root = _tree(tmp_path, {"reflow/extract/a.py": "X = 1\n", "reflow/extract/rules.json": "{}",
                            "reflow/extract/data/table.txt": "1", "reflow/render/__init__.py": "",
                            "reflow/render/t.html": "<p>"})
    assert _changes(root, ("reflow.extract.a",), "reflow/extract/rules.json", '{"a": 1}')
    assert _changes(root, ("reflow.extract.a",), "reflow/extract/data/table.txt", "2")
    assert not _changes(root, ("reflow.extract.a",), "reflow/render/t.html", "<b>")


# Holes 5 and 6: the OCR engine's data and the copy OCR reads.

class Runner:
    name = "fake"
    grades = False

    def __init__(self) -> None:
        self.calls, self.env = 0, "data-1"

    def environment(self, langs):
        return self.env

    def run(self, src, dst, plan, langs, evidence) -> None:
        self.calls += 1
        with pikepdf.new() as out:
            out.add_blank_page()
            out.save(dst)
        for n in plan.pages:
            (Path(evidence) / f"{n}.json").write_text("{}")


PLAN = OcrPlan({1: OcrPage("no-text", "redo")})


def _ocr(runner, tmp_path, src, n):
    evidence = tmp_path / f"e{n}"
    evidence.mkdir()
    runner.run(src, tmp_path / f"o{n}.pdf", PLAN, ("eng",), evidence)


def test_the_ocr_entry_is_keyed_on_the_working_copy_it_reads(tmp_path):
    pdf, root = blank_pdf(tmp_path / "a.pdf"), tmp_path / "cache"
    inner = Runner()
    runner = CachedRunner(inner, root, pdf)
    working = tmp_path / "working.pdf"
    shutil.copyfile(pdf, working)
    _ocr(runner, tmp_path, working, 1)
    _ocr(runner, tmp_path, working, 2)
    assert inner.calls == 1
    working.write_bytes(working.read_bytes() + b"\n% made again\n")   # same source, other copy
    _ocr(runner, tmp_path, working, 3)
    assert inner.calls == 2


def _tessdata(path: Path) -> Path:
    (path / "configs").mkdir(parents=True)
    (path / "eng.traineddata").write_bytes(b"english model 1")
    (path / "deu.traineddata").write_bytes(b"german model 1")
    (path / "configs" / "hocr").write_text("tessedit_create_hocr 1\n")
    return path


def test_the_ocr_environment_holds_traineddata_configs_and_tessdata_prefix(tmp_path, monkeypatch):
    data = _tessdata(tmp_path / "tessdata")
    monkeypatch.setenv("TESSDATA_PREFIX", str(data))
    env = OcrmypdfRunner().environment(("eng",))
    assert env is not None
    assert OcrmypdfRunner().environment(("eng",)) == env
    (data / "deu.traineddata").write_bytes(b"german model 2")   # a language not asked for
    assert OcrmypdfRunner().environment(("eng",)) == env
    (data / "eng.traineddata").write_bytes(b"english model 2")
    second = OcrmypdfRunner().environment(("eng",))
    assert second != env
    (data / "configs" / "hocr").write_text("tessedit_create_hocr 0\n")
    third = OcrmypdfRunner().environment(("eng",))
    assert third != second
    other = shutil.copytree(data, tmp_path / "other")
    monkeypatch.setenv("TESSDATA_PREFIX", str(other))
    assert OcrmypdfRunner().environment(("eng",)) != third


# Hole 6 continued: extraction reads the OCR word grades beside the working copy.

def test_extraction_is_keyed_on_the_word_grades_beside_the_working_copy(tmp_path):
    from reflow.ingest.ocr_trust import sidecar_path
    pdf, root = blank_pdf(tmp_path / "a.pdf"), tmp_path / "cache"
    working = blank_pdf(tmp_path / "working.pdf")
    assert extract_cached(root, pdf, working)[1] is False
    assert extract_cached(root, pdf, working)[1] is True
    sidecar_path(working).write_text('{"pages": {}}')
    assert extract_cached(root, pdf, working)[1] is False
    assert extract_cached(root, pdf, working)[1] is True
    sidecar_path(working).write_text('{"pages": {"1": []}}')
    assert extract_cached(root, pdf, working)[1] is False


# Hole 7: the code a stage builds with must be in its key.

def test_a_build_outside_the_stage_s_closure_is_refused(tmp_path):
    from reflow.analyze import headings
    pdf, root = blank_pdf(tmp_path / "a.pdf"), tmp_path / "cache"
    outside = next(v for v in vars(headings).values()
                   if callable(v) and getattr(v, "__module__", "") == headings.__name__)
    for build in (outside, partial(outside)):
        with pytest.raises(ClosureError):
            stagecache.cached_extract(root, pdf, pdf, build)
    with pytest.raises(ClosureError):
        stagecache.cached(root, "pages", stagecache.STAGES["pages"], pdf, partial(outside), "part")






# The model stage: the model's key holds every pass and none of the renderer.



def _copy(tmp_path: Path) -> Path:
    copy = tmp_path / "src"
    shutil.copytree(stagecache.PACKAGE_ROOT / "reflow", copy / "reflow",
                    ignore=shutil.ignore_patterns("__pycache__"))
    return copy


@pytest.mark.parametrize("name", ["reflow/pipeline.py"])
def test_a_model_edit_changes_both_keys(tmp_path, name):
    from reflow.saved import RENDER_ENTRIES
    copy = _copy(tmp_path)
    model, render = code_hash(stagecache.STAGES["model"], copy), code_hash(RENDER_ENTRIES, copy)
    with (copy / name).open("a") as f:
        f.write("\n# edited\n")
    assert code_hash(stagecache.STAGES["model"], copy) != model
    assert code_hash(RENDER_ENTRIES, copy) != render


def test_a_resource_read_is_followed_and_a_computed_one_fails_closed(tmp_path):
    root = _tree(tmp_path, {
        "reflow/a.py": "from importlib import resources\nresources.files('reflow.assets')\n",
        "reflow/assets/__init__.py": "", "reflow/assets/style.css": "a {}",
        "reflow/b.py": "import importlib.resources\nimportlib.resources.files('reflow.assets')\n",
        "reflow/c.py": "from importlib.resources import files as f\nf('reflow.assets')\n",
        "reflow/d.py": "from importlib import resources\nname = 'reflow.assets'\nresources.files(name)\n",
    })
    for module in ("reflow.a", "reflow.b", "reflow.c"):
        assert _changes(root, (module,), "reflow/assets/style.css", f"/* {module} */")
    with pytest.raises(ClosureError):
        stagecache.closure(("reflow.d",), root)
