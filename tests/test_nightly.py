"""scripts/nightly on a scratch repository: one complete report per commit, whatever the triggers."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).parents[1] / "scripts"


def sh(*args, cwd):
    subprocess.run(args, cwd=cwd, check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path):
    """A main checkout with this branch's nightly and long-run, cloned from a bare origin."""
    origin, main = tmp_path / "origin.git", tmp_path / "main"
    sh("git", "init", "-q", "--bare", "-b", "main", str(origin), cwd=tmp_path)
    sh("git", "clone", "-q", str(origin), str(main), cwd=tmp_path)
    (main / "scripts").mkdir()
    for name in ("nightly", "long-run"):
        shutil.copy(SCRIPTS / name, main / "scripts" / name)
    setup = main / "scripts" / "worktree-setup"
    setup.write_text("#!/bin/sh\necho set up\n")
    setup.chmod(0o755)
    sh("git", "add", ".", cwd=main)
    sh("git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "init", cwd=main)
    sh("git", "push", "-q", "origin", "HEAD:main", cwd=main)
    return main


def env_for(tmp_path, jobs):
    return {**os.environ, "REFLOW_NIGHTLY_DIR": str(tmp_path / "nightly"),
            "REFLOW_NIGHTLY_JOBS": json.dumps(jobs)}


def nightly(repo, env, *args, **kw):
    return subprocess.Popen([sys.executable, repo / "scripts" / "nightly", *args], cwd=repo,
                            env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                            start_new_session=True, **kw)


def fields(path):
    return dict(line.split(": ", 1) for line in path.read_text().splitlines())


def head(repo):
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True,
                          text=True).stdout.strip()


def job(code):
    return [".", [sys.executable, "-c", code]]


def test_a_run_writes_a_complete_report_and_a_second_trigger_runs_nothing(repo, tmp_path):
    env = env_for(tmp_path, {"ok": job("print('fine')"), "bad": job("raise SystemExit(3)")})
    first = nightly(repo, env)
    assert first.wait(60) == 0, first.stdout.read()   # complete, though a job failed
    report = tmp_path / "nightly" / head(repo)[:12]
    status = fields(report / "status")
    assert status["state"] == "complete" and status["result"] == "failed"
    assert status["commit"] == head(repo) and status["jobs"] == "ok bad"
    assert status["job ok"].startswith("passed exit 0")
    assert status["job bad"].startswith("failed exit 3")
    summary = (report / "summary").read_text()
    assert "== ok: passed" in summary and "== bad: failed" in summary
    assert (tmp_path / "nightly" / "latest").resolve() == report
    before = (report / "ok" / "status").read_text()

    second = nightly(repo, env)
    assert second.wait(60) == 0
    assert "already has" in second.stdout.read()
    assert (report / "ok" / "status").read_text() == before
