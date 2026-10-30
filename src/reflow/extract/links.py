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

from bisect import bisect_left, bisect_right
from collections.abc import Callable, Container, Sequence
from dataclasses import dataclass
from pathlib import Path

import pikepdf
from pikepdf import Name

from reflow.analyze import geometry
from reflow.analyze.evidence import Claim, PageClaims
from reflow.extract.objects import displayed
from reflow.extract.pagecontent import PageReader, Word
from reflow.model import BBox, Node, Role, Source, Span

ANCHOR_TOLERANCE = 24.0  # points

# A page's crop box (left, bottom, right, top) and /Rotate, as displayed() reads them.
type Frame = tuple[float, float, float, float, int]


@dataclass(frozen=True)
class Link:
    page: int
    bbox: BBox
    target: str                 # URL, or "#p12"
    kind: str                   # "uri" | "page"
    words: tuple[str, ...]      # the words under the rectangle, in content order
    dest_top: float | None = None  # for page links: the destination's y on the target page


type Pending = dict[int, list[tuple[BBox, str, str, float | None]]]


def scan_links(pdf: Path, pages: list[int] | None = None) -> Pending:
    """The usable link annotations of the pages (all, when None), by page, in /Annots order:
    box, target, kind and destination height. pikepdf only; no page is parsed."""
    wanted = None if pages is None else set(pages)
    pending: Pending = {}
    with pikepdf.open(pdf) as doc:
        index = {page.obj.objgen: number for number, page in enumerate(doc.pages, start=1)}
        lookup = _named_destinations(doc)
        for number, page in enumerate(doc.pages, start=1):
            if wanted is not None and number not in wanted:
                continue
            frame = _frame(page.obj)
            for annot in page.obj.get(Name.Annots, []):
                if not isinstance(annot, pikepdf.Dictionary):
                    continue
                rect = annot.get(Name.Rect)
                if annot.get(Name.Subtype) != Name.Link or rect is None or len(rect) != 4:
                    continue
                target = _target(annot, doc, index, lookup)
                if target is None:
                    continue
                pending.setdefault(number, []).append((_to_model(frame, rect), *target))
    return pending


def read_links(pdf: Path, pages: list[int] | None = None, *,
               reader: PageReader | None = None,
               scanned: Pending | None = None) -> dict[int, list[Link]]:
    """Per page, the usable link annotations in /Annots order. {} when there are none. A
    conversion's `reader` (reflow.extract.pagecontent) supplies the parsed pages, which the
    tag tree shares; without one the pages are parsed here, in this process. `scanned` is
    scan_links(pdf, pages) when the caller has made it already."""
    pending = scanned if scanned is not None else scan_links(pdf, pages)

    links: dict[int, list[Link]] = {}
    if pending:
        reader = reader or PageReader(pdf, jobs=1)
        for number, page in sorted(reader.get(sorted(pending), words=True).items()):
            kept = []
            centres = _Centres(page.words or ())
            for box, target, kind, dest_top in pending[number]:
                under = centres.within(box)
                if under:
                    kept.append(Link(number, box, target, kind, under, dest_top))
            if kept:
                links[number] = kept
    return links


def _frame(page: pikepdf.Dictionary) -> Frame:
    box = _inherited(page, Name.CropBox)
    if box is None:
        box = _inherited(page, Name.MediaBox)
    left, bottom, right, top = (float(v) for v in box)
    rotate = _inherited(page, Name.Rotate)
    return (left, bottom, right, top, int(rotate) if rotate is not None else 0)


def _inherited(node: pikepdf.Dictionary, key: Name) -> pikepdf.Object | None:
    """The page's own entry or the nearest one up the /Pages tree (CropBox, Rotate, ...)."""
    while node is not None:
        if key in node:
            return node[key]
        node = node.get(Name.Parent)
    return None


def _to_model(frame: Frame, rect: pikepdf.Array) -> BBox:
    """A PDF user-space rectangle as the model's top-left box, turned as the page is shown."""
    left, bottom, right, top_edge, rotation = frame
    x0, y0, x1, y1 = (float(v) for v in rect)
    box = (min(x0, x1) - left, top_edge - max(y0, y1), max(x0, x1) - left, top_edge - min(y0, y1))
    turned = displayed(box, right - left, top_edge - bottom, rotation)
    return tuple(round(v, 2) for v in turned)


def _displayed_y(frame: Frame, x: float, y: float) -> float:
    """The displayed height of a user-space point (x, y) on a page with this frame."""
    left, bottom, right, top_edge, rotation = frame
    point = displayed((x - left, top_edge - y, x - left, top_edge - y),
                      right - left, top_edge - bottom, rotation)
    return round(point[1], 2)


