"""The base install (no extras) declares every third-party package the converter imports."""

from __future__ import annotations

import ast
import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path

import pikepdf
from pikepdf import Dictionary, Name

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src" / "reflow"

# Import name -> distribution name, where they differ.
DISTRIBUTION = {"PIL": "pillow", "pypdfium2": "pypdfium2"}

# Packages pdfplumber requires, imported directly where the converter reads pdfminer's objects.
VIA_PDFPLUMBER = {"pdfminer"}


def _declared() -> set[str]:
    dependencies = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["dependencies"]
    return {re.split(r"[<>=!~\[ ;]", d, maxsplit=1)[0].lower().replace("_", "-") for d in dependencies}


def _top_level_imports(path: Path) -> set[str]:
    """Names imported at module level, outside `if`/`try` and function bodies."""
    names: set[str] = set()
    for node in ast.parse(path.read_text()).body:
        if isinstance(node, ast.Import):
            names.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names.add(node.module.split(".")[0])
    return names


def test_base_dependencies_cover_the_converter_imports():
    declared = _declared()
    needed = set()
    for path in SRC.rglob("*.py"):
        for name in _top_level_imports(path):
            if name in sys.stdlib_module_names or name == "reflow" or name in VIA_PDFPLUMBER:
                continue
            needed.add(DISTRIBUTION.get(name, name).lower().replace("_", "-"))
    assert needed - declared == set()


_CONVERT_WITHOUT_NUMPY = """
import sys
sys.modules["numpy"] = None   # importing it now raises ImportError
from reflow.cli import app
app(["convert", sys.argv[1], "-o", sys.argv[2], "--ocr", "none", "--jobs", "1"])
"""


def test_a_conversion_runs_without_numpy(tmp_path):
    # numpy is a development dependency only, and a call such as pypdfium2's `to_numpy()` loads it
    # with no import of ours to show for it. The page has what used it: a ruled table with shaded
    # cells (extract.grid) and white text that only a render shows to be hidden (extract.text).
    pdf = pikepdf.new()
    page = pdf.add_blank_page(page_size=(612, 792))
    font = pdf.make_indirect(Dictionary(Type=Name.Font, Subtype=Name.Type1,
                                        BaseFont=Name.Helvetica))
    page.Resources = Dictionary(Font=Dictionary(F1=font))
    ops = ["0.9 g 100 550 150 50 re f 105 555 140 40 re f",
           *(f"{x} 500 m {x} 600 l S" for x in (100, 250, 400)),
           *(f"100 {y} m 400 {y} l S" for y in (500, 550, 600)),
           *(f"BT 0 g /F1 10 Tf {x} {y} Td ({word}) Tj ET" for x, y, word in (
               (110, 570, "Name"), (260, 570, "Value"), (110, 520, "Alpha"), (260, 520, "Beta"))),
           "BT 1 g /F1 10 Tf 72 300 Td (Quartz) Tj ET"]
    page.Contents = pdf.make_stream("\n".join(ops).encode("ascii"))
    pdf.save(tmp_path / "in.pdf")
    done = subprocess.run(
        [sys.executable, "-c", _CONVERT_WITHOUT_NUMPY, str(tmp_path / "in.pdf"),
         str(tmp_path / "out")],
        env={**os.environ, "PYTHONPATH": str(ROOT / "src")}, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    html = "".join(p.read_text() for p in (tmp_path / "out").rglob("*.html"))
    assert "<table" in html and "Alpha" in html and "Quartz" not in html
