from reflow import names
from reflow.names import INTERNAL_NAMES


def test_the_ocr_word_grades_are_never_published():
    from reflow.ingest.ocr_trust import SIDECAR_NAME
    assert names.OCR_WORDS == SIDECAR_NAME and SIDECAR_NAME in INTERNAL_NAMES


# What a killed conversion leaves beside its output (issue #294), and `recover`.

import os
import subprocess
import sys
import textwrap

from reflow import output


def _kill_mid_swap(out, *, at):
    """Run `staged` into `out` in a child process that dies (os._exit, so no cleanup runs)
    `at` "write" (while writing the stage) or "swap" (between the swap's two renames)."""
    code = textwrap.dedent(f"""
        import os, sys
        from pathlib import Path
        from reflow import output
        out = Path({str(out)!r})
        rename = Path.rename
        def dying_rename(self, target):   # dies once the old output is aside
            moved = rename(self, target)
            if Path(target).name.endswith(".old"):
                os._exit(9)
            return moved
        Path.rename = dying_rename
        with output.staged(out) as stage:
            (stage / "index.html").write_text("new")
            if {at!r} == "write":
                os._exit(9)
    """)
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)}
    assert subprocess.run([sys.executable, "-c", code], env=env).returncode == 9


def _published(tmp_path, text="old"):
    out = tmp_path / "out"
    out.mkdir()
    (out / "index.html").write_text(text)
    return out


def test_a_kill_between_the_swap_renames_is_recovered(tmp_path):
    out = _published(tmp_path)
    _kill_mid_swap(out, at="swap")
    assert not out.exists()   # the window issue #294 describes
    output.recover(out)
    assert (out / "index.html").read_text() == "old"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["out"]   # stage, .old and locks gone


def test_a_live_runs_stage_is_kept(tmp_path):
    out = _published(tmp_path)
    with output.staged(out) as stage:
        (stage / "index.html").write_text("new")
        output.recover(out)   # as a second conversion into `out` would, on start
        assert (stage / "index.html").read_text() == "new"
    assert (out / "index.html").read_text() == "new"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["out"]   # no lock file left


def test_a_sibling_outputs_leftovers_are_not_this_ones(tmp_path):
    """`out.tmp-report` is another output; its `.old` and stage must survive recover("out")."""
    out = _published(tmp_path)
    sibling = [tmp_path / ".out.tmp-report.tmp-0123456789ab.old",
               tmp_path / ".out.tmp-report.tmp-0123456789ab", tmp_path / ".out.tmp-notes.old"]
    for p in sibling:
        p.mkdir()
    output.recover(out, now=1e12)   # every unlocked stage is old enough to go
    assert all(p.is_dir() for p in sibling)