class _Centres:
    """A page's words by the height of their centres, so the words whose centre lies in a
    link's box are found without testing every word: the same words, in content order."""

    def __init__(self, words: Sequence[Word]) -> None:
        self._words = words
        self._by_height = sorted(range(len(words)), key=lambda i: self._cy(words[i]))
        self._heights = [self._cy(words[i]) for i in self._by_height]

    @staticmethod
    def _cy(word: Word) -> float:
        return (word[3] + word[4]) / 2

    def within(self, box: BBox) -> tuple[str, ...]:
        x0, top, x1, bottom = box
        lo, hi = bisect_left(self._heights, top), bisect_right(self._heights, bottom)
        found = sorted(self._by_height[lo:hi])
        return tuple(self._words[i][0] for i in found
                     if x0 <= (self._words[i][1] + self._words[i][2]) / 2 <= x1)


def _named_destinations(doc: pikepdf.Pdf) -> Callable[[str], pikepdf.Object | None]:
    """Named destinations from /Root/Names/Dests (a NameTree) or the older /Root/Dests."""
    tree = None
    names = doc.Root.get(Name.Names)
    if names is not None and Name.Dests in names:
        tree = pikepdf.NameTree(names[Name.Dests])
    legacy = doc.Root.get(Name.Dests)

    def lookup(key: str) -> pikepdf.Object | None:
        if tree is not None:
            try:
                return tree[key]
            except KeyError:
                pass
        if legacy is not None and Name("/" + key) in legacy:
            return legacy[Name("/" + key)]
        return None

    return lookup


def _target(annot: pikepdf.Dictionary, doc: pikepdf.Pdf, index: dict,
            lookup: Callable[[str], pikepdf.Object | None]) -> tuple[str, str, float | None] | None:
    """(target, kind, dest_top) for a link annotation, or None when it is not usable."""
    action = annot.get(Name.A)
    if action is not None:
        kind = action.get(Name.S)
        if kind == Name.URI:
            uri = action.get(Name.URI)
            return (str(uri), "uri", None) if uri is not None else None
        if kind != Name.GoTo:
            return None
        dest = action.get(Name.D)
    else:
        dest = annot.get(Name.Dest)
    resolved = _destination(dest, doc, index, lookup)
    if resolved is None:
        return None
    number, top = resolved
    return (f"#p{number}", "page", top)


def _destination(dest, doc: pikepdf.Pdf, index: dict,
                 lookup: Callable[[str], pikepdf.Object | None]) -> tuple[int, float | None] | None:
    """The 1-based page a destination names, and its displayed top when it sets one."""
    if isinstance(dest, pikepdf.Dictionary):
        dest = dest.get(Name.D)
    if isinstance(dest, pikepdf.Name):
        dest = lookup(str(dest)[1:])
    elif isinstance(dest, pikepdf.String):
        dest = lookup(str(dest))
    if isinstance(dest, pikepdf.Dictionary):
        dest = dest.get(Name.D)
    if not isinstance(dest, pikepdf.Array) or len(dest) < 2:
        return None
    number = index.get(getattr(dest[0], "objgen", None))
    if number is None:
        return None
    frame = _frame(doc.pages[number - 1].obj)
    style = str(dest[1])
    if style == "/XYZ":
        left, top = _number(dest, 2), _number(dest, 3)
    elif style in ("/FitH", "/FitBH"):
        left, top = None, _number(dest, 2)
    elif style == "/FitR":
        left, top = _number(dest, 2), _number(dest, 5)
    else:
        return number, None
    if top is None:
        return number, None
    x = left if left is not None else frame[0]
    return number, _displayed_y(frame, x, top)


def _number(arr: pikepdf.Array, i: int) -> float | None:
    if i >= len(arr):
        return None
    try:
        return float(arr[i])
    except (TypeError, ValueError):
        return None


class LinkWitness:
    """Links as claims with role None and attrs {"href": target, "words": words}. `attach`
    (called by evidence.witness) maps the words to offsets in the host node's text and
    appends a Span; `fuse` is not given this witness."""
    source = Source.TAGS
    name = "link annotations"

    def __init__(self, links: dict[int, list[Link]]):
        self._links = links

    @classmethod
    def open(cls, pdf: Path, *, reader: PageReader | None = None,
             scanned: Pending | None = None) -> LinkWitness | None:
        """None when the PDF has no usable links, so callers can skip it."""
        links = read_links(pdf, reader=reader, scanned=scanned)
        return cls(links) if links else None

    def pages(self) -> set[int]:
        return set(self._links)

    def attach(self, nodes: list[Node], pages: Container[int] | None = None) -> int:
        """Put the links on the tree as Spans; see attach_links."""
        return attach_links(nodes, self._links, pages)

    def claims(self, page: int) -> PageClaims | None:
        links = self._links.get(page)
        if not links:
            return None
        return PageClaims(page=page, order=[
            Claim(bbox=link.bbox, attrs={"href": link.target, "words": link.words})
            for link in links
        ])


