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

from reflow.analyze import geometry, title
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
    """A source of claims. `pages()` lists the pages it has anything to say about; `name` is
    how a Fact's detail calls it ("tag tree", "bookmarks")."""
    source: Source
    name: str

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

    The tag tree and the bookmarks are then fused into the tree (`fuse`): facts on the nodes
    they confirm or dispute, and the alt text and header scopes they state. The link
    annotations become inline spans. TODO(U20): the Docling witness."""
    from reflow.extract.links import LinkWitness  # links imports Claim from this module
    from reflow.extract.tags import BookmarkWitness, TagWitness, read_bookmarks

    doc = run.doc
    bookmarks = read_bookmarks(run.working)   # pikepdf: no pdfium lock
    first = bookmarks[0].title if bookmarks and bookmarks[0].page == 1 else None
    choice = title.choose_title(doc.root.children, doc.meta.get("title"), first, run.pdf.stem)
    if choice.origin in ("heading", "docling"):
        promote_title(doc.root.children, choice)
    doc.root.attrs["title"] = choice.text
    links = LinkWitness.open(run.working)     # annotations → inline spans
    if links is not None:
        links.attach(doc.root.children)
    doc.root.facts += choice.facts
    doc.root.facts.append(Fact("title", Source.HEURISTIC, f"from the {choice.origin}",
                               {"origin": choice.origin, "score": round(choice.score, 2)}))
    witnesses: list[Witness] = []
    tags = TagWitness.open(run.working, jobs=run.workers.jobs, executor=run.workers.pool)
    if tags is not None:
        witnesses.append(tags)
    if bookmarks:
        texts = {p.number: [line.text for line in p.lines] for p in backbone.pages or ()}
        witnesses.append(BookmarkWitness(bookmarks, texts))
    return fuse(doc, witnesses)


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
    best (highest IoU) first. The order comparison (#58) works on the pairs."""
    matches = []
    for node in nodes:
        if node.bbox is None:
            continue
        scored = []
        for claim in claims:
            part = geometry.share(node.bbox, claim.bbox)
            whole = geometry.share(claim.bbox, node.bbox)
            if max(part, whole) >= MATCH_SHARE:
                scored.append((geometry.iou(node.bbox, claim.bbox), claim))
        if scored:
            scored.sort(key=lambda pair: -pair[0])   # stable: the witness' order breaks ties
            matches.append(Match(node, [c for _, c in scored], scored[0][0]))
    return matches


def order_agreement(nodes: Sequence[Node], matches: Sequence[Match],
                    claims: Sequence[Claim]) -> float | None:
    """Kendall tau between the heuristic order of the matched nodes and the witness' order
    of their claims, or None with fewer than ORDER_MIN_REGIONS matched regions."""
    # TODO(U20): rank nodes by position in `nodes`, claims by position in `claims`; count
    # concordant and discordant pairs over the matched (node, claim) pairs; tau-b.
    raise NotImplementedError("phase-next U20: evidence.order_agreement")


# What a node is, for deciding whether a witness' role contradicts it. Roles in the same kind
# agree: a heuristic paragraph under a tagged /Note, /Caption or /LI is not a disagreement.
KIND = {**{r: "heading" for r in TITLE_ROLES}, Role.P: "text", Role.NOTE: "text",
        Role.CAPTION: "text", Role.LI: "text", Role.TABLE: "table", Role.FIGURE: "figure",
        Role.LIST: "list"}
# A heading's level is compared after removing the document's usual offset between the
# witness' levels and ours (a promoted title moves every other heading down one).
LEVEL_OFFSET_MIN = 3


def _level(role: Role) -> int | None:
    return TITLE_ROLES.index(role) + 1 if role in TITLE_ROLES else None


def _fold(text: str) -> str:
    return " ".join(text.split()).casefold()


def fuse(doc: Document, witnesses: Iterable[Witness], *,
         pages: Iterable[int] | None = None) -> FusionReport:
    """Record every witness' agreement with the tree as Facts, and fill the attributes a
    trusted witness is authoritative on. `pages` limits the work; by default every page a
    witness knows about. Nothing here changes node.confidence (that is confidence.apply's
    job) or a node's role.

    Per page and witness, the page's nodes with a box are matched to its claims by geometry
    (`match_claims`), then for each node and the best claim that has a role:
      * same kind of block: Fact "role-agreement"; a different kind (a heading the tags call
        a /P, a paragraph the tags call a /Table): "role-disagreement". Only a trusted
        witness is compared; a claim with no role (a /Div) says nothing;
      * a heading both name: its level is compared with the claim's after the document's
        usual offset between the two is removed; a bookmark's level that fits is "bookmark-level",
        one that does not is "level-disagreement" (data: ours, theirs, offset);
      * a figure with no alt text takes the claim's /Alt (Fact "tag-alt");
      * a header cell takes the /Scope of the tagged header with the same text inside the
        matched table when that scope is "row" or "both" (Fact "tag-scope"); "col" is what
        the renderer assumes already.
    A node on a page where a trusted tag tree exists but that no claim covers gets "untagged".
    The reading-order comparison (tau, "order-disagreement") belongs to #58 and is not run."""
    report = FusionReport()
    wanted = None if pages is None else set(pages)
    by_page: dict[int, list[Node]] = {}
    for node in doc.root.walk():
        if node.page is not None and node.bbox is not None and node.role != Role.ARTIFACT:
            by_page.setdefault(node.page, []).append(node)
    for witness in witnesses:
        found: list[tuple[Node, Match, PageClaims]] = []
        for number in sorted(witness.pages()):
            if wanted is not None and number not in wanted:
                continue
            claims = witness.claims(number)
            if claims is None or not claims.order:
                continue
            report.pages_compared += 1
            nodes = by_page.get(number, [])
            matches = match_claims(nodes, claims.order)
            matched = {id(m.node) for m in matches}
            for match in matches:
                found.append((match.node, match, claims))
            if claims.trusted and witness.name == "tag tree":
                for node in nodes:
                    if id(node) not in matched and node.role in KIND:
                        _note(report, node, Fact("untagged", witness.source,
                                                 "no tag covers this block"))
            _fill_scopes(report, witness, nodes, claims)
        offset = _level_offset(found)
        for node, match, claims in found:
            _compare(report, witness, node, match, claims, offset)
    return report


