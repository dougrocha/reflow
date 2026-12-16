"""scripts/check: runs the suites a change needs, or the ones named, and prints one line each."""
import importlib.machinery
import importlib.util
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_loader = importlib.machinery.SourceFileLoader("scripts_check", str(ROOT / "scripts/check"))
check = importlib.util.module_from_spec(importlib.util.spec_from_loader("scripts_check", _loader))
sys.modules["scripts_check"] = check   # its dataclasses look their module up
_loader.exec_module(check)


@pytest.fixture
def change(monkeypatch):
    """The working tree's change, as scripts/affected reads it from git, set by the test."""
    affected = check.load_affected()
    files: dict[str, str] = {}
    monkeypatch.setattr(affected.Change, "of",
                        classmethod(lambda cls, args: cls("main", None, dict(files))))
    monkeypatch.setattr(check, "load_affected", lambda: affected)
    return files


def picked(capsys, *argv) -> list[str]:
    check.main(["--dry-run", *argv])
    return [line.split(": ", 2)[1] for line in capsys.readouterr().out.splitlines()
            if line.count(": ") >= 2]


def test_with_no_suite_named_it_runs_what_the_change_needs(change, capsys):
    change["web/src/lib/find.ts"] = "M"
    assert picked(capsys) == ["web typecheck and lint", "web unit tests"]
    change["tests/test_passages.py"] = "M"
    assert picked(capsys) == ["web typecheck and lint", "web unit tests", "ruff and mypy",
                              "unit tests, one file"]
    change.clear()
    change["src/reflow/analyze/notes.py"] = "M"
    assert {"unit tests", "page checks, quick", "ruff and mypy"} <= set(picked(capsys))
    change.clear()
    change[".gitignore"] = "M"
    assert check.main([]) == 0
    assert "no check needed" in capsys.readouterr().out
    change["docs/notes.md"] = "A"
    assert picked(capsys) == ["only README.md is Markdown"]


def test_named_suites_and_all(change, capsys):
    assert picked(capsys, "engine", "lint") == ["engine", "lint"]
    assert picked(capsys, "all") == ["engine", "pages", "web", "lint"]
    assert check.main(["nope"]) == 2


def test_the_web_suite_runs_each_command_from_web_and_installs_its_packages_first():
    affected = check.load_affected()
    [web] = check.named(["web"], affected, "python")
    assert web.command.count("(cd web && ") == 3   # each from web/, not from web/web
    assert web.lane == "web"
    assert web.script.startswith("{ [ -d web/node_modules ] || (cd web && bun install")
    [engine] = check.named(["engine"], affected, "python")
    assert engine.script == engine.command and engine.lane == "main"


def test_a_failing_suite_fails_the_run_and_shows_only_its_failures(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("REFLOW_CHECK_DIR", str(tmp_path))
    noisy = "; ".join(f"echo line {i}" for i in range(40))
    suites = [check.Suite("engine", f"{noisy}; echo '1 passed'"),
              check.Suite("pages", f"{noisy}; echo 'FAILED tests/pages/test_pages.py::"
                                   "test_page[fw9-1-0-min_recall] - CheckFailed: recall 90'; "
                                   "echo '1 failed, 3 passed'; exit 1"),
              check.Suite("web", "echo '(fail) find > matches a word'; exit 1")]
    monkeypatch.setattr(check, "named", lambda names, affected, py: suites)
    assert check.main(["all"]) == 1
    out = capsys.readouterr().out.splitlines()
    lines = {line.split()[1]: line for line in out if line.startswith("check: ")
             and line.split()[1] in ("engine", "pages", "web")}
    assert "passed" in lines["engine"] and "failed" in lines["pages"] and "failed" in lines["web"]
    assert "  FAILED tests/pages/test_pages.py::test_page[fw9-1-0-min_recall] - CheckFailed: " \
           "recall 90" in out
    assert "  (fail) find > matches a word" in out
    assert "  | 1 failed, 3 passed" in out
    assert not any("line 0" in line for line in out)   # only the end of a failed suite's output
    assert out[-1].startswith("check: total ") and "2 of 3 failed" in out[-1]
    [log] = tmp_path.glob("*/2-pages.log")
    assert "line 0" in log.read_text() and str(log.parent) in out[-1]


def test_a_suite_that_cannot_start_fails_the_run(tmp_path, monkeypatch, capsys):
    # With no process to be had, the lane's thread died and the run printed "0 passed", exit 0.
    monkeypatch.setenv("REFLOW_CHECK_DIR", str(tmp_path))
    monkeypatch.setattr(check, "named", lambda names, affected, py: [check.Suite("lint", "true")])

    def no_process(*args, **kwargs):
        raise BlockingIOError(11, "Resource temporarily unavailable")

    monkeypatch.setattr(check.subprocess, "Popen", no_process)
    assert check.main(["lint"]) == 1
    out = capsys.readouterr().out.splitlines()
    assert any(line.startswith("check: lint") and "failed" in line for line in out)
    assert "1 of 1 failed" in out[-1]
    [log] = tmp_path.glob("*/1-lint.log")
    assert "could not start the suite" in log.read_text()


def test_a_suite_that_hangs_is_stopped_and_fails_the_run(tmp_path, monkeypatch, capsys):
    # A test that never returns held the run, and whoever waited on it, for good.
    monkeypatch.setenv("REFLOW_CHECK_DIR", str(tmp_path))
    mark = tmp_path / "pid"
    hung = check.Suite("engine", f"sleep 300 & echo $! > {mark}; wait")
    monkeypatch.setattr(check, "named", lambda names, affected, py: [hung])
    monkeypatch.setattr(check, "LIMIT", 0.5)
    assert check.main(["engine"]) == 1
    out = capsys.readouterr().out.splitlines()
    assert any(line.startswith("check: engine") and "failed (exit 124)" in line for line in out)
    [log] = tmp_path.glob("*/1-engine.log")
    assert "still running after 0.5 s" in log.read_text()
    # ... and what the suite started is gone with it (dead, if not yet reaped). A killed process
    # takes a moment to end on a busy machine; the sleep itself would last 300 s.
    stat, state = Path(f"/proc/{mark.read_text().strip()}/stat"), ""
    for _ in range(100):
        try:
            state = stat.read_text().rsplit(")", 1)[1].split()[0]
        except OSError:
            state = "gone"
        if state in ("gone", "Z"):
            break
        time.sleep(0.1)
    assert state in ("gone", "Z")


def test_a_change_with_no_rule_fails(change, capsys):
    change["somewhere/new.file"] = "A"
    assert check.main(["--dry-run"]) == 1
    assert "no rule for somewhere/new.file" in capsys.readouterr().out
