"""scripts/affected and the table in CONTRIBUTING.md that it generates.

The script is the source of truth for which check a change needs. These tests keep CONTRIBUTING.md equal
to its table, give every tracked file a rule, and keep its rules pointing at real files, specs and
check kinds.
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_loader = importlib.machinery.SourceFileLoader("affected", str(ROOT / "scripts/affected"))
_spec = importlib.util.spec_from_loader("affected", _loader)
affected = importlib.util.module_from_spec(_spec)
sys.modules["affected"] = affected
_loader.exec_module(affected)



def test_contributing_md_holds_the_generated_table():
    text = (ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
    begin = text.index(affected.TABLE_BEGIN) + len(affected.TABLE_BEGIN)
    end = text.index(affected.TABLE_END)
    assert text[begin:end].strip() == affected.table(), \
        "CONTRIBUTING.md is out of date: run scripts/affected --write-table"




def test_the_rules_point_at_real_files_checks_and_check_kinds():
    # A rule that names a file, a check or an assertion kind that is gone selects nothing, and
    # says nothing: the review-queue rule went on naming a kind the page checks had dropped.
    import checks  # tests/pages/checks.py, on the path once scripts/affected is loaded

    kinds = {*checks.CHECKS, *checks.DOC_CHECKS, *checks.SHELL_CHECKS}
    stale = [(f.label, k) for f in affected.FEATURES for k in f.kinds if k not in kinds]
    stale += [(f.label, p) for f in affected.FEATURES for p in f.paths if not (ROOT / p).exists()]
    stale += [(f.label, n) for f in affected.FEATURES for n in f.files
              if not (ROOT / "tests/pages" / f"{n}.py").exists()]
    stale += [(a.label, p) for a in affected.AREAS for p in a.files if not (ROOT / p).exists()]
    stale += [(a.label, c) for a in affected.AREAS for c in a.checks if c not in affected.CHECKS]
    # The Markdown rule names files that must not be there, so it may match nothing.
    stale += [(a.label, g) for a in affected.AREAS for g in a.globs
              if g not in affected.MARKDOWN and not any(ROOT.glob(g))]
    assert stale == []


def test_the_markdown_check_fails_on_markdown_other_than_the_root_readme(monkeypatch, tmp_path):
    import subprocess

    def run(*args):
        subprocess.run(["git", "-C", str(tmp_path), *args], check=True, capture_output=True)

    run("init", "-q")
    (tmp_path / "README.md").write_text("reflow\n")
    (tmp_path / "web").mkdir()
    (tmp_path / "web/README.md").write_text("the site\n")
    (tmp_path / "notes.mdx").write_text("draft\n")
    (tmp_path / "gone.md").write_text("old\n")
    run("add", "README.md", "web/README.md", "gone.md")
    (tmp_path / "gone.md").unlink()   # deleted, not yet committed
    monkeypatch.setattr(affected, "REPO", tmp_path)
    assert affected.stray_markdown() == ["notes.mdx", "web/README.md"]
    assert affected.main(["--markdown"]) == 1
    (tmp_path / "notes.mdx").unlink()
    run("rm", "-q", "--cached", "web/README.md")
    (tmp_path / "web/README.md").unlink()
    assert affected.stray_markdown() == []
    assert affected.main(["--markdown"]) == 0
    # Any Markdown file, wherever it is, runs the check.
    for path in ("README.md", "tests/pages/README.md", "verify/parallel-conversion/notes.md",
                 "web/src/app/page.mdx"):
        assert affected.area_of(path).checks == ("markdown",), path


def test_a_file_with_tests_of_its_own_runs_them():
    # Each of these once ran a check that left its own tests out: a script that fell to the last
    # scripts/** rule ran none, a web script's test sits outside `bun test src`, and the
    # transcript stylesheet is read by a Python test and by the site's sanitizer test.
    unit = "PY -m pytest -o pythonpath=src -q"
    for path, needed in (("scripts/checkout.py", [unit]),
                         ("scripts/benchlib.py", ["tests/test_benchlib.py"]),
                         ("scripts/select_heldout.py", ["tests/test_select_heldout.py"]),
                         ("web/scripts/a11y-check.ts", ["bun test scripts"]),
                         ("web/scripts/crossing/verdict.ts", ["bun test scripts"]),
                         ("src/reflow/viewer/transcript.css",
                          ["tests/test_transcript_layout.py", "bun test src"])):
        change = affected.Change("main", None, {path: "M"})
        plan = affected.plan(change)
        assert not plan.unknown
        commands = [row[2] for row in affected.rows(change, plan, "PY")]
        for part in needed:
            assert any(part in c for c in commands), (path, part, commands)


def test_the_python_of_a_command_is_one_shell_word(monkeypatch, tmp_path):
    import shlex

    monkeypatch.setattr(affected, "main_checkout", lambda repo: tmp_path / "my checkout")
    assert shlex.split(affected.python()) == [str(tmp_path / "my checkout/.venv/bin/python")]
