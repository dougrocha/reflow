"""A budget of worker processes for the whole machine, shared by every conversion that runs on it
at once: the CLI (and so build-docs, which runs `reflow convert-many`) and the page-check harness,
in any worktree. Without it, each agent sizes its pool by the CPU count, so N agents start N times
the machine.

The budget is `size()` slots, each a file `slot-<i>` under `root()`, held by an exclusive flock.
A worker process needs a slot; the process that asks (the CLI, a pytest process) is not counted.
A lock goes away with its process, so a run that is killed frees its slots. Each `lease` is a
member while it is open (a locked file under `members/`), and takes at most its fair share,
the size divided by the live members, rounded up: a lone agent may use every slot, and two get
half each. Taking a slot never waits; a lease that gets none runs serially, so no agent waits for
another's whole run, and the machine runs at most `size()` plus one worker per agent.

REFLOW_WORKER_BUDGET sets the size (0 turns the budget off); REFLOW_WORKER_DIR moves the slots.
"""

from __future__ import annotations

import fcntl
import os
import random
import secrets
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


def size() -> int:
    """The number of slots: REFLOW_WORKER_BUDGET, else CPU count minus 2, at least 1. 0 is off."""
    if (value := os.environ.get("REFLOW_WORKER_BUDGET", "").strip()):
        return max(0, int(value))
    return max(1, (os.cpu_count() or 1) - 2)


def root() -> Path:
    """REFLOW_WORKER_DIR, else a folder of this user's runtime dir (or of the temp dir)."""
    if (override := os.environ.get("REFLOW_WORKER_DIR")):
        return Path(override)
    if (runtime := os.environ.get("XDG_RUNTIME_DIR")) and Path(runtime).is_dir():
        return Path(runtime) / "reflow-workers"
    return Path(tempfile.gettempdir()) / f"reflow-workers-{os.getuid()}"


def _try_flock(path: Path, *, create: bool = True) -> int | None:
    """An fd holding an exclusive flock on `path`, or None if it is held. Raises
    FileNotFoundError for a missing path when not `create`."""
    fd = os.open(path, os.O_RDWR | os.O_CLOEXEC | (os.O_CREAT if create else 0), 0o666)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(fd)
        return None
    except BaseException:
        os.close(fd)
        raise
    return fd


class Lease:
    """One agent's slots, from `lease()` until it closes. Used from one thread."""

    def __init__(self, folder: Path | None, slots: int) -> None:
        self._folder, self._size = folder, slots
        self._held: list[int] = []   # fds of the slots held
        self._member: int | None = None
        self._name = ""
        if folder is not None:
            members = folder / "members"
            members.mkdir(parents=True, exist_ok=True)
            # Locked before it appears, so a count never takes a new member for a dead one.
            self._name = f"{os.getpid()}-{secrets.token_hex(4)}"
            temp = members / f".{self._name}"
            self._member = _try_flock(temp)
            os.rename(temp, members / self._name)

    @property
    def held(self) -> int:
        return len(self._held)

    def members(self) -> int:
        """The live leases on the machine, this one included. A member file whose lock is free
        belongs to a process that is gone, and is removed."""
        if self._folder is None:
            return 1
        live = 1
        for entry in os.scandir(self._folder / "members"):
            if entry.name.startswith(".") or entry.name == self._name:
                continue
            try:
                fd = _try_flock(Path(entry.path), create=False)
            except FileNotFoundError:   # it closed while we looked
                continue
            if fd is None:
                live += 1
                continue
            try:
                os.unlink(entry.path)
            except FileNotFoundError:
                pass
            os.close(fd)
        return live

    def share(self) -> int:
        """The most slots this lease may hold now: its fair share of the budget."""
        return -(-self._size // self.members())

    def take(self, want: int) -> int:
        """Up to `want` more slots, within the fair share, without waiting. Returns how many."""
        if self._folder is None:
            return want
        want = min(want, self.share() - self.held)
        got = 0
        if want <= 0:
            return 0
        for i in random.sample(range(self._size), self._size):   # spread the agents' probes
            if got == want:
                break
            if (fd := _try_flock(self._folder / f"slot-{i}")) is not None:
                self._held.append(fd)
                got += 1
        return got

    def give(self, n: int) -> None:
        """Release `n` of the slots held."""
        if self._folder is None:
            return
        for _ in range(n):
            os.close(self._held.pop())

    def pool(self, jobs: int) -> int:
        """Slots for one pool of up to `jobs` workers, held until `give`: the pool's size, or 1
        (run serially, holding nothing) when fewer than 2 are free."""
        if jobs <= 1:
            return 1
        got = self.take(jobs)
        if got < 2:
            self.give(got)
            return 1
        return got

    def close(self) -> None:
        self.give(self.held)
        if self._member is not None:
            try:
                os.unlink(self._folder / "members" / self._name)
            except FileNotFoundError:
                pass
            os.close(self._member)
            self._member = None


@contextmanager
def lease(folder: Path | None = None, slots: int | None = None) -> Iterator[Lease]:
    """A Lease on the machine's budget (`root()` and `size()` unless given). With the budget off,
    or a folder that can't be made, every `take` gets what it asks for."""
    slots = size() if slots is None else slots
    folder = root() if folder is None else folder
    try:
        held = Lease(folder, slots) if slots > 0 else Lease(None, 0)
    except OSError:
        held = Lease(None, 0)
    try:
        yield held
    finally:
        held.close()
