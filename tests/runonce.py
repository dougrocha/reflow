"""Build a folder once for a whole test run, however many pytest-xdist workers need it.

A module-scoped fixture runs once in each worker that runs one of the module's tests, so a
conversion it makes is made again in every such worker. `once` makes it in one worker while the
others wait for it, and then every worker reads the same folder. A test that changes what it
reads copies it first. The standard library only: tests/stage_equivalence.py imports this in the
child processes it starts.
"""

from __future__ import annotations

import fcntl
import os
import shutil
from collections.abc import Callable
from pathlib import Path

DONE = ".built"


def run_root(tmp_path_factory) -> Path:
    """The temporary folder of the whole run: every worker's base folder is inside it (pytest-
    xdist names them popen-gw<N>). Outside xdist, the session's own base folder."""
    base = tmp_path_factory.getbasetemp()
    return base.parent if os.environ.get("PYTEST_XDIST_WORKER") else base


def once(folder: Path, build: Callable[[Path], object]) -> Path:
    """`folder`, made by `build(folder)` the first time any process of the run asks for it. The
    others wait on its lock meanwhile. A build that raises leaves nothing, so the next caller
    builds again (and fails the same way, in its own test)."""
    folder.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(folder.with_name(f".{folder.name}.lock"), os.O_RDWR | os.O_CREAT | os.O_CLOEXEC)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        if not (folder / DONE).exists():
            shutil.rmtree(folder, ignore_errors=True)
            folder.mkdir()
            try:
                build(folder)
            except BaseException:
                shutil.rmtree(folder, ignore_errors=True)
                raise
            (folder / DONE).touch()
    finally:
        os.close(fd)
    return folder
