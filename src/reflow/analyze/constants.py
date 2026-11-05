"""Tunables and patterns that more than one layout module reads."""

from __future__ import annotations

import re

from reflow.model import Role


# Headings: at least this much larger than body text, or bold and short.
HEADING_SCALE = 1.15

# A page reference at the end of a line: "Emergency Fund ....1201", "Tax ..... 3, 10, 15".
PAGE_REFERENCE = re.compile(r"\.{3,}\s*\d[\d,\s–-]*$")

# Dot leaders: "Office for Civil Rights ........ 339" in an index or a table of contents.
DOT_LEADER = re.compile(r"\.{4,}|(\.\s){4,}")

# An index entry that ends in page numbers without leaders: "Losses 23", "Tax 3, 10, 15".
INDEX_REFERENCE = re.compile(r"\s\d[\d,\s–-]*$")

TERMINAL = (".", ":", ";", "?", "!", ",")

# Bullets, "1." / "12)", "(1)", "a." / "(a)", "iv." / "(iv)". Parenthesized numbers stop
# at two digits so phone area codes like "(520) 555-0100" aren't list markers. The bullet
# set includes every glyph in PUA_BULLETS.
LIST_MARKER = re.compile(r"^([•◦▪▫●○■□‣⁃➢✓◆❖➔⇨\-–—*·]|[0-9]{1,3}[.)]|\([0-9]{1,2}\)|\(?[a-z][.)]"
                         r"|\(?[ivx]{1,4}[.)])\s+", re.I)
# Two legal labels run together, the outer one opening the inner: "(a)(1) The Judicial", "(A)(i)"
LEGAL_CHAIN = re.compile(r"^(\((?:[a-z]{1,4}|[A-Z]{1,4}|\d{1,2})\))(\((?:[a-z]{1,4}|[A-Z]{1,4}|\d{1,2})\))\s+")
# Repeated context at the top of a page ("CARDIOLOGY (continued)"): not a new section.
CONTINUED = re.compile(r"\(\s*continued\s*\)\s*$", re.I)

# A caption sets its label apart: "Table 3. Error rates", "Figure 5: ...". "Table 3 shows
# that ..." is body text that mentions a table. (CAPTION above also finds figure labels.)
CAPTION_BLOCK = re.compile(r"^(figure|fig\.|chart|exhibit|image|table)\s+[A-Z]{0,2}-?[0-9]+"
                           r"(-[0-9]+|-[A-Z])?[a-z]?\s*[.:]", re.I)  # also "Table A-1.", "Table ES-1:", "Figure 4-A."

BULLET_GLYPHS = "•◦▪▫●○■□‣⁃➢✓◆❖➔⇨"  # unambiguous bullets: a list on their own
# A callout's label on its own line ("TIP", "CAUTION:", "REMEMBER"): it names the note that follows
CALLOUT_LABEL = re.compile(r"^(TIP|CAUTION|NOTE|WARNING|IMPORTANT|REMEMBER|REMINDER)\s*:?$")
# The label of a line of a form, set in capitals beside its picture or in the list that explains
# it ("LINE 11", "LINE 24a LINE 24d", "Insured's name (LINE 4)"). It points at a line of the
# form: text, never a heading. Matched on the text without its spaces, since OCR runs these
# together ("LINE33") or splits them ("J. LI N E 24a": a stray column letter and its full stop
# may lead). Capitals only: "Line 7" is how a tax guide names a heading for the line's rules.
FORM_LINE_LABEL = re.compile(r"(?:[A-Z]\.)?(?:LINE\d{1,2}[a-z]?)+")
FORM_LINE_REFERENCE = re.compile(r"[^()]{1,40}\(LINE\s*\d{1,2}[a-z]?\)")


def is_form_line_label(text: str) -> bool:
    """Whether the text only names a line of a form: "LINE 1a LINE 2", "LINE33", or a short
    caption that ends in the line it points at ("ID number (LINE 1a)")."""
    compact = "".join(text.split())
    return (FORM_LINE_LABEL.fullmatch(compact) is not None
            or FORM_LINE_REFERENCE.fullmatch(text.strip()) is not None)

# A wrapped line of a list item sits right of its marker by this many font sizes or more
# (the hanging indent). A line at or left of the marker, with no marker, ends the item.
HANGING_MIN = 0.5

# A line belongs to a list item when it sits at the item's text x (the x of the first character
# after the marker), within this share of the font size. Right of the marker is not enough: a
# paragraph's first line can be indented just past the marker, and its later lines fall back.
ALIGN_TOL = 0.3

ROMAN_VALUES = {"i": 1, "v": 5, "x": 10}

# A drawing with this many rules (table grid, boxed table) is a ruled table: its text is read
# row by row, never split into columns.
MIN_RULED_RULES = 4

# Lines whose middles sit within this many points of each other form a centred block (a title).
CENTRE_TOL = 3.0

# Blocks this short (words) are fragments: table cells, form labels, chart labels.
SHORT_BLOCK_WORDS = 3

WORKSHEET_SUB_START = BULLET_GLYPHS + "{}"  # a bullet or a bracket: a sub-list, its own block

# How a region's reading order was found (xy_cut's second result; the max over regions).
SPLIT_NONE, SPLIT_COLUMNS, SPLIT_SOFT = 0, 1, 2
SPLIT_NAMES = {SPLIT_NONE: "single reading order", SPLIT_COLUMNS: "columns (clean gutters)",
               SPLIT_SOFT: "columns (soft gutter, crossed by a few lines)"}

HEADING_ROLES = [Role.H1, Role.H2, Role.H3, Role.H4, Role.H5, Role.H6]

# Lines that stay in the text flow when they sit inside a chart: its caption (with the title and
# subtitle set under it, which may be larger), its notes and source (with the lines set directly
# against them: a wrapped note, or a footnote just above). Everything else inside the chart is a label.
CAPTION_KEPT = re.compile(r"^(figure|fig\.|chart|exhibit|image|table)\s+[A-Z]?-?[0-9]+(-[0-9]+)?[a-z]?\s*[.:]",
                          re.I)  # "Figure D-1." too (CAPTION_BLOCK has digits only)

# A form's numbered section title: "3. PROPERTY IDENTIFICATION INFORMATION", "Section 1. Applicant".
NUMBERED_TITLE = re.compile(r"^(?:section\s+)?\d{1,2}\.\s+[A-Z]", re.I)
