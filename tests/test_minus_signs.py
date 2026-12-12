"""A soft hyphen (U+00AD) that opens a figure is the minus sign the font prints there: the
audit's font maps its minus glyph to U+00AD, which a browser does not show, and its "% Change"
column read "60.7%" for a fall of 60.7%. pdfplumber reads WinAnsi 0xAD the same way."""

import pypdfium2 as pdfium
import pytest
from testkit import needs, sample

from reflow.extract.lines import FIGURE_AHEAD, minus_signs
from reflow.extract.tables.ruled import cell_text
from reflow.extract.text import page_lines

AUDIT = sample("docaccess/07-financial-audit-comprehensive.pdf")


@pytest.mark.parametrize("raw, read", [
    ("­60.7%", "−60.7%"),                # a cell's figure
    ("$ (­5.0)", "$ (−5.0)"),             # after a currency sign or a bracket
    ("fell by ­.5 points", "fell by −.5 points"),
    ("infor­mation", "infor­mation"),      # a break point inside a word stays
    ("Form­1099", "Form­1099"),            # ... even before a digit
])
def test_a_soft_hyphen_that_opens_a_figure_is_a_minus(raw, read):
    assert minus_signs(raw) == read


@pytest.mark.parametrize("ahead, figure", [("5", True), (".5", True), ("5.", True),
                                           (".", False), (". ", False), ("a", False), ("", False)])
def test_what_follows_a_figures_sign(ahead, figure):
    # The character reader asks this of the two characters after a soft hyphen, and
    # minus_signs asks it of the text: "−.5" lost its sign in running text when only a digit
    # counted.
    assert bool(FIGURE_AHEAD.match(ahead)) is figure


def test_a_cells_negative_figure_keeps_its_minus():
    assert cell_text("­60.7%") == "−60.7%"



@needs(AUDIT)
def test_a_lines_negative_figure_keeps_its_minus():
    with pdfium.PdfDocument(AUDIT) as doc:
        texts = [line.text for line in page_lines(doc[23], 24)]
    assert "\u221260.7%" in texts and "\u221236.9%" in texts
    assert not any("\u00ad" + d in t for t in texts for d in "0123456789")
