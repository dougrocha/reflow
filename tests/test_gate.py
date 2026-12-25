"""scripts/gate: runs the checks scripts/affected prints and keeps one record per commit."""
import importlib.machinery
import importlib.util
import json
import sys
import threading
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


@pytest.fixture
def interrupt(monkeypatch):
    """`interrupt(path)`: Ctrl-C reaches the gate alone, the first time it waits once `path`
    exists. Returns the event set when it does."""
    def when(path: Path) -> threading.Event:
        sent = threading.Event()

        def sleep(seconds):
            if not sent.is_set() and path.exists():
                sent.set()
                raise KeyboardInterrupt
            time.sleep(seconds)

        monkeypatch.setattr(gate, "time", SimpleNamespace(sleep=sleep))
        return sent
    return when


def test_ctrl_c_stops_the_running_check_and_starts_no_other(setup, interrupt, tmp_path, capsys):
    started, end = tmp_path / "started", tmp_path / "end"
    setup.commands = [("unit tests", f"touch '{started}'; until [ -e '{end}' ]; do sleep 0.05; done"),
                      ("verify-parallel", "true")]
    interrupt(started)
    try:
        assert gate.main([]) == 130   # the check itself would wait for `end` for good
    finally:
        end.touch()
    r = record(tmp_path)
    assert r["result"] == "failed" and r["checks"][0]["state"] != "passed"
    assert [(c["name"], c["state"]) for c in r["checks"][1:]] == [("verify-parallel", "not run")]
    assert "verify-parallel not run" in capsys.readouterr().err


def test_a_check_that_leaves_no_status_fails_and_its_lane_goes_on(setup, tmp_path, monkeypatch):
    setup.commands = [("unit tests", "true"), ("verify-parallel", "true")]
    read = gate.read_status

    def read_status(path):
        if path.parent.name.startswith("1-"):
            raise FileNotFoundError(path)
        return read(path)

    monkeypatch.setattr(gate, "read_status", read_status)
    assert gate.main([]) == 1
    assert [c["state"] for c in record(tmp_path)["checks"]] == ["no status", "passed"]


def test_an_interrupted_run_is_not_a_pass_though_its_checks_passed(setup, interrupt, tmp_path,
                                                                   monkeypatch):
    setup.commands = [("unit tests", "true")]
    passed = tmp_path / "passed"
    sent = interrupt(passed)
    write_json = gate.write_json

    def write(path, data):
        write_json(path, data)
        if data["checks"] and not sent.is_set():   # the check has passed; its lane ends after Ctrl-C
            passed.touch()
            assert sent.wait(30)

    monkeypatch.setattr(gate, "write_json", write)
    assert gate.main([]) == 130
    r = record(tmp_path)
    assert [c["state"] for c in r["checks"]] == ["passed"] and r["result"] == "failed"
    assert gate.main(["status"]) == 1

def test_no_record_and_a_run_in_progress_are_not_a_pass(setup, tmp_path, capsys):
    assert gate.main(["status"]) == 1
    folder = tmp_path / "gate" / COMMIT / "20260101-000000"
    folder.mkdir(parents=True)
    (folder / "record.json").write_text(json.dumps({"state": "running", "checks": []}))
    assert gate.main(["status"]) == 1
    assert "in progress" in capsys.readouterr().out
