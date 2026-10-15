"""Link annotations → inline spans (phase-next U5; #43's links, #59's link-aware model).

p17 has 2,958 /Link annotations in its first 200 pages (2,685 internal GoTo); the output
keeps 37 links, all from linkify's URL regex. This module reads the annotations and places
each on the words its rectangle covers, so `fuse` can turn them into Span annotations on
the node that holds those words.

Targets: /URI → the URL; /GoTo or /Dest → "#p{n}" for the destination page (a heading
anchor when a heading starts within ANCHOR_TOLERANCE points of the destination's y, resolved
in fuse because only the tree knows the anchors); /GoToR, /Launch, /JavaScript → dropped.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from reflow.analyze.evidence import PageClaims
from reflow.model import BBox, Source

ANCHOR_TOLERANCE = 24.0  # points


@dataclass(frozen=True)
class Link:
    page: int
    bbox: BBox
    target: str                 # URL, or "#p12"
    kind: str                   # "uri" | "page"
    words: tuple[str, ...]      # the words under the rectangle, in content order
    dest_top: float | None = None  # for page links: the destination's y on the target page


def read_links(pdf: Path, pages: list[int] | None = None) -> dict[int, list[Link]]:
    """Per page, the usable link annotations in /Annots order. {} when there are none."""
    # TODO(U5): pikepdf for /Annots with /Subtype /Link: /Rect (convert to top-left origin
    # with the page's mediabox/cropbox and rotation), /A /S /URI → uri; /A /S /GoTo or /Dest
    # (name, string or array) → page via the NameTree; pdfplumber `extract_words` on the
    # page, words whose centre lies in the rect, in reading order of the words list.
    raise NotImplementedError("phase-next U5: links.read_links")


class LinkWitness:
    """Links as claims with role None and attrs {"href": target, "words": words}; `fuse`
    maps the words to offsets in the matched node's text and appends a Span."""
    source = Source.HEURISTIC  # placeholder until Source.TAGS exists (U2)

    def __init__(self, links: dict[int, list[Link]]):
        self._links = links

    @classmethod
    def open(cls, pdf: Path) -> LinkWitness | None:
        raise NotImplementedError("phase-next U5: LinkWitness.open")

    def pages(self) -> set[int]:
        raise NotImplementedError("phase-next U5: LinkWitness.pages")

    def claims(self, page: int) -> PageClaims | None:
        raise NotImplementedError("phase-next U5: LinkWitness.claims")


def offsets_of(words: tuple[str, ...], text: str) -> tuple[int, int] | None:
    """Where the words sit in `text` as one run (start, end), or None when they don't
    appear in order. Whitespace and soft hyphens between the words are tolerated."""
    raise NotImplementedError("phase-next U5: links.offsets_of")
