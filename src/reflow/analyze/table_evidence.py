"""Evidence about tables, from their values rather than their character counts.

Two uses share the tokens below:
  * hybrid adoption (`compare`): a Docling table may replace heuristic content only if it
    keeps every value of it whole and keeps each heuristic row's numbers in one row. A
    multiset of letters and digits can't tell 12 from 21 (#15).
  * the review queue (`flag_structure`): tables and headings whose shape says the
    conversion is probably wrong get a `warn` code, so a document with known structural
    failures doesn't show "No issues" (#16).
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

from reflow.model import Node

# Punctuation around a value that isn't part of it: "(12.5)," → "12.5". Signs, decimal
# points, percent and currency marks inside or leading a value are kept.
_EDGE = "()[]{}\"'“”‘’,;:!?…*†‡§"
NUMBER = re.compile(r"^[-+−–]?[$€£¥]?\d[\d,.]*%?$")


def tokens(text: str) -> list[str]:
    """The whole values in `text`: NFKC, casefolded, split on whitespace, with surrounding
    punctuation (_EDGE) stripped and empty pieces dropped. "12.5%" and "1,024" stay one token."""
    out = []
    for raw in unicodedata.normalize("NFKC", text).casefold().split():
        tok = raw.strip(_EDGE)
        if tok:
            out.append(tok)
    return out


def is_number(token: str) -> bool:
    return NUMBER.match(token) is not None


@dataclass(frozen=True)
class Comparison:
    """How a candidate table holds the content it would replace."""
    recall: float                      # share of the replaced tokens (as a multiset) it holds
    missing_numbers: tuple[str, ...]   # numeric tokens of the replaced content it lacks
    split_rows: int                    # replaced table rows whose numbers no candidate row holds

    def problem(self) -> str | None:
        """Why the candidate must not be adopted, or None."""
        raise NotImplementedError


def compare(replaced: Sequence[Node], candidate: Node) -> Comparison:
    """Compare a candidate TABLE with the heuristic nodes it would replace (tables, figures,
    text blocks). Row checks apply only to replaced TABLE nodes; text blocks have no rows.
    Captions are not content (see hybrid._text)."""
    raise NotImplementedError


def table_warning(table: Node) -> str | None:
    """A review `warn` code for a TABLE whose shape is probably wrong, else None.
    Codes are "table-…" strings named in web/src/lib/review.ts."""
    raise NotImplementedError


def heading_warning(heading: Node, siblings: Sequence[Node]) -> str | None:
    """A review `warn` code for a heading that is probably a fragment or a label rather
    than a section title, else None."""
    raise NotImplementedError


def flag_structure(root: Node) -> Counter[str]:
    """Set `warn` on every table and heading under `root` that the checks above flag,
    leaving any `warn` already set alone. Returns the count per code."""
    raise NotImplementedError
