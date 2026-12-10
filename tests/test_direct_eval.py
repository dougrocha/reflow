"""scripts/eval_direct.py: the spec sample, the scoring by check family, and the table."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tests" / "pages"))
_spec = importlib.util.spec_from_file_location("eval_direct", REPO / "scripts" / "eval_direct.py")
ev = sys.modules["eval_direct"] = importlib.util.module_from_spec(_spec)  # for its dataclasses
_spec.loader.exec_module(ev)

from checks import Assertion  # noqa: E402
from specs import PageSpec  # noqa: E402


def spec(i: int, checks=("contains",)) -> PageSpec:
    return PageSpec(f"doc-{i:03d}", "fw9", 1, "",
                    [Assertion(check=c, value=["x"], index=k) for k, c in enumerate(checks)])


def test_a_page_with_no_output_fails_every_check():
    score = ev.Score("m")
    ev.score_page(score, spec(0, ("contains", "heading", "calendar_month")), None)
    assert dict(score.total) == {"contains": 1, "heading": 1, "calendar_month": 1}
    assert sum(score.passed.values()) == 0
    fam = score.by_family()
    assert (fam["text"], fam["headings"], fam["other"], fam["all"], fam["tables"]) == (0, 0, 0, 0, None)
