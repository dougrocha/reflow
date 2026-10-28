import pytest

from reflow.render.pagenames import page_count_text, page_text


# The same case table is in web/src/lib/pages.test.ts. Keep the two in step.
@pytest.mark.parametrize("n, text", [(1, "1 page"), (2, "2 pages"), (1234, "1,234 pages")])
def test_page_count_text(n, text):
    assert page_count_text(n) == text


@pytest.mark.parametrize("printed, text", [("3", "5 (printed 3)"), ("5", "5"), (None, "5")])
def test_page_text(printed, text):
    assert page_text(5, printed) == text
