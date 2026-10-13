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

from reflow.model import Node, Role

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
    Code: "table-collapsed", named in web/src/lib/review.ts."""
    rows = [row for row in table.children if row.role == Role.TR]
    informative = [row for row in rows if any((cell.text or "").strip() for cell in row.children)]

    # A column collapse usually leaves several numeric values together in one data cell
    # across multiple rows. A single multi-number cell can be a label or a subtotal.
    data_rows = informative[1:] if len(informative) > 1 else informative
    collapsed_rows = 0
    for row in data_rows:
        numeric_cells = []
        for cell in row.children:
            if cell.role not in (Role.TD, Role.TH):
                continue
            values = tokens(cell.text or "")
            if len(values) >= 3 and all(is_number(token) for token in values):
                numeric_cells.append(len(values))
        if numeric_cells:
            collapsed_rows += 1
    if collapsed_rows >= 2:
        return "table-collapsed"

    return None


def heading_warning(heading: Node, siblings: Sequence[Node]) -> str | None:
    """A review `warn` code for a heading that is probably a fragment or a label rather
    than a section title, else None."""
    return _heading_warnings(siblings).get(id(heading))


def _heading_warnings(siblings: Sequence[Node]) -> dict[int, str]:
    """Flag obvious labels and adjacent, geometrically close short headings in one pass."""
    headings = [n for n in siblings if n.role in {
        Role.H1, Role.H2, Role.H3, Role.H4, Role.H5, Role.H6
    }]
    warnings: dict[int, str] = {}
    for heading in headings:
        text = " ".join((heading.text or "").split())
        normalized = text.casefold().strip(" .:;–—-")
        if ((normalized in {"tip", "caution"} and _callout_label(heading, siblings))
                or re.fullmatch(r"\d+(?:\.\d+)*", normalized)):
            warnings[id(heading)] = "heading-fragment"
    for left, right in zip(headings, headings[1:]):
        left_words = (left.text or "").split()
        right_words = (right.text or "").split()
        if (left.page == right.page and left.role == right.role
                and len(left_words) in (1, 2) and len(right_words) in (1, 2)
                and _nearby_headings(left, right)):
            warnings[id(left)] = warnings[id(right)] = "heading-fragment"
    return warnings


def _callout_label(heading: Node, siblings: Sequence[Node]) -> bool:
    """A TIP/CAUTION heading should sit beside the indented text it labels."""
    if not heading.bbox:
        return False
    reasons = " ".join(heading.attrs.get("why", []))
    if "hyphenated line ends" in reasons:
        return False
    try:
        index = next(i for i, node in enumerate(siblings) if node is heading)
    except StopIteration:
        return False
    for text_index in (index - 1, index + 1):
        if not 0 <= text_index < len(siblings):
            continue
        text = siblings[text_index]
        if text.role != Role.P or text.page != heading.page or not text.bbox:
            continue
        gap = text.bbox[0] - heading.bbox[2]
        vertical_overlap = min(heading.bbox[3], text.bbox[3]) - max(heading.bbox[1], text.bbox[1])
        vertical_gap = max(heading.bbox[1] - text.bbox[3], text.bbox[1] - heading.bbox[3], 0)
        if 4 <= gap <= 32 and (vertical_overlap >= 0 or vertical_gap <= 4):
            return True
    return False


def _nearby_headings(left: Node, right: Node) -> bool:
    """Whether short headings are close enough to plausibly be one split label."""
    if not left.bbox or not right.bbox:
        return False
    vertical_overlap = min(left.bbox[3], right.bbox[3]) - max(left.bbox[1], right.bbox[1])
    vertical_gap = max(left.bbox[1] - right.bbox[3], right.bbox[1] - left.bbox[3], 0)
    horizontal_gap = max(left.bbox[0] - right.bbox[2], right.bbox[0] - left.bbox[2], 0)
    return (vertical_overlap >= 0 or vertical_gap <= 2) and horizontal_gap <= 36


def flag_structure(root: Node) -> Counter[str]:
    """Set `warn` on every table and heading under `root` that the checks above flag,
    leaving any `warn` already set alone. Returns the count per code."""
    counts: Counter[str] = Counter()

    def visit(parent: Node) -> None:
        heading_warnings = _heading_warnings(parent.children)
        for node in parent.children:
            warning = None
            if node.role == Role.TABLE:
                warning = table_warning(node)
            elif node.role in {Role.H1, Role.H2, Role.H3, Role.H4, Role.H5, Role.H6}:
                warning = heading_warnings.get(id(node))
            if warning:
                if not node.attrs.get("warn"):
                    node.attrs["warn"] = warning
                    counts[warning] += 1
            visit(node)

    visit(root)
    return counts
