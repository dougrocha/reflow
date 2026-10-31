import os
import subprocess
import sys
from pathlib import Path

from conftest import make_pdf
from reflow import budget
from reflow.convert import convert_many


def test_a_lone_lease_takes_every_slot_and_two_share_them(tmp_path):
    with budget.lease(tmp_path, 6) as a:
        assert a.take(10) == 6
        assert a.take(1) == 0
        a.give(6)
        with budget.lease(tmp_path, 6) as b:
            assert (a.share(), b.share()) == (3, 3)
            assert a.take(10) == 3 and b.take(10) == 3
            a.give(3)
            assert a.held == 0 and b.take(1) == 0   # b is at its share, though slots are free
        assert a.share() == 6 and a.take(10) == 6   # b closed: a may use them all again


def test_slots_never_exceed_the_budget_across_leases(tmp_path):
    with budget.lease(tmp_path, 5) as a, budget.lease(tmp_path, 5) as b, \
            budget.lease(tmp_path, 5) as c:
        got = [lease.take(5) for lease in (a, b, c)]
        assert got == [2, 2, 1]   # shares of 2; c gets what is left
        assert a.pool(4) == 1 and a.held == 2   # nothing free: serial, holding no more


def test_a_dead_process_frees_its_slots_and_its_membership(tmp_path):
    code = ("import sys, os; from pathlib import Path; from reflow import budget\n"
            "l = budget.Lease(Path(sys.argv[1]), 4); assert l.take(4) == 4; os._exit(0)")
    src = str(Path(budget.__file__).parents[1])   # this checkout's code, not the installed one
    subprocess.run([sys.executable, "-c", code, str(tmp_path)], check=True,
                   env={**os.environ, "PYTHONPATH": src})
    with budget.lease(tmp_path, 4) as lease:
        assert lease.members() == 1
        assert lease.take(4) == 4


def test_off_or_unusable_grants_what_is_asked(tmp_path, monkeypatch):
    monkeypatch.setenv("REFLOW_WORKER_BUDGET", "0")
    with budget.lease(tmp_path) as lease:
        assert lease.take(99) == 99 and lease.pool(7) == 7
    (tmp_path / "file").write_text("")
    with budget.lease(tmp_path / "file" / "sub", 4) as lease:
        assert lease.pool(7) == 7


def test_isolated_documents_with_no_free_slot_run_one_at_a_time(tmp_path):
    pdfs = [make_pdf(tmp_path / f"{n}.pdf", [f"{n} page"]) for n in "abc"]
    events = []
    slots = tmp_path / "slots"
    with budget.lease(slots, 2) as one, budget.lease(slots, 2) as two, \
            budget.lease(slots, 2) as lease:
        assert one.take(2) == 1 and two.take(2) == 1   # every slot held by others
        results = convert_many([(p, tmp_path / p.stem) for p in pdfs], isolate=True, jobs=2,
                               max_docs=3, lease=lease, page_images=False,
                               on_start=lambda i: events.append(("start", i)),
                               on_done=lambda i, r: events.append(("done", i)))
        assert [r.ok for r in results] == [True] * 3
        assert lease.held == 0
    # The floor: one document runs without a slot, so they never overlap.
    assert events == [("start", 0), ("done", 0), ("start", 1), ("done", 1),
                      ("start", 2), ("done", 2)]


def test_isolated_documents_take_free_slots_and_give_them_back(tmp_path):
    pdfs = [make_pdf(tmp_path / f"{n}.pdf", [f"{n} page"]) for n in "abc"]
    events = []
    with budget.lease(tmp_path / "slots", 3) as lease:
        results = convert_many([(p, tmp_path / p.stem) for p in pdfs], isolate=True, jobs=2,
                               max_docs=3, lease=lease, page_images=False,
                               on_start=lambda i: events.append(("start", i)))
        assert [r.ok for r in results] == [True] * 3 and lease.held == 0
    assert events[:3] == [("start", 0), ("start", 1), ("start", 2)]


def test_a_broken_pool_fails_the_documents_not_yet_started(tmp_path, monkeypatch):
    from concurrent.futures import Future
    from concurrent.futures.process import BrokenProcessPool

    import reflow.convert as convert

    class Crashed:   # the first document's worker dies, so the pool takes no more work
        def __init__(self, **_):
            self.submitted = 0

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            pass

        def submit(self, *args):
            self.submitted += 1
            if self.submitted > 1:
                raise BrokenProcessPool("a worker died")
            future = Future()
            future.set_exception(BrokenProcessPool("a worker died"))
            return future

    monkeypatch.setattr(convert, "ProcessPoolExecutor", Crashed)
    pdfs = [make_pdf(tmp_path / f"{n}.pdf", [f"{n} page"]) for n in "abc"]
    with budget.lease(tmp_path / "slots", 4) as lease:
        results = convert_many([(p, tmp_path / p.stem) for p in pdfs], isolate=True, jobs=2,
                               max_docs=1, lease=lease, page_images=False)
        assert lease.held == 0
    assert [type(r.error) for r in results] == [BrokenProcessPool] * 3
