"""A conversion that runs its pool on a shared budget lease gives the same output as a serial run."""

from __future__ import annotations

from conftest import make_pdf
from testkit import digests

from reflow import budget
from reflow.convert import convert


def test_a_conversion_with_a_lease_gives_the_same_output_as_serial(tmp_path, monkeypatch):
    pdf = make_pdf(tmp_path / "a.pdf", ["text", "text", "text", "empty"])
    convert(pdf, tmp_path / "serial", jobs=1, page_images=False)
    with budget.lease(tmp_path / "slots", 4) as other, budget.lease(tmp_path / "slots", 4) as lease:
        other.take(4)   # every slot is held elsewhere: the pool still runs, one task at a time
        convert(pdf, tmp_path / "pooled", jobs=3, lease=lease, chunk_pages=1, page_images=False)
        assert lease.held == 0
    assert digests(tmp_path / "pooled") == digests(tmp_path / "serial")
