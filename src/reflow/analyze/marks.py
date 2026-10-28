"""Inline marks: the check that none went stale (the layer itself is in the model: Mark,
Node.set_text, join_inline).

`check` is the last guard of the layer: a mark whose text no longer matches the node's text
is removed, and a lost semantic mark becomes an "ocr-mark-lost" fact.
"""

from __future__ import annotations

from reflow.model import SEMANTIC_MARKS, Document, Mark, Source


def check(doc: Document) -> int:
    """Remove every mark whose `text` is not what the node's text has at its range. A stale
    mark would put its style on the wrong words, so it goes; a semantic one (OCR doubt,
    insertion, deletion) is recorded as an "ocr-mark-lost" fact so a reviewer sees it. Returns
    the number removed. It never fires on a tested document: the text editors rebase marks."""
    removed = 0
    for node in doc.root.walk():
        if not node.marks:
            continue
        text = node.text or ""
        kept: list[Mark] = []
        for mark in node.marks:
            if mark.end <= len(text) and text[mark.start:mark.end] == mark.text:
                kept.append(mark)
                continue
            removed += 1
            if mark.kind in SEMANTIC_MARKS:
                node.fact("ocr-mark-lost", Source.OCR, f"A {mark.kind} mark could not be placed",
                          kind=mark.kind, text=mark.text)
        node.marks = kept
    return removed
