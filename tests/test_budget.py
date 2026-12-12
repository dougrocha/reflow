
import pytest

from reflow import budget


def test_slots_never_exceed_the_budget_across_leases(tmp_path):
    with budget.lease(tmp_path, 5) as a, budget.lease(tmp_path, 5) as b, \
            budget.lease(tmp_path, 5) as c:
        got = [lease.take(5) for lease in (a, b, c)]
        assert got == [2, 2, 1]   # shares of 2; c gets what is left
        assert a.take(4) == 0 and a.held == 2   # nothing free: nothing more taken


def test_a_lease_that_cannot_register_leaves_no_file_and_no_open_descriptor(tmp_path, monkeypatch):
    import os

    def refuse(src, dst):
        raise PermissionError("read-only")

    monkeypatch.setattr(budget.os, "rename", refuse)
    open_before = len(os.listdir("/proc/self/fd"))
    with pytest.raises(PermissionError):
        budget.Lease(tmp_path, 3)
    assert list((tmp_path / "members").iterdir()) == []
    assert len(os.listdir("/proc/self/fd")) == open_before


# Metered pools: a task holds a slot only while it runs, so a late arrival gets its share.

class Tasks:
    """Tasks that run on threads until the test lets them end, and the number running."""

    def __init__(self):
        import threading
        self.lock = threading.Lock()
        self.release = threading.Event()
        self.running = 0
        self.peak = 0

    def swap(self):
        """Let the tasks running now end; the ones that start later wait for a new event."""
        old, self.release = self.release, type(self.release)()
        old.set()

    def run(self):
        release = self.release
        with self.lock:
            self.running += 1
            self.peak = max(self.peak, self.running)
        release.wait(10)
        with self.lock:
            self.running -= 1
        return "done"


def until(condition, timeout=10.0):
    import time
    end = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < end, "timed out"
        time.sleep(0.01)


def metered(lease, workers=8):
    from concurrent.futures import ThreadPoolExecutor
    return lease.meter(ThreadPoolExecutor(max_workers=workers))


def test_a_metered_pool_relays_results_errors_and_cancellation(tmp_path):
    tasks = Tasks()
    with budget.lease(tmp_path, 1) as lease:
        pool = metered(lease)
        blocker = pool.submit(tasks.run)
        until(lambda: tasks.running == 1)
        queued = pool.submit(tasks.run)
        assert queued.cancel()                  # not started: one slot, and the blocker has it
        tasks.release.set()
        assert blocker.result(10) == "done"
        with pytest.raises(ZeroDivisionError):
            pool.submit(lambda: 1 / 0).result(10)
        assert list(pool.map(abs, [-1, -2])) == [1, 2]
        until(lambda: lease.held == 0)
        pool.shutdown()
        with pytest.raises(RuntimeError):
            pool.submit(abs, 1)


# The GPU lease: slots that wait, a whole-card holder, and the wait reported per stage.


def test_a_nested_take_in_one_thread_does_not_wait_for_itself(tmp_path):
    import threading
    finished = []

    def takes():
        with budget.gpu(folder=tmp_path, holders=1), budget.gpu(folder=tmp_path, holders=1):
            finished.append("nested")
        with budget.gpu("cpu", folder=tmp_path, holders=1):   # a model on the CPU takes none
            budget.hold_gpu(folder=tmp_path, holders=1, whole=True).release()
            finished.append("cpu")

    # A take that waits for itself never returns: a daemon thread, so it fails and not hangs.
    thread = threading.Thread(target=takes, daemon=True)
    thread.start()
    thread.join(30)
    assert finished == ["nested", "cpu"]


