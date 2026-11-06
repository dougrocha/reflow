"""Printed-text grammar the extraction and the analysis both read. It imports nothing from
reflow: a pattern here is a fact about how documents are printed, not about either stage.

Caption labels ("Table 3", "Figure D-1") are read at several strictnesses, each named for the
question it answers; the variants differ on purpose and are not interchangeable."""

import re

# A caption sets its label apart: "Table 3. Error rates", "Figure 5: ...". "Table 3 shows
# that ..." is body text that mentions a table.
CAPTION_BLOCK = re.compile(r"^(figure|fig\.|chart|exhibit|image|table)\s+[A-Z]{0,2}-?[0-9]+"
                           r"(-[0-9]+|-[A-Z])?[a-z]?\s*[.:]", re.I)  # also "Table A-1.", "Table ES-1:", "Figure 4-A."
# A caption label inside a chart stays in the text flow, with the title and subtitle set under
# it, which may be larger. At most one letter before the number.
CAPTION_KEPT = re.compile(r"^(figure|fig\.|chart|exhibit|image|table)\s+[A-Z]?-?[0-9]+(-[0-9]+)?[a-z]?\s*[.:]",
                          re.I)  # "Figure D-1." too (CAPTION_BLOCK has digits only)
# A caption label with its title and no punctuation: "Table D-1 Requirements Verification"
CAPTION_TITLE = re.compile(r"^(figure|fig\.|chart|exhibit|table)\s+[A-Z]{0,2}-?[0-9]+(-[0-9]+|-[A-Z])?\s+[A-Za-z]",
                           re.I)
# A figure label as a figure's text: a plain number, no punctuation needed.
CAPTION_LABEL = re.compile(r"^(figure|fig\.|chart|exhibit|image|table)\s+[0-9]+[a-z]?\b", re.I)
# The start of a caption in a table's cells: the label and a digit, a space optional.
CAPTION_START = re.compile(r"^(table|figure|fig\.|chart|exhibit)\s*[0-9]", re.I)
