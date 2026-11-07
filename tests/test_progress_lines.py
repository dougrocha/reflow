"""The lines convert-many and rerender print for web/scripts/build-docs.ts to read
(reflow.progress_lines). web/src/lib/builds/lines.test.ts checks the reader against these."""

from __future__ import annotations

import json

import pytest
from typer.testing import CliRunner

from conftest import make_pdf
from reflow import progress_lines as lines
from reflow.cli import app


def test_a_status_line_is_status_directory_and_details_between_tabs():
    assert lines.status_line(lines.OK, "/out/a", "2 pages") == "ok\t/out/a\t2 pages"
    assert lines.status_line(lines.START, "/out/a", "") == "start\t/out/a\t"


def test_a_progress_line_is_one_json_object():
    event = json.loads(lines.progress_line("/out/a", "Reading", 1, None))
    assert event == {"event": "progress", "out": "/out/a", "stage": "Reading", "done": 1, "total": None}


@pytest.mark.parametrize("fail", [False, True])
def test_every_stdout_line_of_convert_many_is_a_status_or_progress_line(tmp_path, fail):
    good = make_pdf(tmp_path / "good.pdf", ["text"])
    pairs = [str(good), str(tmp_path / "g")]
    if fail:
        bad = tmp_path / "bad.pdf"
        bad.write_bytes(b"not a pdf")
        pairs += [str(bad), str(tmp_path / "b")]
    result = CliRunner().invoke(app, ["convert-many", *pairs, "--jobs", "1", "--progress-json"])
    seen = {lines.START: set(), lines.OK: set(), lines.FAILED: set(), lines.PROGRESS: set()}
    for line in result.stdout.splitlines():
        if line.startswith("{"):
            event = json.loads(line)
            assert event["event"] == lines.PROGRESS
            seen[lines.PROGRESS].add(event["out"])
            continue
        status, out, *details = line.split("\t")
        assert status in seen and len(details) == 1, line
        seen[status].add(out)
    outs = {str(tmp_path / "g")} | ({str(tmp_path / "b")} if fail else set())
    assert seen[lines.START] == outs
    assert seen[lines.OK] | seen[lines.FAILED] == outs
    assert seen[lines.FAILED] == (outs - {str(tmp_path / "g")} if fail else set())
    assert str(tmp_path / "g") in seen[lines.PROGRESS]
