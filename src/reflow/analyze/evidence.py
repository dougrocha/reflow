"""Evidence fusion: what other witnesses say about the heuristic tree (phase-next U20).

The heuristic engine owns the text and the backbone of the tree (reading order, blocks,
tables, figures). Other sources are *witnesses*: each one states, per page, what it saw,
as a sequence of claims in its own reading order. `fuse` matches those claims to the
heuristic nodes by geometry and records the agreement or disagreement as Facts on the nodes
and pages. It never rewrites the tree; it only:

  * appends Facts (reflow.model.Fact), which reflow.analyze.confidence scores and
    reflow.analyze.review reports;
  * fills attributes the heuristics cannot know and a witness is authoritative on, when the
    node has none: `alt` from a tag tree's /Alt, `scope` from /TH, link `spans` from link
    annotations, heading `level` from a bookmark that names the same text.

Witnesses in this phase: the tag tree (reflow.extract.tags), Docling's nodes on hard pages
(reflow.analyze.hybrid already has them), the bookmarks (headings only) and the link
annotations (reflow.extract.links). Adding a witness is one class with `claims()`; no
consumer changes.

Usage (reflow.convert, after the engine produced `doc.root.children`):

    witnesses = [w for w in (TagWitness.open(working), LinkWitness.open(working),
                             DoclingWitness(docling_nodes)) if w is not None]
    report = fuse(doc, witnesses)
    confidence.apply(doc)                 # one writer of node.confidence
    items = review.items(doc)             # one reader for review.json
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Protocol

from reflow.analyze import title
from reflow.analyze.layout import fix_heading_levels, is_section_heading
from reflow.model import BBox, Document, Fact, Node, Role, Source

if TYPE_CHECKING:
    from reflow.analyze.engine import Backbone
    from reflow.run import Run

TITLE_ROLES = (Role.H1, Role.H2, Role.H3, Role.H4, Role.H5, Role.H6)

# Two claims (or a claim and a node) are the same region when this share of the smaller box
# lies in the larger (the hybrid engine's REPLACE_SHARE, which covers IoU >= 0.5).
MATCH_SHARE = 0.5
# Below this Kendall tau between the heuristic order and a witness' order, the page gets an
# "order-disagreement" fact (#58). Calibrated in U24 against the contains_in_order xfails.
ORDER_TAU_MIN = 0.6
# A page with fewer matched regions than this has no order to compare.
ORDER_MIN_REGIONS = 4


@dataclass(frozen=True)
class Claim:
    """One thing a witness says about a region of a page.

    `role` is None when the witness only knows the region exists and where it falls in the
    reading order (a tagged /P with no useful role, a Docling text item). `text` is a text
    key for matching when the geometry is ambiguous (the first and last few words).
    `attrs` carries what the witness knows: {"level": 2}, {"scope": "row"},
    {"alt": "..."}, {"href": "https://..."}, {"cells": [[...]]}, {"actual_text": "..."}."""
    bbox: BBox
    role: Role | None = None
    text: str | None = None
    attrs: dict = field(default_factory=dict)


@dataclass
class PageClaims:
    """A witness' view of one page: the claims in the witness' reading order."""
    page: int
    order: list[Claim]
    # True when the witness is well formed on this page (a tag tree with real roles, not a
    # /Div soup; a Docling result that covered the page). Ill-formed witnesses still match
    # regions but never fill attributes, and their disagreement weighs less.
    trusted: bool = True


class Witness(Protocol):
    """A source of claims. `pages()` lists the pages it has anything to say about."""
    source: Source

    def pages(self) -> set[int]: ...
    def claims(self, page: int) -> PageClaims | None: ...


@dataclass
class Match:
    """A heuristic node and the claims that cover it (usually one)."""
    node: Node
    claims: list[Claim]
    share: float  # the best geometric share


@dataclass
class FusionReport:
    """What `fuse` did, for the conversion summary and the inspector."""
    pages_compared: int = 0
    tau: dict[int, float] = field(default_factory=dict)          # page → order agreement
    facts: dict[str, int] = field(default_factory=dict)          # code → count appended
    filled: dict[str, int] = field(default_factory=dict)         # attr → count filled


def witness(run: Run, backbone: Backbone) -> FusionReport | None:
    """What the PDF's own structure and the other engines say about the tree, as facts; and
    the title, chosen from the same evidence and written to `root.attrs["title"]`.

    The title (reflow.analyze.title, #49): the metadata title, the first bookmark when it
    points at page 1, the top heading of the first page with headings, Docling's title and
    the file name are scored; the winner is the title, the root ledger says which one won
    (Fact "title", data.origin, which Summary.title_origin reads) and why a weak one is
    doubtful ("title-suspect"). A heading that wins becomes the tree's H1 and the headings
    under it move up a level, as before; a metadata or bookmark title leaves the tree alone.
    TODO(U20): the witness list (tags, links, bookmarks, Docling) and `fuse`."""
    from reflow.extract.links import LinkWitness  # links imports Claim from this module
    from reflow.extract.tags import read_bookmarks

    doc = run.doc
    bookmarks = read_bookmarks(run.working)   # pikepdf: no pdfium lock
    first = bookmarks[0].title if bookmarks and bookmarks[0].page == 1 else None
    choice = title.choose_title(doc.root.children, doc.meta.get("title"), first, run.pdf.stem)
    if choice.origin in ("heading", "docling"):
        promote_title(doc.root.children, choice)
    doc.root.attrs["title"] = choice.text
    links = LinkWitness.open(run.working)     # annotations → inline spans (U20's fuse will own this)
    if links is not None:
        links.attach(doc.root.children)
    doc.root.facts += choice.facts
    doc.root.facts.append(Fact("title", Source.HEURISTIC, f"from the {choice.origin}",
                               {"origin": choice.origin, "score": round(choice.score, 2)}))
    return None


def promote_title(nodes: list[Node], choice: title.TitleChoice) -> Node | None:
    """Make the heading the title came from the document's H1 (the renderer prints it once,
    in the shell) and re-level the headings beneath it. The first heading whose text is the
    winner's (title.candidates took the top heading of the first page with headings);
    None when no heading carries that text."""
    for node in nodes:
        if node.role in TITLE_ROLES and node.text and node.text.strip() == choice.text:
            if is_section_heading(node.text):
                return None
            node.role = Role.H1
            fix_heading_levels(nodes)
            return node
    return None


def match_claims(nodes: Sequence[Node], claims: Sequence[Claim]) -> list[Match]:
    """Pair each node that has a bbox with the claims covering it (share >= MATCH_SHARE of
    the smaller box). A claim may cover several nodes (a tagged /P the heuristics split in
    two) and a node several claims (two tagged /P the heuristics joined); both are kept, the
    order comparison works on the pairs."""
    # TODO(U20): for each node with a bbox, best = max over claims of geometry.share both
    # ways; keep claims >= MATCH_SHARE; text keys break ties when two claims tie.
    raise NotImplementedError("phase-next U20: evidence.match_claims")


def order_agreement(nodes: Sequence[Node], matches: Sequence[Match],
                    claims: Sequence[Claim]) -> float | None:
    """Kendall tau between the heuristic order of the matched nodes and the witness' order
    of their claims, or None with fewer than ORDER_MIN_REGIONS matched regions."""
    # TODO(U20): rank nodes by position in `nodes`, claims by position in `claims`; count
    # concordant and discordant pairs over the matched (node, claim) pairs; tau-b.
    raise NotImplementedError("phase-next U20: evidence.order_agreement")


def fuse(doc: Document, witnesses: Iterable[Witness], *,
         pages: Iterable[int] | None = None) -> FusionReport:
    """Record every witness' agreement with the tree as Facts, and fill the attributes a
    trusted witness is authoritative on. `pages` limits the work (hybrid's hard pages for
    Docling); by default every page a witness knows about.

    Per page and witness:
      1. nodes = the page's nodes in reading order (doc.flow(), filtered by page);
      2. matches = match_claims(nodes, claims.order);
      3. tau = order_agreement(...); if tau < ORDER_TAU_MIN: PageInfo.facts +=
         Fact("order-disagreement", witness.source, detail, {"tau": tau});
      4. for each match with a role on both sides: Fact("role-agreement" |
         "role-disagreement" | "level-disagreement", ...) on the node;
      5. if claims.trusted: fill attrs alt / scope / level / spans when the node lacks them,
         and record Fact("tag-alt" | "tag-scope" | "bookmark-level" | "link", ...);
      6. nodes on the page with no claim at all from a trusted tag tree: Fact("untagged").
    Nothing here changes node.confidence; that is confidence.apply's job."""
    raise NotImplementedError("phase-next U20: evidence.fuse")


class DoclingWitness:
    """Docling's nodes for the hard pages, as the hybrid engine already produces them, read
    as order and role claims. Replaces nothing (adoption of tables and figures stays in
    reflow.analyze.hybrid._adopt); it only lets the review queue see where Docling's reading
    order disagrees with the heuristics (#58)."""
    source = Source.DOCLING

    def __init__(self, nodes: Sequence[Node]):
        self._nodes = nodes

    def pages(self) -> set[int]:
        raise NotImplementedError("phase-next U20: DoclingWitness.pages")

    def claims(self, page: int) -> PageClaims | None:
        # TODO(U20): one Claim per top-level Docling node on the page, role mapped 1:1,
        # text key from node.text; trusted=True.
        raise NotImplementedError("phase-next U20: DoclingWitness.claims")
