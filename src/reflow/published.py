"""The last rule before a published file is written: its text holds no control character and no
private-use character. The pages, the index, the contents, the manifest, the review queue and the
Ask passages all follow it.

Extraction maps the ones that have a meaning (extract.fonts.code_meaning, and a control glyph
with no ink is a space: reflow.extract.chars). What is left has none: reflow.ingest.text_trust counts the
same characters as text no layer means (a C0 control other than whitespace, a private-use code
point). Neither is valid in HTML: a browser draws an empty box and a screen reader stumbles.

  pdfium's soft-break mark (U+0002)  is removed: it stands for the hyphen of a word broken over a
                                     line end, and running text joins such a word.
  any other C0 or C1 control         becomes a space: no font gives one a letter, and when one
                                     reaches a page it stood where a blank glyph was drawn (a
                                     font that maps its space to BEL). A space never joins two
                                     words; a stray space inside one is the lesser harm.
  a private-use character            is removed: it is a picture of an icon font or a letter a
                                     broken /ToUnicode lost, and has no text to speak. A lost
                                     letter is already a review item (the line's unicode errors).

Each character is decided on its own, so a prefix publishes to a prefix of the published text:
`published_range` moves a range over a text to the same letters of its published form. A reader
that looks up published words in the model's text (analyze.decisions_apply) compares the
published forms.

document.json is the model, not a published page: it keeps what extraction read.

reflow verify reads source and output alike: its normal form drops private-use characters and
reads a control character as a space (reflow.verify.text).
"""

from __future__ import annotations

import re

from reflow.pdfobjects import SOFT_BREAK

CONTROL = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")   # not tab, newline, return
PRIVATE_USE = re.compile("[-\U000f0000-\U0010fffd]")


def published(text: str) -> str:
    """`text` with no control or private-use character (see the module notes)."""
    return PRIVATE_USE.sub("", CONTROL.sub(" ", text.replace(SOFT_BREAK, "")))


def published_range(text: str, start: int, end: int) -> tuple[int, int]:
    """Where `text[start:end]` lies in `published(text)`; empty when none of it is left."""
    return len(published(text[:start])), len(published(text[:end]))


def published_json(value):
    """A JSON value with every string in it `published`."""
    if isinstance(value, str):
        return published(value)
    if isinstance(value, list):
        return [published_json(v) for v in value]
    if isinstance(value, dict):
        return {k: published_json(v) for k, v in value.items()}
    return value
