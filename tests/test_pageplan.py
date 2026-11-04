"""Per-page work on the worker pool gives the output the serial run gives (analyze.pageplan,
the pooled ingest, figure crops and early page images)."""

import hashlib
import pickle
from pathlib import Path

import pytest

from reflow.analyze import pageplan
from reflow.analyze.blocks import Block
from reflow.convert import convert
from reflow.extract.lines import Line
from reflow.ingest import pages as ingest_pages

SAMPLES = Path(__file__).parent.parent / "samples"


def _digests(root: Path) -> dict[str, str]:
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*")) if p.is_file() and p.name != "working.pdf"}


@pytest.mark.parametrize("name", ["fw9", "resnet"])
def test_pooled_page_work_matches_serial(tmp_path, monkeypatch, name):
    """Even a short document takes the pooled paths when the thresholds are lowered."""
    monkeypatch.setattr(pageplan, "MIN_PAGES", 1)
    monkeypatch.setattr(ingest_pages, "PARALLEL_MIN_PAGES", 1)
    pdf = SAMPLES / f"{name}.pdf"
    convert(pdf, tmp_path / "one", jobs=1)
    convert(pdf, tmp_path / "two", jobs=2)
    one, two = _digests(tmp_path / "one"), _digests(tmp_path / "two")
    assert one.keys() == two.keys()
    assert {k for k in one if one[k] != two[k]} == set()


def _line(text: str, top: float) -> Line:
    return Line(1, (10, top, 90, top + 12), text, 12.0, False, False, "Helvetica")


def test_a_block_keeps_its_memo_across_a_pickle_only_while_it_is_valid():
    lines = [_line("alpha beta", 10), _line("gamma", 24)]
    block = Block(lines=lines)
    box, text = block.bbox, block.text
    other = pickle.loads(pickle.dumps(block))
    assert (other.bbox, other.text) == (box, text)
    assert {"bbox", "text"} <= set(other._memo)
    block.lines.append(lines[0])   # the memo is stale now: it must not travel
    assert "bbox" not in pickle.loads(pickle.dumps(block))._memo
