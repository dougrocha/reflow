"""Move one block of a page beside another, for a reviewer's decision (analyze.decisions_apply):
the fingerprint that finds a block again, what may move, and the order a parent had before."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterator
from dataclasses import dataclass
from itertools import pairwise, takewhile
from typing import Final

from reflow.analyze.anchors import SHA_CHARS, UNDECIDED, Anchor, anchor_of, text_sha
from reflow.analyze.blocks import Marker, follows, marker_of, roman, sentence_runs_on
from reflow.analyze.constants import LIST_ACROSS_PAGES, ROMAN_VALUES
from reflow.model import HEADING_ROLES, Document, Node, Role

PARENTS = frozenset({Role.DOC, Role.SECTION, Role.BOX})
MOVABLE = frozenset({Role.P, Role.LIST, Role.TABLE, Role.FIGURE, Role.BOX, Role.FORM, Role.GROUP})
UNDECIDED_ORDER: Final = "undecided_order"     # parent.attrs: the first place of each child, in today's order

type PageEnds = tuple[set[int], set[int]]
type Place = tuple[int, bool]     # beside which block of a PageOrder, and whether after it


def original_children(parent: Node) -> list[Node]:
    order = parent.attrs.get(UNDECIDED_ORDER)
    if order is None:
        return parent.children
    return [child for _, child in sorted(zip(order, parent.children, strict=True), key=lambda x: x[0])]


def _original_text(node: Node) -> str:
    prior = node.attrs.get(UNDECIDED)
    return (prior["text"] if prior else node.text) or ""


def block_sha(block: Node) -> str:
    def texts(node: Node) -> Iterator[str]:
        yield text_sha(_original_text(node))
        for child in original_children(node):
            yield from texts(child)

    return hashlib.sha256(json.dumps(list(texts(block))).encode("utf-8")).hexdigest()[:SHA_CHARS]


def takes(beside: Node, after: bool) -> bool:
    return beside.role in MOVABLE or after and beside.role in HEADING_ROLES


def index(parent: Node, child: Node) -> int:
    return next(i for i, c in enumerate(parent.children) if c is child)


def path(parent: Node, start: int, end: int, after: bool) -> tuple[list[Node], bool]:
    """The siblings a move takes the child at `start` past to go beside the one at `end` (none when
    it is in place), and whether it goes later."""
    later = start < end
    passed = parent.children[min(start, end) + 1:max(start, end)]
    if after == later:
        passed.append(parent.children[end])
    return [n for n in passed if n.role != Role.ARTIFACT], later


def _roman_value(marker: Marker) -> int | None:
    letters = marker.text.strip("().").lower()
    return roman(letters) if letters and set(letters) <= ROMAN_VALUES.keys() else None


def _numbering_goes_on(last: str, first: str) -> bool:
    def shape(marker: str) -> str:
        return re.sub("[A-Z]+", "A", re.sub("[a-z]+", "a", re.sub("[0-9]+", "0", marker)))

    a, b = (marker_of(f"{m}." if m.isalnum() else m) for m in (last, first))
    if a is None or b is None or not b.value or shape(last) != shape(first):
        return False
    before, now = _roman_value(a), _roman_value(b)
    return follows(a, b) or before is not None and now == before + 1


def _last_markers(block: Node) -> Iterator[str]:
    """The marker of the last item, then of the last item nested in it, and so on down."""
    items = [n for n in block.children if n.role == Role.LI]
    if items:
        yield items[-1].attrs.get("marker", "")
        for nested in [n for n in items[-1].children if n.role == Role.LIST][-1:]:
            yield from _last_markers(nested)


def _one_list(a: Node, b: Node) -> bool:
    first = next((n.attrs.get("marker", "") for n in b.children if n.role == Role.LI), "")
    if any(_numbering_goes_on(last, first) for last in _last_markers(a)):
        return True
    group = a.attrs.get("parent") or ""     # Docling's list, split at the page break
    return group.startswith("#/groups/") and group == b.attrs.get("parent") or all(
        any(LIST_ACROSS_PAGES in why for n in x.walk() for why in n.attrs.get("why", []))
        for x in (a, b))


def _runs_on(a: Node, b: Node) -> bool:
    if a.role == b.role == Role.P:
        return sentence_runs_on(_original_text(a), _original_text(b))
    return a.role == b.role == Role.LIST and _one_list(a, b)


def page_ends(doc: Document) -> PageEnds:
    """The blocks that run on to the next page, and those that came from the page before."""
    blocks = list(doc.flow())
    runs_on = {id(n) for n in blocks if len(n.attrs.get("pages", ())) > 1}
    came = {id(n) for n in blocks if "trail" in n.attrs}
    body = [n for n in blocks if n.role not in (Role.ARTIFACT, Role.NOTE) and "trail" not in n.attrs]
    for a, b in pairwise(body):
        if a.page is not None and b.page == a.page + 1 and _runs_on(a, b):
            runs_on.add(id(a))
            came.add(id(b))
    return runs_on, came


def parts_pages(ends: PageEnds, block: Node, passed: list[Node], later: bool) -> bool:
    """Whether a move puts a block between a page's edge and one that goes on across it."""
    runs_on, came = ends
    held, fixed = (came, runs_on) if later else (runs_on, came)
    return id(block) in held or any(id(n) in fixed for p in passed
                                   for n in (p.walk() if p.role == Role.SECTION else (p,)))


