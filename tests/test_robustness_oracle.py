"""The robustness oracle: the same words in another order are a silent loss, not the same text."""

from robustness.kinds import same
from robustness.oracle import Outcome, PageView, Projection, differences, judge


def _projection(*pages: tuple[str, ...]) -> Projection:
    return Projection("en", {i: PageView(tokens) for i, tokens in enumerate(pages, 1)})


def test_the_same_words_in_another_order_are_not_the_same():
    clean = _projection(("first", "second", "third", "fourth"))
    shuffled = _projection(("third", "fourth", "first", "second"))
    diffs = differences(clean, shuffled)
    assert diffs and "another order" in diffs[0]
    verdict = judge(same(), diffs, flagged=False)
    assert (verdict.outcome, verdict.met) == (Outcome.SILENT_LOSS, False)
