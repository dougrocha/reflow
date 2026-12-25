"""The decision store: its snapshot, and the fold that picks the active decisions.

The `tests/fixtures/decisions/<case>.jsonl` files and their `.expected.json` are shared with the
TypeScript fold of the web app, so the expected JSON is a plain rendering of the fold.
"""

from __future__ import annotations

import json
import multiprocessing
from pathlib import Path

import pytest

from decisions_kit import append, mint_id, new_store
from reflow.analyze import decisions as d

FIXTURES = Path(__file__).parent / "fixtures" / "decisions"
CASES = sorted(p.name.removesuffix(".jsonl") for p in FIXTURES.glob("*.jsonl"))
PDF = "a1" * 32
OTHER = "b2" * 32


def render(snapshot: d.Snapshot, fold: d.Fold) -> dict:
    """The language-neutral rendering of a fold that the fixtures' expected files hold."""
    return {"store": snapshot.store, "bytes": snapshot.bytes, "lines": snapshot.lines,
            "counts": {"records": fold.records, "torn": fold.torn,
                       "unreadable": fold.unreadable, "duplicate": fold.duplicate},
            "active": [r.id for r in fold.active], "invalid": [i.id for i in fold.invalid],
            "unsupported": [{"id": u.id, "v": u.v, "kind": u.kind} for u in fold.unsupported],
            "reattach": [{"from": r.from_, "to": r.to} for r in fold.reattach],
            "error": fold.error}


@pytest.mark.parametrize("case", CASES)
def test_the_fold_of_a_shared_fixture_is_its_expected_file(case):
    snapshot = d.read(FIXTURES / f"{case}.jsonl")
    expected = json.loads((FIXTURES / f"{case}.expected.json").read_text(encoding="utf-8"))
    assert render(snapshot, d.fold(snapshot)) == expected


# -- the kit's records ---------------------------------------------------------------------------


def anchor(**kw) -> dict:
    return {"page": 1, "bbox": [72.0, 100.0, 300.0, 112.0], "text_sha": "0123456789abcdef",
            "crop_sha": "", "hint": "n-1", **kw}


def correct(now="80110", **kw) -> dict:
    return {"v": 1, "id": mint_id(), "at": "2026-10-28T09:14:03Z", "pdf": PDF, "kind": "correct",
            "target": {"anchor": anchor(), "range": {"was": "8011O", "before": "CO ",
                                                      "after": "", "rule": "zip-digit"}},
            "now": now, **kw}




@pytest.fixture
def store(tmp_path) -> Path:
    path = tmp_path / "demo.jsonl"
    new_store(path, "demo")
    return path


# -- the read protocol -----------------------------------------------------------------------------


def test_a_record_appended_after_a_read_lies_past_its_bytes(store):
    first = correct()
    append(store, first)
    snap = d.read(store)
    later = correct(now="80119")
    append(store, later)
    newer = d.read(store)
    pending = d.pending(newer, store=snap.store, bytes_=snap.bytes)
    assert [e.record.id for e in pending] == [later["id"]]
    assert all(e.offset < snap.bytes for e in snap.entries)


def worker(path: str, n: int) -> None:
    for i in range(n):
        append(Path(path), correct(now=f"{i}"))


def test_two_processes_appending_fifty_records_each_give_a_hundred_parseable_lines(store):
    ctx = multiprocessing.get_context("spawn")
    procs = [ctx.Process(target=worker, args=(str(store), 50)) for _ in range(2)]
    for p in procs:
        p.start()
    for p in procs:
        p.join()
        assert p.exitcode == 0
    snap = d.read(store)
    assert len(snap.entries) == 100 and snap.unreadable == () and snap.torn == 0
    assert all(isinstance(e.record, d.Correct) for e in snap.entries)
    assert len(d.fold(snap).active) == 1   # one family: the last write wins


# -- parsing at the boundary ---------------------------------------------------------------------


# -- the limits on `now` ---------------------------------------------------------------------------


# -- the fold --------------------------------------------------------------------------------------




def test_reattachments_do_not_chain():
    fold_ = d.Fold(active=(), replay=(),
                   reattach=(d.Reattach(id="m-00000001", at="t", pdf=PDF, from_=PDF, to=OTHER),
                             d.Reattach(id="m-00000002", at="t", pdf=PDF, from_=OTHER, to="c3" * 32)),
                   records=2, torn=0, unreadable=0, duplicate=0, invalid=(), unsupported=(),
                   error=None, store=None)
    assert d.eligible_pdfs(fold_, OTHER) == {OTHER, PDF}
    assert d.eligible_pdfs(fold_, "c3" * 32) == {"c3" * 32, OTHER}
    assert d.eligible_pdfs(fold_, PDF) == {PDF}
