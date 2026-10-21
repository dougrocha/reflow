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
A tree can cover only some pages (budget-app.pdf: 5 of 1,298, nasa-se-handbook.pdf: 1 of
356); the others are absent from read_tags and from TagWitness.pages(), and a page whose
chars sit mostly under /Div or /Span (uscis-i9.pdf page 1: 31%) is read but not trusted.

Cost: pdfplumber needs about 0.4 s of CPU per dense page (p17: 142 pages, 55 s), so
read_tags parses pages on up to MAX_WORKERS spawned processes for a long document.
"""

from __future__ import annotations

import logging
import multiprocessing
import os
from collections import defaultdict
from concurrent.futures import Executor, ProcessPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import pdfplumber
import pikepdf

from reflow.analyze import geometry
from reflow.analyze.evidence import Claim, PageClaims
from reflow.model import BBox, Fact, Role, Source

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
    width: float | None = None    # that page's width, for BookmarkWitness' claim boxes




_NOT_COUNTED = {"/Div", "/Span", "/NonStruct", "/Artifact", "/Document", "/Part", "/Sect",
                "/Art"}
STANDARD = frozenset(ROLE_OF_TAG) - _NOT_COUNTED
_HEADING_ROLES = (Role.H1, Role.H2, Role.H3, Role.H4, Role.H5, Role.H6)
_SCOPE = {"/Row": "row", "/Column": "col", "/Both": "both"}
_MAX_DEPTH = 200
_DEFAULT_WIDTH = 612.0
_KEY_HEAD, _KEY_TAIL = 40, 20


@dataclass
class _Raw:
    """A structure element as the pikepdf walk saw it, before any page content is attached."""
    tag: str
    depth: int
    alt: str | None = None
    actual_text: str | None = None
    scope: str | None = None
    kids: list = field(default_factory=list)   # _Raw | (page, mcid), in tree order
    by_page: dict[int, list[int]] = field(default_factory=dict)  # subtree MCIDs, per page


def _text_attr(obj, key: str) -> str | None:
    value = obj.get(key)
    if value is None:
        return None
    try:
        text = str(value)
    except (TypeError, ValueError, UnicodeError, pikepdf.PdfError):
        return None
    return text or None


def _scope_of(elem) -> str | None:
    """/Scope from the element's /A attribute object(s), which may be a dict or an array."""
    attrs = elem.get("/A")
    if attrs is None:
        return None
    objs = list(attrs) if isinstance(attrs, pikepdf.Array) else [attrs]
    for obj in objs:
        if isinstance(obj, pikepdf.Dictionary) and obj.get("/Scope") is not None:
            return _SCOPE.get(str(obj.Scope))
    return None


def _rolemap(root) -> dict[str, str]:
    mapping = root.get("/RoleMap")
    if not isinstance(mapping, pikepdf.Dictionary):
        return {}
    return {str(k): str(v) for k, v in mapping.items() if isinstance(v, pikepdf.Name)}


def _resolve_tag(tag: str, rolemap: dict[str, str]) -> str:
    for _ in range(16):
        if tag in ROLE_OF_TAG or tag not in rolemap:
            break
        tag = rolemap[tag]
    return tag


def _page_numbers(pdf: pikepdf.Pdf) -> dict[tuple[int, int], int]:
    return {page.objgen: number for number, page in enumerate(pdf.pages, 1)}


def _as_list(kids) -> list:
    if kids is None:
        return []
    return list(kids) if isinstance(kids, pikepdf.Array) else [kids]


