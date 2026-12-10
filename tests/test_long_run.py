"""scripts/long-run on real child processes: a failing pytest run, a failing other command, kills."""
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[1] / "scripts/long-run"


@pytest.fixture
def repo(tmp_path):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q",
                    "--allow-empty", "-m", "init"], cwd=tmp_path, check=True)
    return tmp_path


def long_run(repo, *args):
    return subprocess.run([sys.executable, SCRIPT, *args], cwd=repo, capture_output=True,
                          text=True, timeout=120)


def latest(repo, name):
    run = (repo / ".worktree/runs" / f"{name}-latest").resolve()
    status = dict(line.split(": ", 1) for line in (run / "status").read_text().splitlines())
    return run, status, (run / "summary").read_text()


def test_reruns_get_their_own_folder(repo):
    long_run(repo, "twice", "--", "true")
    long_run(repo, "twice", "--", "false")
    runs = sorted(p for p in (repo / ".worktree/runs").iterdir() if not p.is_symlink())
    assert len(runs) == 2
    assert latest(repo, "twice")[1]["state"] == "failed"


# A worker in the background: bash exits on the signal, and the sleep must not outlive the run.
WORKER = ["bash", "-c", "sleep 60 & echo $! > worker.pid; wait"]


