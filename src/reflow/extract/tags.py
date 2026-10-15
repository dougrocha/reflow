"""The PDF's own structure: tag tree, bookmarks (phase-next U4; #43).

Thirteen of the 24 samples are tagged, and the heading issues #20-#26 re-derive what the
tags or the bookmarks already state. This module reads them and offers them as a Witness
(reflow.analyze.evidence) rather than as a second tree: the heuristics keep the text and the
backbone; the tags confirm, dispute or fill.

How the chars are reached: pdfplumber >= 0.11 puts `mcid` and `tag` on every char (fw9
page 1: 5,615 of 5,615 chars carry one). The struct tree is walked with pikepdf from
/StructTreeRoot through /K to the leaves, which are MCIDs (ints, or /MCR dicts) on a page
(/Pg); a leaf's box is the union of its chars' boxes. /RoleMap maps custom names to standard
ones. /Alt, /ActualText and table /TH /Scope are read where present.

Well-formedness (PageClaims.trusted): a page is trusted when at least TRUSTED_SHARE of its
chars sit under a standard structural role other than /Div, /Span, /NonStruct and /Artifact.
budget-app.pdf has a struct tree but is a /Div soup: its pages are not trusted.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from reflow.analyze.evidence import PageClaims
from reflow.model import BBox, Role, Source

TRUSTED_SHARE = 0.8
# Standard structure types → model roles. Anything else maps to None (order only).
ROLE_OF_TAG: dict[str, Role | None] = {
    "/H1": Role.H1, "/H2": Role.H2, "/H3": Role.H3, "/H4": Role.H4, "/H5": Role.H5,
    "/H6": Role.H6, "/H": None,  # /H: a heading at a level the nesting decides
    "/P": Role.P, "/L": Role.LIST, "/LI": Role.LI, "/LBody": None, "/Lbl": None,
    "/Table": Role.TABLE, "/TR": Role.TR, "/TH": Role.TH, "/TD": Role.TD,
    "/Figure": Role.FIGURE, "/Caption": Role.CAPTION, "/Formula": None,
    "/Link": None, "/Note": Role.NOTE, "/Reference": None, "/Sect": None, "/Art": None,
    "/Div": None, "/Span": None, "/Form": Role.FIELD, "/Document": None, "/Part": None,
}


@dataclass
class TagElement:
    """A structure element with content on one page, in tree order."""
    tag: str                      # the standard type after /RoleMap, e.g. "/H2"
    page: int
    bbox: BBox
    text: str                     # the chars under it, in content order
    depth: int                    # nesting depth in the tree
    alt: str | None = None        # /Alt
    actual_text: str | None = None
    scope: str | None = None      # /TH /Scope: "row", "col", "both"
    mcids: list[int] = field(default_factory=list)
    children: list[TagElement] = field(default_factory=list)


@dataclass
class TagPage:
    page: int
    elements: list[TagElement]    # top-level elements with content on this page, in order
    tagged_share: float           # share of the page's chars under a standard role


@dataclass(frozen=True)
class Bookmark:
    title: str
    level: int                    # 1 at the top of the outline
    page: int | None              # resolved /Dest or GoTo target; None when unresolvable
    top: float | None             # the destination's y on that page (top-left origin)


def read_tags(pdf: Path, pages: list[int] | None = None) -> dict[int, TagPage]:
    """Per page, the structure elements that have content on it. {} for an untagged PDF.
    Pages without content under the tree are absent."""
    # TODO(U4): pikepdf: root = pdf.Root.StructTreeRoot; rolemap; walk K recursively with
    # the inherited /Pg; collect MCIDs per element per page. pdfplumber: for each page,
    # chars grouped by mcid → text and box per MCID. Join the two.
    raise NotImplementedError("phase-next U4: tags.read_tags")


def read_bookmarks(pdf: Path) -> list[Bookmark]:
    """The outline, flattened in order with levels. [] when there is none."""
    # TODO(U4): pdf.Root.Outlines → /First … /Next, /Dest or /A with /S /GoTo; resolve
    # named destinations through pikepdf's NameTree; page index by object identity.
    raise NotImplementedError("phase-next U4: tags.read_bookmarks")


class TagWitness:
    """The tag tree as a Witness: one Claim per element with a role or with content, in
    tree order (which is the author's reading order)."""
    source = Source.HEURISTIC  # placeholder until Source.TAGS exists (U2 adds it)

    def __init__(self, tags: dict[int, TagPage]):
        self._tags = tags

    @classmethod
    def open(cls, pdf: Path) -> TagWitness | None:
        """None for an untagged PDF, so callers can skip it."""
        raise NotImplementedError("phase-next U4: TagWitness.open")

    def pages(self) -> set[int]:
        raise NotImplementedError("phase-next U4: TagWitness.pages")

    def claims(self, page: int) -> PageClaims | None:
        # TODO(U4): flatten elements depth-first; Claim(bbox, ROLE_OF_TAG[tag], text key,
        # attrs with alt/scope/actual_text/level); trusted = tagged_share >= TRUSTED_SHARE.
        raise NotImplementedError("phase-next U4: TagWitness.claims")


class BookmarkWitness:
    """The outline as heading claims: a bookmark whose title matches a heading's text on its
    page claims that heading at the bookmark's level. Trusted when the outline has at least
    MIN_BOOKMARKS entries and 80% of them resolve to a page."""
    source = Source.HEURISTIC  # placeholder until Source.TAGS exists (U2)
    MIN_BOOKMARKS = 3

    def __init__(self, bookmarks: list[Bookmark], page_texts: dict[int, list[str]]):
        self._bookmarks = bookmarks
        self._texts = page_texts

    def pages(self) -> set[int]:
        raise NotImplementedError("phase-next U4: BookmarkWitness.pages")

    def claims(self, page: int) -> PageClaims | None:
        raise NotImplementedError("phase-next U4: BookmarkWitness.claims")
