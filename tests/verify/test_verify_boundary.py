"""verify must not depend on the converter: it is the check on the converter, and a check that
shares the converter's reading shares its mistakes. The closure of every module of reflow.verify,
by the stage cache's own import walker, holds nothing of the converter, and a fresh interpreter
that imports verify never loads it."""

import subprocess
import sys
from pathlib import Path

from reflow import stagecache

ROOT = Path(__file__).resolve().parents[2]
SRC = stagecache.PACKAGE_ROOT
PACKAGE = SRC / "reflow"
FORBIDDEN_DIRS = ("analyze", "extract", "render")
FORBIDDEN_MODULES = ("convert.py", "pipeline.py")


def verify_modules(package: Path = PACKAGE) -> tuple[str, ...]:
    return tuple("reflow.verify." + p.stem for p in sorted((package / "verify").glob("*.py"))
                 if p.stem != "__init__")


def reached(root: Path = SRC) -> set[str]:
    """The files of reflow that reflow.verify and each of its modules import, transitively,
    relative to the package."""
    files = stagecache.closure(("reflow.verify", *verify_modules(root / "reflow")), root)
    return {str(f.relative_to(root / "reflow")) for f in files}


def violations(names: set[str]) -> list[str]:
    return sorted(n for n in names
                  if n.split("/")[0] in FORBIDDEN_DIRS or n in FORBIDDEN_MODULES)


def test_there_are_modules_to_walk():
    assert {"reflow.verify.core", "reflow.verify.run", "reflow.verify.candidate"} \
        <= set(verify_modules())


def test_the_import_closure_holds_no_converter_module():
    assert violations(reached()) == []


def test_the_walk_sees_a_converter_import_when_there_is_one(tmp_path):
    """The check is not vacuous: a verify module that imports the converter, through a module that
    does not look like it, is caught."""
    package = tmp_path / "reflow"
    (package / "verify").mkdir(parents=True)
    (package / "analyze").mkdir()
    for init in (package / "__init__.py", package / "verify/__init__.py", package / "analyze/__init__.py"):
        init.write_text("")
    (package / "analyze/headings.py").write_text("")
    (package / "helper.py").write_text("def f():\n    from reflow.analyze import headings\n")
    (package / "verify/core.py").write_text("from reflow import helper\n")
    assert violations(reached(tmp_path)) == ["analyze/__init__.py", "analyze/headings.py"]


def test_the_closure_is_small_and_known():
    """What verify may reach: itself, the shared worker budget, tesseract's data and the OCR
    witness (and the plain data classes and file hash that those import)."""
    allowed = {"__init__.py", "budget.py", "tessdata.py", "identity.py", "model.py",
               "ingest/__init__.py", "ingest/witness.py"}
    extra = {n for n in reached() if not n.startswith("verify/") and n not in allowed}
    assert extra == set(), f"new dependency of reflow.verify: {sorted(extra)}"


def test_a_fresh_interpreter_loads_no_converter_module():
    code = ("import sys\n"
            "import reflow.verify.run, reflow.verify.report, reflow.verify.core\n"
            "bad = sorted(m for m in sys.modules if m.startswith(('reflow.analyze', 'reflow.extract',"
            " 'reflow.render', 'reflow.convert', 'reflow.pipeline')))\n"
            "print(bad)\n")
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                          env={"PYTHONPATH": str(SRC), "PATH": "/usr/bin:/bin"}, check=True)
    assert done.stdout.strip() == "[]"
