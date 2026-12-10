"""Page labels from the printed page numbers in the margins."""

import pytest

from reflow.analyze.artifacts import Folio, printed_numbers
from reflow.analyze.page_numbers import infer_printed_labels
from reflow.extract.lines import Line
from reflow.extract.pages import PageContent


def arabic(value):
    return [Folio(value, False)]


def roman(value):
    return [Folio(value, True)]


def printed(pages, offset):
    return {i: arabic(i + offset) for i in pages}


@pytest.mark.parametrize("pages, offset", [(range(1, 11), 2), (range(305, 316), -2),
                                           (range(1, 11), 0)])
def test_a_consistent_offset_labels_every_page(pages, offset):
    result = infer_printed_labels(printed(pages, offset), pages[-1])

    assert result == {i: str(i + offset) for i in pages}


def test_roman_front_matter_is_no_offset_but_still_a_page_that_prints_a_number():
    candidates = {1: roman(1), 2: roman(2), 3: roman(3), **printed(range(4, 11), 1)}

    result = infer_printed_labels(candidates, 10)

    assert result == {i: str(i + 1) for i in range(4, 11)}


def page(number, *texts, top=760.0):
    lines = [Line(page=number, bbox=(300.0, top + 12 * k, 330.0, top + 12 * k + 10), text=text,
                  size=10.0, bold=False, italic=False, font="Helvetica")
             for k, text in enumerate(texts)]
    return PageContent(number, 612.0, 792.0, lines, images=[])


def test_the_folios_printed_in_the_margin_are_read_in_any_of_their_forms():
    pages = [page(1, "Page 3 of 100"), page(2, "4"), page(3, "iv"), page(4, "Some words here")]

    assert printed_numbers(pages) == {1: [Folio(3, False)], 2: [Folio(4, False)],
                                      3: [Folio(4, True)]}


