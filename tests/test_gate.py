"""scripts/gate: runs the checks scripts/affected prints and keeps one record per commit."""
import importlib.machinery
import importlib.util
import json
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
_loader = importlib.machinery.SourceFileLoader("gate", str(ROOT / "scripts/gate"))
gate = importlib.util.module_from_spec(importlib.util.spec_from_loader("gate", _loader))
_loader.exec_module(gate)

COMMIT = "a" * 40


@pytest.fixture
def setup(tmp_path, monkeypatch):
    """The gate on a fake change: `commands` are the checks affected prints, `unknown` the files
    it has no rule for, `dirty` what git status reports."""
    state = SimpleNamespace(commands=[], unknown=[], dirty="")
    monkeypatch.setattr(gate, "ROOT", tmp_path / "gate")

    def git(*args):
        if args[0] == "status":
            return state.dirty
        return COMMIT

    monkeypatch.setattr(gate, "git", git)
    fake = SimpleNamespace(
        Change=SimpleNamespace(of=lambda _: SimpleNamespace(old="b" * 40)),
        plan=lambda ch: SimpleNamespace(unknown=state.unknown),
        python=lambda: sys.executable,
        rows=lambda ch, p, py: [(1, name, cmd, "why") for name, cmd in state.commands])
    monkeypatch.setattr(gate, "load_affected", lambda: fake)
    return state


def record(tmp_path) -> dict:
    [path] = (tmp_path / "gate" / COMMIT).glob("*/record.json")
    return json.loads(path.read_text())


def test_passing_checks_leave_a_passing_record(setup, tmp_path, capsys):
    setup.commands = [("unit tests", "echo ok"), ("web typecheck and lint", "true")]
    assert gate.main([]) == 0
    r = record(tmp_path)
    assert r["result"] == "passed" and r["state"] == "complete" and r["base"] == "b" * 40
    assert [(c["name"], c["state"]) for c in r["checks"]] == [("unit tests", "passed"),
                                                             ("web typecheck and lint", "passed")]
    assert "ok" in (Path(r["checks"][0]["run"]) / "log").read_text()
    assert gate.main(["status"]) == 0
    assert "passed on aaaaaaaaaaaa" in capsys.readouterr().out


def test_one_failing_check_fails_the_gate_and_the_rest_still_run(setup, tmp_path):
    setup.commands = [("unit tests", "exit 3"), ("crossing tests", "true")]
    assert gate.main([]) == 1
    r = record(tmp_path)
    assert r["result"] == "failed"
    assert [(c["state"], c["exit"]) for c in r["checks"]] == [("failed", 3), ("passed", 0)]
    assert gate.main(["status", "HEAD"]) == 1


def test_the_lanes_run_at_once_and_the_record_keeps_the_plan_s_order(setup, tmp_path):
    """The first check of the plan passes only if each other lane's check runs while it waits."""
    lanes = ["web", "lint", "eval"]
    wait = (f"cd '{tmp_path}'; for i in $(seq 300); do [ -e web ] && [ -e lint ] && [ -e eval ] "
            "&& exit 0; sleep 0.1; done; exit 1")
    touch = {name: f"touch '{tmp_path / name}'" for name in lanes}
    setup.commands = [("unit tests", wait), ("web unit tests", f"cd web && {touch['web']}"),
                      ("ruff and mypy", f"{touch['lint']} # scripts/lint"),
                      ("scan-field eval", f"{touch['eval']} # scripts/eval_scan_fields.py")]
    assert gate.main([]) == 0
    assert [c["name"] for c in record(tmp_path)["checks"]] == [name for name, _ in setup.commands]


def test_serial_runs_one_check_at_a_time(setup, tmp_path):
    """The web check passes only if the check before it has ended."""
    done = tmp_path / "done"
    setup.commands = [("unit tests", f"sleep 0.5; touch '{done}'"),
                      ("web unit tests", f"cd web && [ -e '{done}' ]")]
    assert gate.main(["--serial"]) == 0


def test_ctrl_c_ends_the_gate_and_starts_no_further_check(setup, tmp_path, monkeypatch, capsys):
    """The interrupt reaches the gate while it waits; the running check ends only after it."""
    started, end = tmp_path / "started", tmp_path / "end"
    setup.commands = [("unit tests", f"touch '{started}'; until [ -e '{end}' ]; do sleep 0.05; done"),
                      ("verify-parallel", "true")]
    interrupts = []

    def sleep(seconds):
        if interrupts:
            end.touch()
        elif started.exists():
            interrupts.append(1)
            raise KeyboardInterrupt
        time.sleep(seconds)

    monkeypatch.setattr(gate, "time", SimpleNamespace(sleep=sleep))
    assert gate.main([]) == 130
    r = record(tmp_path)
    assert r["result"] == "failed" and [c["name"] for c in r["checks"]] == ["unit tests"]
    assert "verify-parallel not run" in capsys.readouterr().err

def test_no_record_and_a_run_in_progress_are_not_a_pass(setup, tmp_path, capsys):
    assert gate.main(["status"]) == 1
    folder = tmp_path / "gate" / COMMIT / "20260101-000000"
    folder.mkdir(parents=True)
    (folder / "record.json").write_text(json.dumps({"state": "running", "checks": []}))
    assert gate.main(["status"]) == 1
    assert "in progress" in capsys.readouterr().out