def _folded(text: str) -> tuple[str, list[int]]:
    """Text without whitespace and soft hyphens, lower-cased, with each kept character's
    index in `text`."""
    chars: list[str] = []
    origin: list[int] = []
    for i, ch in enumerate(text):
        if ch.isspace() or ch == "\u00ad":
            continue
        for low in ch.lower():
            chars.append(low)
            origin.append(i)
    return "".join(chars), origin


def offsets_of(words: tuple[str, ...], text: str,
               taken: Sequence[Span] = ()) -> tuple[int, int] | None:
    """Where the words sit in `text` as one run (start, end), or None when they don't
    appear in order. Whitespace and soft hyphens between the words are tolerated. A place
    that overlaps a span in `taken` is passed over, so a repeated word ("12" twice in a
    contents line) takes the next free occurrence."""
    needle, _ = _folded("".join(words))
    if not needle:
        return None
    haystack, origin = _folded(text)
    at = haystack.find(needle)
    while at >= 0:
        start, end = origin[at], origin[at + len(needle) - 1] + 1
        if not any(s.start < end and start < s.end for s in taken):
            return start, end
        at = haystack.find(needle, at + 1)
    return None


# Roles whose own text can carry a link (containers such as lists and tables hold none).
LINK_HOSTS = (Role.P, Role.LI, Role.CAPTION, Role.TD, Role.TH, Role.NOTE,
              Role.H1, Role.H2, Role.H3, Role.H4, Role.H5, Role.H6)


def attach_links(nodes: list[Node], links: dict[int, list[Link]],
                 pages: Container[int] | None = None) -> int:
    """Annotate the exact text each link rectangle covers with a Span(kind="link"). The host
    is the smallest text node whose box holds the rectangle's centre; a table cell has no box
    of its own, so the cells of the table holding the centre are tried next. The offsets are
    where the covered words sit in the host's text. A link whose words can't be found in the
    host (the text was joined or reworded) is dropped, as is one that overlaps a span already
    there. Each host that gains a span records a "link" Fact. Returns the number of spans
    added. Page links keep "#p{n}"; the renderer points them at the chunk holding the page.
    A page link to a page not in `pages` (the document's) gets no span, so its words stay
    plain text, and its host records a "link-unresolved" Fact with the link's box for review."""
    hosts_on: dict[int, list[Node]] = {}
    tables_on: dict[int, list[Node]] = {}
    for top in nodes:
        for node in top.walk():
            if node.page not in links or not node.bbox:
                continue
            if node.role in LINK_HOSTS and node.text:
                hosts_on.setdefault(node.page, []).append(node)
            elif node.role == Role.TABLE:
                tables_on.setdefault(node.page, []).append(node)
    added = 0
    for page, found in links.items():
        for link in found:
            cx = (link.bbox[0] + link.bbox[2]) / 2
            cy = (link.bbox[1] + link.bbox[3]) / 2
            candidates = sorted((n for n in hosts_on.get(page, []) if _holds(n.bbox, cx, cy)),
                                key=lambda n: geometry.area(n.bbox))
            for table in tables_on.get(page, []):
                if _holds(table.bbox, cx, cy):
                    candidates += [c for c in table.walk()
                                   if c.role in (Role.TD, Role.TH) and c.text and not c.bbox]
            unresolved = (link.kind == "page" and pages is not None
                          and int(link.target[2:]) not in pages)
            for host in candidates:
                at = offsets_of(link.words, host.text or "", host.spans)
                if at is None:
                    continue
                if unresolved:
                    host.fact("link-unresolved", Source.TAGS, link.target, box=list(link.bbox))
                else:
                    host.spans.append(Span(at[0], at[1], "link", link.target))
                    host.spans.sort(key=lambda s: s.start)
                    host.fact("link", Source.TAGS, link.target)
                    added += 1
                break
    return added


def _holds(box: BBox, x: float, y: float) -> bool:
    return box[0] <= x <= box[2] and box[1] <= y <= box[3]

