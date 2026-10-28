"""Conservative checks for OCR text used as navigation or a document title."""

import re
from collections.abc import Iterable
from typing import Any

from reflow.model import Source


def ocr_noise_reason(text: str, unicode_errors: int = 0) -> str | None:
    """Explain visible OCR corruption without guessing corrections or requiring a dictionary.

    These checks apply only to OCR. Suspect text can still be read as a paragraph, but
    its font size is insufficient evidence for promoting it to document navigation.
    """
    if unicode_errors:
        return "unmapped characters in OCR text"
    chars = [ch for ch in text if not ch.isspace() and ch not in "()[]-–—.,:;'’\"/&"]
    if not chars or sum(ch.isalpha() for ch in chars) / len(chars) < 0.6:
        return "low letter share in OCR text"
    if re.search(r"\d+[^\W\d_]{3,}|[^\W\d_]{3,}\d+[^\W\d_]", text):
        return "digits inside OCR words"
    for word in re.findall(r"[^\W\d_]+", text):
        if (word.lower() != word.upper()
                and not (word.islower() or word.isupper() or word.istitle())):
            return "implausible capitalization in OCR words"
    return None


def ocr_gate(lines: Iterable[Any]) -> str | None:
    """Why OCR text may not be navigation or a title: the first noise reason over the OCR lines
    (anything with `.ocr`, `.text` and `.unicode_errors`), None when every line passes. Born-digital
    lines always pass. The one rule for "may this OCR text be a heading"; the grading of OCR words
    (#83) extends it here."""
    for line in lines:
        if getattr(line, "ocr", False):
            if reason := ocr_noise_reason(line.text, getattr(line, "unicode_errors", 0)):
                return reason
    return None


def node_gate(node: Any) -> str | None:
    """`ocr_gate` for a tree node (a heading, a paragraph joined into a title): OCR-origin nodes
    go through the same lexical checks as OCR lines."""
    if node.source != Source.OCR:
        return None
    return ocr_noise_reason(node.text or "", int(node.attrs.get("unicode_errors", 0) or 0))
