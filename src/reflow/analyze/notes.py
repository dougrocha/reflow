"""Footnotes: NOTE nodes and their references (phase-next U22; #18 via #59).

Footnotes "stay inline where they fall" (TODO.md). A footnote block is a paragraph at the
foot of a page, set smaller than the body, that starts with a marker (a number, *, †, a
letter) which also appears as a reference in the page's body text (a superscript run, or a
bracketed number). After U22:

  * the block becomes Role.NOTE with attrs {"marker": "3"}, placed at the end of its page's
    flow (after the body, before the next page) so reading order is not interrupted;
  * the body node carrying the reference gets Span(start, end, "noteref", note.id);
  * the renderer emits <a role="doc-noteref" href="#n-<id>">3</a> and
    <aside role="doc-footnote" id="n-<id>"> (DPUB-ARIA), see render.html.

Signals come from the lines: font size (Line.size vs body size), position (bottom
MARGIN_SHARE of the page), and a superscript (a short run whose bbox top sits above the
line's x-height). The heuristic engine already knows the body size (layout.body_size).
"""

from __future__ import annotations

from dataclasses import dataclass

from reflow.extract import PageContent
from reflow.model import Node

FOOT_SHARE = 0.25      # footnotes sit in the bottom quarter of the page
NOTE_SIZE_MAX = 0.9    # × body size: footnotes are set smaller
MARKER = r"^(\d{1,3}|[*†‡§¶]|[a-z])[\s.)]"


@dataclass(frozen=True)
class NoteRef:
    node_id: str
    start: int
    end: int
    marker: str


def attach_footnotes(nodes: list[Node], pages: list[PageContent], body: float) -> int:
    """Turn footnote paragraphs into NOTE nodes and annotate their references in place.
    Returns the number of notes made. Nodes without a matching reference stay paragraphs
    with Fact("note-unreferenced")? No: they stay plain paragraphs (a footer line is more
    likely); only matched pairs change."""
    # TODO(U22): candidates = P nodes in the foot band with size <= NOTE_SIZE_MAX*body
    # whose text matches MARKER; refs = superscript runs in the page's body lines with the
    # same marker; pair by marker within the page; move NOTE to the page's end.
    raise NotImplementedError("phase-next U22: notes.attach_footnotes")


def find_references(page: PageContent, markers: set[str]) -> list[tuple[int, str, int]]:
    """(line index, marker, char offset) of superscript or bracketed references on the
    page whose marker is in `markers`."""
    raise NotImplementedError("phase-next U22: notes.find_references")