class _Walker:
    """Depth-first walk of /StructTreeRoot carrying the inherited /Pg."""

    def __init__(self, rolemap: dict[str, str], page_of: dict[tuple[int, int], int]):
        self.rolemap = rolemap
        self.page_of = page_of
        self.seen: set[tuple[int, int]] = set()
        self.standard_mcids: set[tuple[int, int]] = set()  # (page, mcid) under a standard role

    def page_number(self, pg) -> int | None:
        return self.page_of.get(pg.objgen) if pg is not None else None

    def walk(self, elem, pg, depth: int, inside_standard: bool) -> _Raw | None:
        if elem.objgen != (0, 0):
            if elem.objgen in self.seen or depth > _MAX_DEPTH:
                return None
            self.seen.add(elem.objgen)
        tag = _resolve_tag(str(elem.get("/S", "/NonStruct")), self.rolemap)
        standard = inside_standard or tag in STANDARD
        raw = _Raw(tag, depth, _text_attr(elem, "/Alt"), _text_attr(elem, "/ActualText"),
                   _scope_of(elem))
        own_pg = elem.get("/Pg", pg)
        for leaf in _as_list(elem.get("/K")):
            self._add(raw, leaf, own_pg, depth, standard)
        return raw

    def _add(self, raw: _Raw, leaf, pg, depth: int, standard: bool) -> None:
        if isinstance(leaf, int):
            mcid, page = leaf, self.page_number(pg)
        elif isinstance(leaf, pikepdf.Dictionary):
            if "/MCID" in leaf:
                mcid, page = int(leaf.MCID), self.page_number(leaf.get("/Pg", pg))
            elif "/S" in leaf:
                child = self.walk(leaf, pg, depth + 1, standard)
                if child is not None:
                    raw.kids.append(child)
                    for number, mcids in child.by_page.items():
                        raw.by_page.setdefault(number, []).extend(mcids)
                return
            else:
                return  # /OBJR and anything unknown
        else:
            return
        if page is not None:
            raw.kids.append((page, mcid))
            raw.by_page.setdefault(page, []).append(mcid)
            if standard:
                self.standard_mcids.add((page, mcid))


class _PageContent:
    """The chars and graphics of one page, grouped by marked-content id, as plain tuples
    (so a worker process can return them): chars are (text, x0, top, x1, bottom, size)."""

    def __init__(self, total: int, chars: dict[int, list[tuple]],
                 graphics: dict[int, list[BBox]]):
        self.total = total
        self.chars = chars
        self.graphics = graphics
        self._memo: dict[tuple[int, ...], tuple[BBox | None, str]] = {}

    @classmethod
    def from_page(cls, page) -> _PageContent:
        chars: dict[int, list[tuple]] = defaultdict(list)
        graphics: dict[int, list[BBox]] = defaultdict(list)
        for char in page.chars:
            if char.get("mcid") is not None:
                chars[char["mcid"]].append((char["text"], char["x0"], char["top"],
                                            char["x1"], char["bottom"], char["size"] or 0.0))
        for kind in ("image", "rect", "curve", "line"):
            for obj in page.objects.get(kind, ()):
                if obj.get("mcid") is not None:
                    graphics[obj["mcid"]].append(
                        (obj["x0"], obj["top"], obj["x1"], obj["bottom"]))
        return cls(len(page.chars), dict(chars), dict(graphics))

    def summary(self, mcids: list[int]) -> tuple[BBox | None, str]:
        """The box and text of the content under these MCIDs (chars first, graphics when
        there are no chars). Chains of single-child wrappers share their MCIDs: memoized."""
        key = tuple(mcids)
        found = self._memo.get(key)
        if found is None:
            chars = [c for m in mcids for c in self.chars.get(m, ())]
            boxes = [(c[1], c[2], c[3], c[4]) for c in chars]
            if not boxes:
                boxes = [b for m in mcids for b in self.graphics.get(m, ())]
            found = self._memo[key] = (geometry.union(boxes), _join(chars))
        return found


def _join(chars: list[tuple]) -> str:
    """The chars in content order as text: a space where a char starts more than a third
    of its size after the previous one ends, or on another line."""
    out: list[str] = []
    prev = None
    for char in chars:
        text, x0, _, _, bottom, size = char
        if prev is not None and text.strip() and not out[-1].isspace():
            if abs(bottom - prev[4]) > size / 2 or x0 - prev[3] > size / 3:
                out.append(" ")
        out.append(text)
        prev = char
    return " ".join("".join(out).split())


def _build(raw: _Raw, page: int, content: _PageContent) -> TagElement | None:
    mcids = raw.by_page.get(page)
    if not mcids:
        return None
    box, text = content.summary(mcids)
    children = [e for kid in raw.kids if isinstance(kid, _Raw)
                if (e := _build(kid, page, content)) is not None]
    box = box or geometry.union(e.bbox for e in children)
    if box is None:
        return None
    return TagElement(raw.tag, page, tuple(float(v) for v in box), text, raw.depth,
                      raw.alt, raw.actual_text, raw.scope, list(mcids), children)