@dataclass(frozen=True)
class PageOrder:
    page: int
    blocks: list[tuple[Node, Anchor]]
    places: list[Place]
    refused: dict[int, set[Place]]


def page_orders(doc: Document) -> Iterator[PageOrder]:
    ends = page_ends(doc)
    for parent in doc.root.walk():
        if parent.role not in PARENTS:
            continue
        pages: dict[int, list[tuple[int, Anchor]]] = {}
        for i, child in enumerate(parent.children):
            anchor = anchor_of(child)
            if anchor and (anchor.text_sha or anchor.crop_sha) and takes(child, True):
                pages.setdefault(anchor.page, []).append((i, anchor))
        for page, found in pages.items():
            at = [i for i, _ in found]
            blocks = [(parent.children[i], anchor) for i, anchor in found]
            places = [(i, after) for i, (b, _) in enumerate(blocks) for after in (False, True) if takes(b, after)]
            refused = {i: _refused(parent, at, i, places, ends)
                       for i, (b, _) in enumerate(blocks) if b.role in MOVABLE}
            if any(len(r) < len(places) for r in refused.values()):
                yield PageOrder(page, blocks, places, refused)


def _refused(parent: Node, at: list[int], start: int, places: list[Place], ends: PageEnds) -> set[Place]:
    """The places that leave the block where it is, which are the nearest, and those that part two
    pages, which are the farthest: a move that parts them still does when it goes on."""
    block = parent.children[at[start]]

    def moves(place: Place) -> tuple[list[Node], bool]:
        return path(parent, at[start], at[place[0]], place[1])

    out = {p for p in places if p[0] == start}
    for way in ([p for p in reversed(places) if p[0] < start], [p for p in places if p[0] > start]):
        out.update(takewhile(lambda p: not moves(p)[0], way))
        out.update(takewhile(lambda p: parts_pages(ends, block, *moves(p)), reversed(way)))
    return out


def move(parent: Node, block: Node, beside: Node, after: bool) -> None:
    order = parent.attrs.setdefault(UNDECIDED_ORDER, list(range(len(parent.children))))
    start = index(parent, block)
    parent.children.pop(start)
    place = order.pop(start)
    end = index(parent, beside) + after
    parent.children.insert(end, block)
    order.insert(end, place)


def restore(parent: Node) -> None:
    parent.children = original_children(parent)
    parent.attrs.pop(UNDECIDED_ORDER, None)
