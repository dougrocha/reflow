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
_FOLD = str.maketrans({
    "‘": "'", "’": "'", "‚": "'", "‛": "'", "“": '"', "”": '"',
    "„": '"', "‟": '"', "‐": "-", "‑": "-", "‒": "-", "–": "-",
    "—": "-", "―": "-", "−": "-",
})
_SUPER = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹", "          ")
_NUMBER = re.compile(r"(?<![\w-])[-+−–±]?[$€£¥]?\d+(?:[.,]\d+)*%?")
_THOUSANDS = re.compile(r"^[-+±]?[$€£¥]?\d{1,3}(?:,\d{3})+(?:\.\d+)?%?$")
# The heuristic content a Docling table replaces must retain its letters and digits.
RECALL_MIN = 0.95


def tokens(text: str) -> list[str]:
    """Return whitespace-delimited tokens after compatibility and quote/dash folding.

    Surrounding punctuation is stripped, while internal punctuation remains; "12.5%"
    and "1,024" therefore stay whole. The normalization is shared by table checks.
    """
    out = []
    normalized = unicodedata.normalize("NFKC", text).translate(_FOLD).casefold()
    for raw in normalized.split():
        tok = raw.strip(_EDGE)
        if tok:
            out.append(tok)
    return out


def numbers(text: str) -> list[str]:
    """Extract normalized numeric values without joining across whitespace."""
    normalized = unicodedata.normalize("NFKC", text.translate(_SUPER)).translate(_FOLD)
    result = []
    for match in _NUMBER.finditer(normalized):
        value = match.group().replace("−", "-").replace("–", "-")
        if _THOUSANDS.fullmatch(value):
            value = value.replace(",", "")
        result.append(value)
    return result


def _letters_digits(texts: Sequence[str]) -> Counter[str]:
    """Multiset of NFKC, case-folded letters and digits in text."""
    chars = "".join(texts).translate(_SUPER).translate(_FOLD)
    normalized = unicodedata.normalize("NFKC", chars).casefold()
    return Counter(char for char in normalized if char.isalpha() or char.isdigit())


def _letters(texts: Sequence[str]) -> Counter[str]:
    """Multiset of letters used to identify a row's label across spacing changes."""
    chars = "".join(texts).translate(_SUPER).translate(_FOLD)
    normalized = unicodedata.normalize("NFKC", chars).casefold()
    return Counter(char for char in normalized if char.isalpha())


def _text(node: Node) -> list[str]:
    """Text content, excluding captions and TR row labels."""
    if node.role == Role.CAPTION:
        return []
    parts = list(node.attrs.get("labels", []))
    if node.text and node.role != Role.TR:
        parts.append(node.text)
    for child in node.children:
        parts.extend(_text(child))
    return parts


@dataclass(frozen=True)
class Comparison:
    """How a candidate table holds the content it would replace."""
    recall: float                      # share of the replaced tokens (as a multiset) it holds
    missing_numbers: tuple[str, ...]   # numeric tokens of the replaced content it lacks
    split_rows: int                    # replaced table rows whose numbers no candidate row holds

    def problem(self) -> str | None:
        """Why the candidate must not be adopted, or None."""
        reasons = []
        if self.missing_numbers:
            shown = ", ".join(self.missing_numbers[:5])
            if len(self.missing_numbers) > 5:
                shown += ", …"
            reasons.append(f"numeric values missing: {shown}")
        if self.split_rows:
            reasons.append(f"numeric values split across rows: {self.split_rows}")
        if self.recall < RECALL_MIN:
            reasons.append(f"text recall {self.recall:.2f} below {RECALL_MIN}")
        return "; ".join(reasons) or None


def compare(replaced: Sequence[Node], candidate: Node) -> Comparison:
    """Compare a candidate TABLE with the heuristic nodes it would replace (tables, figures,
    text blocks). Row checks apply only to replaced TABLE nodes; text blocks have no rows.
    Captions are not content. Row labels and captions are excluded, as in the hybrid
    engine's former text collector."""
    wanted = [part for node in replaced for part in _text(node)]
    have = _text(candidate)
    wanted_count = _letters_digits(wanted)
    have_count = _letters_digits(have)
    total = sum(wanted_count.values())
    recall = sum((wanted_count & have_count).values()) / total if total else 1.0

    wanted_numbers = Counter(number for value in wanted for number in numbers(value))
    have_numbers = Counter(number for value in have for number in numbers(value))
    missing = tuple(number for number, count in (wanted_numbers - have_numbers).items()
                    for _ in range(count))

    candidate_rows = [row for row in candidate.children if row.role == Role.TR]
    replaced_tables = [node for node in replaced if node.role == Role.TABLE]
    candidate_cols = max(
        (sum(cell.attrs.get("colspan", 1) for cell in row.children)
         for row in candidate_rows), default=0)
    # Row positions are comparable only when both tables have the same shape. When
    # extraction flattened or split rows, the global numeric multiset checks values.
    comparable_rows = any(
        len([child for child in table.children if child.role == Role.TR]) == len(candidate_rows)
        and max((sum(cell.attrs.get("colspan", 1) for cell in row.children)
                 for row in table.children if row.role == Role.TR), default=0) == candidate_cols
        for table in replaced_tables
    )
    split_rows = 0
    for node in replaced_tables if comparable_rows else ():
        for row in (child for child in node.children if child.role == Role.TR):
            row_parts = [part for cell in row.children for part in _text(cell)]
            row_numbers = Counter(number for value in row_parts for number in numbers(value))
            row_letters = _letters(row_parts)
            # When a row has letters, a candidate row must preserve those letters as
            # well as all its numbers. This tolerates spacing and punctuation changes.
            if row_numbers and not any(
                    not (row_numbers - Counter(
                        number for cell in candidate_row.children
                        for value in _text(cell) for number in numbers(value)))
                    and (not row_letters or (
                        sum((row_letters & _letters([
                            part for cell in candidate_row.children for part in _text(cell)
                        ])).values()) / sum(row_letters.values()) >= RECALL_MIN
                    ))
                    for candidate_row in candidate_rows):
                split_rows += 1
    return Comparison(recall, missing, split_rows)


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