# Parsing a page with pdfplumber costs about 0.3 s of CPU on a dense page (p17: 142 pages),
# so a long document is read by a few worker processes, each opening the file itself.
PAGES_PER_WORKER = 12
MAX_WORKERS = 8


def _read_pages(pdf: Path, numbers: list[int]) -> dict[int, _PageContent]:
    with pdfplumber.open(pdf) as plumber:
        return {n: _PageContent.from_page(plumber.pages[n - 1])
                for n in numbers if 1 <= n <= len(plumber.pages)}


def _read_contents(pdf: Path, numbers: list[int], jobs: int | None,
                   executor: Executor | None = None):
    """The content of each page in `numbers`, in order, parsed serially, on the caller's
    `executor`, or on a spawn pool made here when there is none."""
    workers = min(jobs if jobs else MAX_WORKERS, MAX_WORKERS, os.cpu_count() or 1,
                  -(-len(numbers) // PAGES_PER_WORKER))
    if workers <= 1:
        yield from _read_pages(pdf, numbers).items()
        return
    size = -(-len(numbers) // workers)
    runs = [numbers[i:i + size] for i in range(0, len(numbers), size)]
    if executor is not None:
        for part in executor.map(_read_pages, [pdf] * len(runs), runs):
            yield from part.items()
        return
    context = multiprocessing.get_context("spawn")
    with ProcessPoolExecutor(max_workers=len(runs), mp_context=context) as pool:
        for part in pool.map(_read_pages, [pdf] * len(runs), runs):
            yield from part.items()


def read_tags(pdf: Path, pages: list[int] | None = None, *, jobs: int | None = None,
              executor: Executor | None = None) -> dict[int, TagPage]:
    """Per page, the structure elements that have content on it. {} for an untagged PDF.
    Pages without content under the tree are absent. `jobs` caps the workers that parse
    pages (None: up to MAX_WORKERS for a long document; 1: this process only). With
    `executor` (a conversion's pool, reflow.run.Workers) the page work is mapped on it and
    no pool is made here."""
    try:
        with pikepdf.open(pdf) as doc:
            root = doc.Root.get("/StructTreeRoot")
            if root is None or root.get("/K") is None:
                return {}
            walker = _Walker(_rolemap(root), _page_numbers(doc))
            top = [raw for leaf in _as_list(root.get("/K"))
                   if isinstance(leaf, pikepdf.Dictionary) and "/S" in leaf
                   if (raw := walker.walk(leaf, None, 0, False)) is not None]
    except pikepdf.PdfError:
        return {}
    present = sorted({p for raw in top for p in raw.by_page})
    wanted = [p for p in present if pages is None or p in pages]
    under_standard: dict[int, list[int]] = defaultdict(list)
    for page, mcid in walker.standard_mcids:
        under_standard[page].append(mcid)
    result: dict[int, TagPage] = {}
    for number, content in _read_contents(pdf, wanted, jobs, executor):
        elements = [e for raw in top if (e := _build(raw, number, content)) is not None]
        if not elements:
            continue
        tagged = sum(len(content.chars.get(m, ())) for m in under_standard[number])
        share = tagged / content.total if content.total else 0.0
        result[number] = TagPage(number, elements, min(share, 1.0))
    return result


def _outline_items(first):
    """The outline's items in document order with their level, without recursion."""
    stack = [(first, 1)]
    seen: set[tuple[int, int]] = set()
    while stack:
        item, level = stack.pop()
        while item is not None and item.objgen not in seen:
            seen.add(item.objgen)
            yield item, level
            child, nxt = item.get("/First"), item.get("/Next")
            if child is None:
                item = nxt
                continue
            if nxt is not None:
                stack.append((nxt, level))
            item, level = child, level + 1


class _Destinations:
    """Named destinations: the /Names /Dests name tree, then the old /Dests dictionary."""

    def __init__(self, pdf: pikepdf.Pdf):
        names = pdf.Root.get("/Names")
        tree = names.get("/Dests") if isinstance(names, pikepdf.Dictionary) else None
        self._tree = pikepdf.NameTree(tree) if tree is not None else None
        legacy = pdf.Root.get("/Dests")
        self._legacy = legacy if isinstance(legacy, pikepdf.Dictionary) else None

    def lookup(self, name):
        key = str(name) if isinstance(name, pikepdf.String) else str(name)[1:]
        if self._tree is not None:
            try:
                return self._tree[key]
            except (KeyError, ValueError, TypeError, pikepdf.PdfError):
                pass
        if self._legacy is not None:
            return self._legacy.get("/" + key)
        return None


def _dest_array(dest, names: _Destinations):
    for _ in range(4):
        if isinstance(dest, pikepdf.Array):
            return dest
        if isinstance(dest, pikepdf.Dictionary):
            dest = dest.get("/D")
        elif isinstance(dest, (pikepdf.Name, pikepdf.String)):
            dest = names.lookup(dest)
        else:
            return None
    return None


def _bookmark_target(item, names: _Destinations):
    dest = item.get("/Dest")
    if dest is None:
        action = item.get("/A")
        if isinstance(action, pikepdf.Dictionary) and str(action.get("/S")) == "/GoTo":
            dest = action.get("/D")
    return _dest_array(dest, names)


def _number(value) -> float | None:
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError, pikepdf.PdfError):
        return None


def _destination_top(dest, mediabox_top: float) -> float | None:
    """The destination's y converted to the top-left origin: /XYZ left top zoom, /FitH top."""
    kind = str(dest[1]) if len(dest) > 1 else ""
    if kind == "/XYZ" and len(dest) > 3:
        y = _number(dest[3])
    elif kind in ("/FitH", "/FitBH") and len(dest) > 2:
        y = _number(dest[2])
    else:
        return None
    return None if y is None else mediabox_top - y


def read_bookmarks(pdf: Path) -> list[Bookmark]:
    """The outline, flattened in order with levels. [] when there is none."""
    try:
        with pikepdf.open(pdf) as doc:
            outlines = doc.Root.get("/Outlines")
            first = outlines.get("/First") if isinstance(
                outlines, pikepdf.Dictionary) else None
            if first is None:
                return []
            names = _Destinations(doc)
            page_of = _page_numbers(doc)
            result = []
            for item, level in _outline_items(first):
                title = " ".join(str(item.get("/Title", "")).split())
                page = top = width = None
                dest = _bookmark_target(item, names)
                if dest is not None and len(dest) > 0:
                    page = page_of.get(dest[0].objgen) if isinstance(
                        dest[0], pikepdf.Dictionary) else None
                if page is not None:
                    box = [float(v) for v in doc.pages[page - 1].mediabox]
                    width = box[2] - box[0]
                    top = _destination_top(dest, box[3])
                result.append(Bookmark(title, level, page, top, width))
            return result
    except pikepdf.PdfError:
        return []


def _key(text: str) -> str:
    """The text key of a claim: the whole text when short, else its head and tail."""
    if len(text) <= _KEY_HEAD + _KEY_TAIL:
        return text
    return text[:_KEY_HEAD] + "…" + text[-_KEY_TAIL:]


def _heading_role(level: int) -> Role:
    return _HEADING_ROLES[min(max(level, 1), 6) - 1]


# Documents longer than this skip the tag-tree read (pdfplumber costs about 0.4 s a dense page).
MAX_TAG_PAGES = 300

_log = logging.getLogger(__name__)


def shared_tags(run) -> dict[int, TagPage]:
    """The run's tag read: made once, bounded and failure-safe, then reused by every pass
    (evidence.witness for facts and fills, order_evidence.apply for the reading order).

    {} for an untagged PDF, a document over MAX_TAG_PAGES, or a read that failed; a failure
    leaves an "order-unchecked" fact on the root and a log line, and never aborts the
    conversion. The result is kept in `run.cache` ("tags")."""
    cache = run.cache
    if "tags" not in cache:
        tags: dict[int, TagPage] = {}
        if len(run.doc.pages) <= MAX_TAG_PAGES:
            try:
                tags = read_tags(run.working, jobs=run.workers.jobs, executor=run.workers.pool)
            except Exception as error:  # optional evidence: any failure leaves the tags unread
                detail = f"{type(error).__name__}: {error}"
                _log.warning("tag tree unreadable, structure and reading-order checks "
                             "skipped: %s", detail)
                run.doc.root.facts.append(Fact(
                    "order-unchecked", Source.TAGS,
                    f"The tag tree could not be read ({detail})"))
        cache["tags"] = tags
    return cache["tags"]


class TagWitness:
    """The tag tree as a Witness: one Claim per element with a role or with content, in
    tree order (which is the author's reading order).

    Pure wrappers are not claims: a role-less element with child elements (/Document, /Sect,
    a /Div around blocks) would match everything on its page. A role-less element is claimed
    only when it holds text itself and no ancestor was claimed, so a /Span inside a /P adds
    nothing but a bare /Div paragraph or a /Formula still counts."""
    source = Source.TAGS
    name = "tag tree"

    def __init__(self, tags: dict[int, TagPage]):
        self._tags = tags

    @classmethod
    def open(cls, pdf: Path, *, jobs: int | None = None,
             executor: Executor | None = None) -> TagWitness | None:
        """None for an untagged PDF, so callers can skip it. `jobs` and `executor` go to
        read_tags: a conversion passes its own pool so no process is added beyond it."""
        tags = read_tags(pdf, jobs=jobs, executor=executor)
        return cls(tags) if tags else None

    def pages(self) -> set[int]:
        return set(self._tags)

    def claims(self, page: int) -> PageClaims | None:
        tagged = self._tags.get(page)
        if tagged is None:
            return None
        order: list[Claim] = []

        def visit(element: TagElement, sects: int, claimed: bool) -> None:
            sects += element.tag == "/Sect"
            role = ROLE_OF_TAG.get(element.tag)
            level = None
            if element.tag == "/H":
                level = min(max(sects, 1), 6)
                role = _heading_role(level)
            elif role in _HEADING_ROLES:
                level = _HEADING_ROLES.index(role) + 1
            own = role is not None or (
                not claimed and not element.children and bool(element.text))
            if own:
                attrs: dict = {} if level is None else {"level": level}
                if element.tag == "/H":
                    attrs["generic"] = True   # the level is a guess from /Sect nesting
                if element.tag == "/H":
                    attrs["generic"] = True   # the level is a guess from /Sect nesting
                for name in ("alt", "actual_text", "scope"):
                    if getattr(element, name) is not None:
                        attrs[name] = getattr(element, name)
                order.append(Claim(element.bbox, role, _key(element.text) or None, attrs))
            for child in element.children:
                visit(child, sects, claimed or own)

        for element in tagged.elements:
            visit(element, 0, False)
        return PageClaims(page, order, tagged.tagged_share >= TRUSTED_SHARE)


def _fold(text: str) -> str:
    return " ".join(text.split()).casefold()


class BookmarkWitness:
    """The outline as heading claims: a bookmark whose title matches a heading's text on its
    page claims that heading at the bookmark's level. Trusted when the outline has at least
    MIN_BOOKMARKS entries and 80% of them resolve to a page.

    A claim needs a box: the page's full width (Bookmark.width, 612 when unknown) and the
    band [top - 2, top + 14]. A bookmark without a destination y is skipped."""
    source = Source.TAGS
    name = "bookmarks"
    MIN_BOOKMARKS = 3
    RESOLVED_SHARE = 0.8

    def __init__(self, bookmarks: list[Bookmark], page_texts: dict[int, list[str]]):
        self._bookmarks = bookmarks
        self._texts = page_texts

    def pages(self) -> set[int]:
        return {b.page for b in self._bookmarks if b.page is not None and b.top is not None}

    def _trusted(self) -> bool:
        total = len(self._bookmarks)
        resolved = sum(b.page is not None for b in self._bookmarks)
        return total >= self.MIN_BOOKMARKS and resolved >= self.RESOLVED_SHARE * total

    def claims(self, page: int) -> PageClaims | None:
        lines = [_fold(line) for line in self._texts.get(page, ())]
        found = []
        for bookmark in self._bookmarks:
            if bookmark.page != page or bookmark.top is None:
                continue
            title = _fold(bookmark.title)
            if title and any(line.startswith(title) for line in lines):
                found.append(bookmark)
        if not found:
            return None
        found.sort(key=lambda b: b.top)
        order = [Claim((0.0, b.top - 2, b.width or _DEFAULT_WIDTH, b.top + 14),
                       _heading_role(b.level), _key(b.title), {"level": b.level})
                 for b in found]
        return PageClaims(page, order, self._trusted())