def _note(report: FusionReport, node: Node, fact: Fact) -> None:
    node.facts.append(fact)
    report.facts[fact.code] = report.facts.get(fact.code, 0) + 1


def _role_claim(match: Match) -> Claim | None:
    return next((c for c in match.claims if c.role is not None), None)


def _level_offset(found: list[tuple[Node, Match, PageClaims]]) -> int:
    """The usual (our level - the witness' level) over the headings both name, 0 when fewer
    than LEVEL_OFFSET_MIN agree to say."""
    gaps = []
    for node, match, claims in found:
        claim = _role_claim(match)
        if claims.trusted and claim and _level(node.role) and claim.attrs.get("level"):
            gaps.append(_level(node.role) - claim.attrs["level"])
    if len(gaps) < LEVEL_OFFSET_MIN:
        return 0
    return max(set(gaps), key=gaps.count)


def _compare(report: FusionReport, witness: Witness, node: Node, match: Match,
             claims: PageClaims, offset: int) -> None:
    claim = _role_claim(match)
    if claim is None or not claims.trusted:
        return
    ours, theirs = KIND.get(node.role), KIND.get(claim.role)
    if ours is None or theirs is None:
        return
    if witness.name == "bookmarks" and ours not in ("heading", "text"):
        return                      # a bookmark's band can lie over a table or a figure
    if ours != theirs:
        if ours in ("list", "table") and match.share < MATCH_SHARE:
            return                  # a /LI or /TD inside our list or table is a member, not a rival
        _note(report, node, Fact("role-disagreement", witness.source,
                                 f"the {witness.name} says {claim.role.value}, not {node.role.value}",
                                 {"ours": node.role.value, "theirs": claim.role.value}))
        return
    level, said = _level(node.role), claim.attrs.get("level")
    if level is None or said is None:
        _note(report, node, Fact("role-agreement", witness.source,
                                 f"the {witness.name} agrees it is {claim.role.value}"))
        return
    data = {"ours": level, "theirs": said, "offset": offset}
    if level - said == offset:
        code = "bookmark-level" if witness.name == "bookmarks" else "role-agreement"
        _note(report, node, Fact(code, witness.source,
                                 f"the {witness.name} give level {said}", data))
    else:
        _note(report, node, Fact("level-disagreement", witness.source,
                                 f"the {witness.name} give level {said}, this is level {level}",
                                 data))


def _fill_scopes(report: FusionReport, witness: Witness, nodes: list[Node],
                 claims: PageClaims) -> None:
    """Alt text for figures, /Scope for header cells. Only a trusted witness fills."""
    if not claims.trusted:
        return
    figures = [n for n in nodes if n.role == Role.FIGURE and not n.attrs.get("alt")]
    for figure in figures:
        for claim in claims.order:
            alt = claim.attrs.get("alt")
            if (alt and claim.role == Role.FIGURE
                    and geometry.iou(figure.bbox, claim.bbox) >= MATCH_SHARE):
                figure.attrs["alt"] = alt
                report.filled["alt"] = report.filled.get("alt", 0) + 1
                _note(report, figure, Fact("tag-alt", witness.source, "alt text from the tag tree"))
                break
    scoped = [c for c in claims.order
              if c.role == Role.TH and c.attrs.get("scope") in ("row", "both") and c.text]
    if not scoped:
        return
    for table in (n for n in nodes if n.role == Role.TABLE):
        keyed = {_fold(c.text): c for c in scoped
                 if geometry.share(c.bbox, table.bbox) >= MATCH_SHARE}
        for cell in table.walk():
            claim = keyed.get(_fold(cell.text or "")) if cell.role == Role.TH else None
            if claim is not None and "scope" not in cell.attrs:
                cell.attrs["scope"] = claim.attrs["scope"]
                report.filled["scope"] = report.filled.get("scope", 0) + 1
                _note(report, cell, Fact("tag-scope", witness.source,
                                         f"scope {claim.attrs['scope']} from the tag tree"))


class DoclingWitness:
    """Docling's nodes for the hard pages, as the hybrid engine already produces them, read
    as order and role claims. Replaces nothing (adoption of tables and figures stays in
    reflow.analyze.hybrid._adopt); it only lets the review queue see where Docling's reading
    order disagrees with the heuristics (#58)."""
    source = Source.DOCLING
    name = "Docling"

    def __init__(self, nodes: Sequence[Node]):
        self._nodes = nodes

    def pages(self) -> set[int]:
        raise NotImplementedError("phase-next U20: DoclingWitness.pages")

    def claims(self, page: int) -> PageClaims | None:
        # TODO(U20): one Claim per top-level Docling node on the page, role mapped 1:1,
        # text key from node.text; trusted=True.
        raise NotImplementedError("phase-next U20: DoclingWitness.claims")
