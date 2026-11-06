"""The chunks of the transcript: whole pages, sized for the viewer's first load (make_chunks),
and the links between them (resolve_links)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from markupsafe import escape

from reflow.analyze.sections import heading_of
from reflow.extract.forms import DetectionSource
from reflow.model import HEADING_LEVEL, Document, Node, Role
from reflow.names import CHUNKS_DIR
from reflow.render.html import (
    BLANK_FORM_NOTE,
    DRAWN_FORM_NOTE,
    FORM_NOTE,
    SCAN_FORM_NOTE,
    NodeRenderer,
    Slice,
    is_ocr,
    leaves,
    ocr_note,
    review_note,
    split_by_page,
)
from reflow.render.links import attribute
from reflow.render.pagenames import page_text
from reflow.render.pages import page_filename

# Chunks are whole pages. The first chunk is small, because the viewer fetches it before
# anything else and its size is the viewer's first-load cost: it takes page 1, then more pages
# only while they keep it within FIRST_TARGET_BYTES. Later chunks start a new chunk at a page
# boundary once the current one reaches TARGET_BYTES, or at a page that opens a top-level
# section once it has MIN_BYTES. The shell (index.html) inlines chunks until the same rule
# would close the section (see inline_count).
FIRST_TARGET_BYTES = 30_000


MIN_BYTES = 40_000


TARGET_BYTES = 150_000


@dataclass
class Chunk:
    number: int
    pages: list[int] = field(default_factory=list)
    html: str = ""
    first_heading: str | None = None
    opens_section: bool = False  # its first page opens with a top-level heading

    @property
    def href(self) -> str:
        return f"{CHUNKS_DIR}/{self.number:04d}.html"

    @property
    def page_range(self) -> str:
        return (str(self.pages[0]) if len(self.pages) == 1
                else f"{self.pages[0]}–{self.pages[-1]}")


# A contents page number links to its page with a placeholder, filled in by resolve_links once
# the chunks exist (the chunk a page lands in is only known after rendering).
# "\x00p12\x00" points at page 12; "\x00p12:n-ab\x00" at the element n-ab, which is on page 12.
PAGE_LINK = re.compile("\x00p(\\d+)(?::([^\x00]*))?\x00")


def _items_html(items: list[Node | Slice], r: NodeRenderer) -> str:
    def one(item: Node | Slice) -> str:
        if isinstance(item, Slice):
            heading = item.items[0] if item.items[0] is heading_of(item.section) else None
            return r.section(heading, r.section_items(heading, item.items, lambda items: _items_html(items, r), item.section))
        return r.render(item)

    return r._cell_fields(items, one)


def _page_html(number: int, label: str, items: list[Node | Slice], r: NodeRenderer,
               has_image: bool, note: str = "") -> str:
    name = page_text(number, label)
    view = (f" <a {attribute('href', 'pages/', page_filename(number), r.version_query)}>View original page {escape(name)}</a>"
            if has_image else "")
    return (f'<div class="pg" {attribute("id", "p", number)} {attribute("data-page", number)}>'
            f'<p class="pg-label"><span>Page {escape(name)}</span>{view}</p>{note}'
            f'{_items_html(items, r)}</div>')


def resolve_links(html: str, chunk_of_page: dict[int, Chunk]) -> str:
    """Point the page-number placeholders at the chunk file holding each page. The links are
    chunks/NNNN.html#pN from every page, because chunk.html sets <base href="../">: a bare
    "#pN" or "NNNN.html#pN" would resolve against the output root, not against chunks/."""
    def link(match: re.Match[str]) -> str:
        page = int(match.group(1))
        chunk = chunk_of_page.get(page)
        if chunk is None:
            # attach_links publishes a link to a page the document lacks as plain text, so a
            # placeholder here is a bug; an href="#" would jump a reader to the top.
            raise ValueError(f"page link to page {page}, which no chunk holds")
        return f"{chunk.href}#{match.group(2) or f'p{page}'}"
    return PAGE_LINK.sub(link, html)


def opens_top_section(items: list[Node | Slice]) -> bool:
    """Whether the page starts a top-level section: its first item is the slice of a level-2
    SECTION that begins here, with the heading as its first node."""
    first = items[0] if items else None
    return (isinstance(first, Slice) and first.section.attrs.get("level") == 2
            and first.items[0] is heading_of(first.section))


def make_chunks(doc: Document, r: NodeRenderer, has_images: bool) -> list[Chunk]:
    by_page: dict[int, list[Node | Slice]] = {p.number: [] for p in doc.pages}
    split_by_page(doc.root.children, by_page)

    chunks = [Chunk(1)]
    size = 0
    fields = [n for n in doc.root.walk() if n.role == Role.FIELD]
    note = ""
    if fields:
        sources = {n.attrs["detected"] for n in fields if n.attrs.get("detected")}
        note = (SCAN_FORM_NOTE if sources - {DetectionSource.TEXT, DetectionSource.DRAWN} else DRAWN_FORM_NOTE if DetectionSource.DRAWN in sources
                else BLANK_FORM_NOTE if sources else FORM_NOTE)
    infos = {p.number: p for p in doc.pages}
    for number, items in by_page.items():
        opens_section = opens_top_section(items)
        notes = note if number == next(iter(by_page)) else ""
        notes += ocr_note(infos[number], any(is_ocr(n) for item in leaves(items)
                                             for n in item.walk()))
        notes += review_note(items)
        html = _page_html(number, r.labels.get(number, str(number)), items, r, has_images,
                          notes)
        first = len(chunks) == 1
        if chunks[-1].pages and (
                size + len(html) > FIRST_TARGET_BYTES if first
                else size >= TARGET_BYTES or (opens_section and size >= MIN_BYTES)):
            chunks.append(Chunk(len(chunks) + 1))
            size = 0
        chunk = chunks[-1]
        if not chunk.pages:
            chunk.opens_section = opens_section
        chunk.pages.append(number)
        chunk.html += html
        size += len(html)
        if chunk.first_heading is None:
            chunk.first_heading = next((n.text for n in leaves(items)
                                        if n.role in HEADING_LEVEL and n.role != Role.H1), None)
    return chunks


def inline_count(chunks: list[Chunk]) -> int:
    """How many chunks the shell (index.html) carries: the first section, as it was before the
    first chunk was made small. Chunks are taken in order until the next one opens a top-level
    section and MIN_BYTES are in, or TARGET_BYTES are in. Always at least one."""
    total = len(chunks[0].html)
    count = 1
    for chunk in chunks[1:]:
        if total >= TARGET_BYTES or (chunk.opens_section and total >= MIN_BYTES):
            break
        total += len(chunk.html)
        count += 1
    return count
