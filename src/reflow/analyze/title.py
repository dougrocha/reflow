"""The document title, chosen from evidence rather than font size alone (phase-next U7; #49).

`layout.choose_title` takes the largest-font heading on the first page with headings, so
naca-ocr.pdf publishes "6'17 #i 5". This module scores the candidates and records why, and
reflow.convert calls it instead; `layout.choose_title` stays until the layout split (U40).

Candidates, each with its own prior: the XMP/Info title (meta), the first bookmark when it
sits on page 1, the H1 Docling found, the largest heading on the first text page followed
by the remaining headings, and the file name as the last resort. Each is scored on letter
share, OCR quality, unicode errors, word count,
position and agreement with the others; the best wins, and a weak winner carries
Fact("title-suspect") on the document (severity error, so it shows in review.json).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from reflow.analyze.text_quality import ocr_noise_reason
from reflow.model import Fact, Node, Role, Source

MIN_LETTER_SHARE = 0.6
# Punctuation ordinary titles use ("Form W-9 (Rev. March 2024)"); left out of the letter share
# so it measures letters against digits and stray symbols, not against brackets and hyphens.
TITLE_PUNCTUATION = frozenset("()[]-–—.,:;'’\"/&")
MAX_WORDS = 30
MIN_WORDS = 1
SUSPECT_SCORE = 0.5

# Titles that tools write when the author set none. The whole trimmed title must match, so
# "Document Management Guide" and "PDF Accessibility Primer" stay usable.
GENERIC_TITLE = re.compile(r"untitled( document)?|document\d*|pdf|microsoft word - .*",
                           re.IGNORECASE)
PRIOR = {"meta": 0.6, "bookmark": 0.6, "heading": 0.5, "docling": 0.5, "filename": 0.2}
AGREEMENT = 0.3
DOCLING_FONT = 1000.0  # Docling's marker for a title (docling_layout.py)
HEADING_ROLES = (Role.H1, Role.H2, Role.H3, Role.H4, Role.H5, Role.H6)


@dataclass(frozen=True)
class Candidate:
    text: str
    origin: str            # "meta" | "bookmark" | "heading" | "docling" | "filename"
    page: int | None = None
    font_size: float | None = None
    unicode_errors: int = 0
    ocr: bool = False
    confidence: float = 1.0


@dataclass
class TitleChoice:
    text: str
    origin: str
    score: float
    facts: list[Fact] = field(default_factory=list)   # to append to doc.root.facts
    rejected: list[tuple[Candidate, str]] = field(default_factory=list)


def _is_docling_title(node: Node) -> bool:
    return node.role == Role.H2 and node.attrs.get("font_size") == DOCLING_FONT


def _errors(node: Node) -> int:
    return int(node.attrs.get("unicode_errors", 0) or 0)


def _heading_candidate(node: Node, origin: str) -> Candidate:
    return Candidate((node.text or "").strip(), origin, node.page,
                     node.attrs.get("font_size"), _errors(node),
                     node.source == Source.OCR, node.confidence)


def candidates(nodes: list[Node], meta_title: str | None, bookmark_title: str | None,
               filename: str) -> list[Candidate]:
    """Every candidate, in preference order on a tie. Docling's title comes before the
    heading candidate, so on equal scores the Docling H2 wins."""
    out: list[Candidate] = []
    if meta_title and meta_title.strip():
        out.append(Candidate(meta_title.strip(), "meta"))
    if bookmark_title and bookmark_title.strip():
        out.append(Candidate(bookmark_title.strip(), "bookmark"))

    docling = next((n for n in nodes if _is_docling_title(n) and n.text and n.text.strip()),
                   None)
    if docling is not None:
        out.append(_heading_candidate(docling, "docling"))

    headings = [n for n in nodes if n.role in HEADING_ROLES and not _is_docling_title(n)
                and n.text and n.text.strip()]
    if headings:
        first_page = headings[0].page
        top = max((n for n in headings if n.page == first_page),
                  key=lambda n: n.attrs.get("font_size", 0) or 0)
        out.append(_heading_candidate(top, "heading"))
        out.extend(_heading_candidate(n, "heading") for n in headings if n is not top)

    out.append(Candidate((filename or "").strip(), "filename"))
    return out


def _words(text: str) -> frozenset[str]:
    return frozenset(word.casefold() for word in text.split())


def score(c: Candidate, others: list[Candidate]) -> tuple[float, str | None]:
    """(score 0..1, rejection reason or None). Letters < MIN_LETTER_SHARE or any unicode
    error rejects outright; agreement with another candidate (same words) adds."""
    text = c.text.strip()
    if not text:
        return 0.0, "no text"
    if c.unicode_errors > 0:
        return 0.0, f"{c.unicode_errors} unicode errors"
    if c.origin in ("heading", "docling") and c.confidence < 0.5:
        return 0.0, "low-confidence heading"
    if c.ocr:
        if sum(ch.isalpha() for ch in text) < 3:
            return 0.0, "OCR fragment has fewer than 3 letters"
        if reason := ocr_noise_reason(text):
            return 0.0, reason
    chars = [ch for ch in text if not ch.isspace() and ch not in TITLE_PUNCTUATION]
    if not chars:
        return 0.0, "no letters"
    share = sum(ch.isalpha() for ch in chars) / len(chars)
    if share < MIN_LETTER_SHARE:
        return 0.0, f"letter share {share:.2f} below {MIN_LETTER_SHARE}"
    if GENERIC_TITLE.fullmatch(text):
        return 0.0, "generic title from the metadata or the tool that wrote the file"

    value = PRIOR[c.origin]
    if not MIN_WORDS <= len(text.split()) <= MAX_WORDS:
        value /= 2
    words = _words(text)
    if any(o.origin != c.origin and _words(o.text) == words
           for o in others if o.text and o.text.strip()):
        value += AGREEMENT
    return min(value, 1.0), None


def choose_title(nodes: list[Node], meta_title: str | None, bookmark_title: str | None,
                 filename: str) -> TitleChoice:
    """The title to publish and the facts explaining it. The filename fallback always
    carries Fact("title-suspect"), as does a winner scoring under SUSPECT_SCORE."""
    cands = candidates(nodes, meta_title, bookmark_title, filename)
    scored: list[tuple[float, str | None]] = []
    for i, c in enumerate(cands):
        scored.append(score(c, cands[:i] + cands[i + 1:]))

    accepted = [i for i, (_, reason) in enumerate(scored) if reason is None]
    if accepted:
        # Strictly greater keeps the earlier candidate on a tie.
        best = accepted[0]
        for i in accepted[1:]:
            if scored[i][0] > scored[best][0]:
                best = i
    else:
        best = len(cands) - 1  # the filename, always the last candidate
    winner, best_score = cands[best], scored[best][0]

    rejected: list[tuple[Candidate, str]] = []
    for i, c in enumerate(cands):
        if i == best:
            continue
        reason = scored[i][1] or f"score {scored[i][0]:.2f} lost to the {winner.origin}"
        rejected.append((c, reason))

    facts: list[Fact] = []
    data = {"origin": winner.origin, "score": round(best_score, 2)}
    if not accepted:
        facts.append(Fact("title-suspect", Source.HEURISTIC,
                          f"no title candidate passed the checks; published the file name "
                          f"{winner.text!r}", data))
    elif winner.origin == "filename":
        facts.append(Fact("title-suspect", Source.HEURISTIC,
                          f"the file name {winner.text!r} is the title; the metadata and "
                          f"headings were rejected or weaker", data))
    elif best_score < SUSPECT_SCORE:
        facts.append(Fact("title-suspect", Source.HEURISTIC,
                          f"the best title {winner.text!r} scores {best_score:.2f}, under "
                          f"{SUSPECT_SCORE}", data))

    return TitleChoice(text=winner.text, origin=winner.origin, score=best_score,
                       facts=facts, rejected=rejected)
