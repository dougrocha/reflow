"""The grade report (#83 step 1): every fixture word's confidence, height, colour and grade.

    .venv/bin/python -m pytest -o pythonpath=src -q -m pages tests/ocr/test_grade_report.py -s

Read once against the page images to set the policy constants of reflow.ingest.ocr_trust. It
asserts nothing about the policy; the expectations live in test_grade_words.py."""
import pytest

from ocrfixtures import available, graded

FIXTURES = ["docaccess-budget-4", "docaccess-chem-math-1", "docaccess-permit-1",
            "docaccess-permit-3", "docaccess-legislation-1", "docaccess-legislation-3",
            "docaccess-legislation-5", "docaccess-brochure-2", "docaccess-brochure-3",
            "docaccess-audit-30", "docaccess-carmel-4", "naca-1", "naca-8", "scan-1"]


@pytest.mark.pages
@pytest.mark.parametrize("name", FIXTURES)
def test_grade_report(name):
    if not available(name):
        pytest.skip(f"no fixture {name}: run tests/ocr/capture.py")
    words = graded(name)
    counts = {g: sum(w.grade.value == g for w in words) for g in ("read", "doubt", "unread")}
    print(f"\n== {name}: {len(words)} words {counts}")
    line = None
    for w in words:
        if w.line != line:
            line = w.line
            print(f"  -- line {line}")
        pen = "  -  " if w.pen is None else f"{w.pen:.2f}"
        print(f"  {w.grade.value:6} {w.conf:3d} tall {w.tall:4.2f} pen {pen}  {w.text}")
    assert words
