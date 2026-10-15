"""The document title, chosen from evidence rather than font size alone (phase-next U7; #49).

`layout.choose_title` takes the largest-font heading on the first page with headings, so
naca-ocr.pdf publishes "6'17 #i 5". This module scores the candidates and records why, and
reflow.convert calls it instead; `layout.choose_title` stays until the layout split (U40).

Candidates, each with its own prior: the XMP/Info title (meta), the first bookmark when it
sits on page 1, the largest heading on the first text page, the H1 Docling found, and the
file name as the last resort. Each is scored on letter share, unicode errors, word count,
position and agreement with the others; the best wins, and a weak winner carries
Fact("title-suspect") on the document (severity error, so it shows in review.json).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from reflow.model import Fact, Node

MIN_LETTER_SHARE = 0.6
MAX_WORDS = 30
MIN_WORDS = 1


@dataclass(frozen=True)
class Candidate:
    text: str
    origin: str            # "meta" | "bookmark" | "heading" | "docling" | "filename"
    page: int | None = None
    font_size: float | None = None
    unicode_errors: int = 0


@dataclass
class TitleChoice:
    text: str
    origin: str
    score: float
    facts: list[Fact] = field(default_factory=list)   # to append to doc.root.facts
    rejected: list[tuple[Candidate, str]] = field(default_factory=list)


def candidates(nodes: list[Node], meta_title: str | None, bookmark_title: str | None,
               filename: str) -> list[Candidate]:
    """Every candidate, in preference order on a tie."""
    raise NotImplementedError("phase-next U7: title.candidates")


def score(c: Candidate, others: list[Candidate]) -> tuple[float, str | None]:
    """(score 0..1, rejection reason or None). Letters < MIN_LETTER_SHARE or any unicode
    error rejects outright; agreement with another candidate (same words) adds."""
    raise NotImplementedError("phase-next U7: title.score")


def choose_title(nodes: list[Node], meta_title: str | None, bookmark_title: str | None,
                 filename: str) -> TitleChoice:
    """The title to publish and the facts explaining it. The filename fallback always
    carries Fact("title-suspect"), as does a winner scoring under SUSPECT_SCORE."""
    raise NotImplementedError("phase-next U7: title.choose_title")


SUSPECT_SCORE = 0.5
