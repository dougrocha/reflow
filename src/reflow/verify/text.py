"""Text for matching: the normal form both sides are brought to, the tokens, and the folds that
only pair an altered run with its source. Pure.

Matching is exact on the normal form. It does not fold diacritics or case: a change that only
differs after folding is an alteration (subkind diacritics or case), not a match.
"""

from __future__ import annotations

import re
import unicodedata

_QUOTES = {"\u02bc": "'", "\u2018": "'", "\u2019": "'", "\u201a": "'", "\u201b": "'",
           "\u2032": "'", "\u201c": '"', "\u201d": '"', "\u201e": '"', "\u201f": '"',
           "\u2033": '"'}
_DASHES = {c: "-" for c in "\u2010\u2011\u2012\u2013\u2014\u2015\u2212\ufe58\ufe63\uff0d"}
# Trademark, registered and copyright marks, which a candidate sets in a superscript of its own or
# joins to the word, are not compared.
_MARKS = re.compile("[\u00ae\u2122\u2120\u00a9]")
_TABLE = str.maketrans({**_QUOTES, **_DASHES})
# Zero-width and bidi controls, the soft hyphen, and private-use glyphs (pdftotext writes a
# symbol font's bullets and arrows there): none is text to compare.
_INVISIBLE = re.compile("[\u00ad\u200b-\u200f\u202a-\u202e\u2060\ufeff\ue000-\uf8ff]")
# A control character is no text: the converter publishes one as a space (reflow.render.published),
# and the source's reading of a font that maps its space glyph to one (BEL) is read alike.
_CONTROL = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")
# The pieces of a tall bracket, brace or parenthesis (U+239B-23AD, the bar and rule of U+23AF and
# U+23D0) are drawing, no text: the converter publishes the private-use readings of them as these
# (reflow.extract.fonts.code_meaning), and a source reads them in private use, or as controls.
_PIECES = re.compile("[\u239b-\u23ad\u23af\u23d0]")
# A word broken at a line end: a hyphen after a letter, a newline, a lowercase letter.
_HYPHEN_BREAK = re.compile(r"(?<=[^\W\d_])-[ \t]*\n[ \t]*(?=[^\W\d_A-Z\u00c0-\u00de])")
# Leaders and fill lines ("........", "_____", ". . . .") are layout, not words.
_LEADERS = re.compile(r"(?:(?<=\s)|^)(?:[._=*~\-]\s?){3,}(?=\s|$)|[._]{3,}")
_MARKER = re.compile(r"^(?:\(?[A-Za-z0-9]{1,2}[.)]|\(?[ivxIVX]{1,4}[.)]|o)$")


def normalize(text: str) -> str:
    """NFKC, one quote and one dash, no ligatures, no invisible characters, a control character
    or a bracket piece read as a space, hyphenated line breaks joined, whitespace collapsed to
    single spaces.
    Newlines count only for the hyphen join."""
    text = unicodedata.normalize("NFKC", _MARKS.sub("", text)).translate(_TABLE)
    text = _INVISIBLE.sub("", _PIECES.sub(" ", _CONTROL.sub(" ", text)))
    text = _HYPHEN_BREAK.sub("", text)
    text = _LEADERS.sub(" ", text)
    return " ".join(text.split())


def has_alnum(token: str) -> bool:
    return any(c.isalnum() for c in token)


def tokens(text: str) -> list[str]:
    """The words of `text` in its normal form. A token with no letter or digit (a bullet, a rule,
    a lone dash) is not a word."""
    return [t for t in normalize(text).split(" ") if t and has_alnum(t)]


def is_marker(token: str) -> bool:
    """A list marker that a candidate may draw with CSS instead of text: "1.", "a)", "(iv)", or the
    "o" a word processor's bullet leaves."""
    return bool(_MARKER.match(token))


def fold_diacritics(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", text) if unicodedata.category(c) != "Mn")


def skeleton(text: str) -> str:
    """Letters and digits only, folded: for finding the source a changed run came from and for
    comparing with OCR, which cannot read diacritics reliably."""
    return "".join(c for c in fold_diacritics(text).casefold() if c.isalnum())


def digits(text: str) -> list[str]:
    return re.findall(r"\d+(?:[.,]\d+)*", text)


def alter_subkind(source: str, candidate: str) -> str:
    """What kind of change turned `source` into `candidate`, from the least to the most: spacing
    (the same characters, other spaces), diacritics, case, punctuation (the same letters and
    digits), numbers, else words."""
    s, c = "".join(source.split()), "".join(candidate.split())
    if s == c:
        return "spacing"
    if fold_diacritics(s) == fold_diacritics(c):
        return "diacritics"
    if s.casefold() == c.casefold():
        return "case"
    if fold_diacritics(s).casefold() == fold_diacritics(c).casefold():
        return "diacritics"
    if skeleton(s) == skeleton(c):
        return "punctuation"
    if digits(source) != digits(candidate):
        return "numbers"
    return "words"


def dehyphenated(text: str) -> str:
    """`text` with its hyphens and spaces gone: the form in which "inter- national" and
    "international" are one word."""
    return "".join(c for c in text if c != "-" and not c.isspace())
