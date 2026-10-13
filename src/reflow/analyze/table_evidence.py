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
# The heuristic content a Docling table replaces must be present as whole tokens.
RECALL_MIN = 0.95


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
    # Superscript digits commonly mark footnotes. NFKC (inside tokens) would otherwise
    # turn e.g. ¹ into a numeric value; discard those marks before tokenizing.
    superscripts = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹", "          ")

    def content_tokens(values: Sequence[str]) -> list[str]:
        result = []
        for value in values:
            raw = tokens(value.translate(superscripts))
            i = 0
            while i < len(raw):
                token = raw[i]
                # A line or cell may split a decimal/grouped value at whitespace:
                # "12 .5" and "1 024" still mean 12.5 and 1024.
                if i + 1 < len(raw):
                    next_token = raw[i + 1]
                    if re.fullmatch(r"\.\d+", next_token) and re.fullmatch(r"\d+", token):
                        token += next_token
                        i += 1
                    elif (re.fullmatch(r"\d{1,3}", token)
                          and re.fullmatch(r"\d{3}", next_token)):
                        token += next_token
                        i += 1
                if token.endswith(".") and is_number(token[:-1]):
                    token = token[:-1]
                if is_number(token):
                    token = token.replace("−", "-").replace("–", "-")
                    # Commas between digit groups are thousands separators. A decimal
                    # point remains significant (1.024 is not assumed to mean 1024).
                    token = re.sub(r"(?<=\d),(?=\d{3}(?:\D|$))", "", token)
                result.append(token)
                i += 1
        return result

    wanted = [part for node in replaced for part in _text(node)]
    have = _text(candidate)
    wanted_tokens = content_tokens(wanted)
    have_tokens = content_tokens(have)
    wanted_count, have_count = Counter(wanted_tokens), Counter(have_tokens)
    total = sum(wanted_count.values())
    recall = sum((wanted_count & have_count).values()) / total if total else 1.0
    missing = tuple(token for token, count in (wanted_count - have_count).items()
                    if is_number(token) for _ in range(count))

    candidate_rows = [row for row in candidate.children if row.role == Role.TR]
    split_rows = 0
    for node in replaced:
        if node.role != Role.TABLE:
            continue
        for row in (child for child in node.children if child.role == Role.TR):
            row_tokens = [token for cell in row.children
                          for token in content_tokens(_text(cell))]
            row_numbers = Counter(token for token in row_tokens if is_number(token))
            row_labels = {token for token in row_tokens if not is_number(token)}
            # When a row has labels, the candidate row must share one so a value moved
            # between labels does not count as preserving the original row's value.
            if row_numbers and not any(
                    not (row_numbers - Counter(token for cell in candidate_row.children
                                                for token in content_tokens(_text(cell))
                                                if is_number(token)))
                    and (not row_labels or row_labels & {
                        token for cell in candidate_row.children
                        for token in content_tokens(_text(cell)) if not is_number(token)
                    })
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
