"""Render the document model as chunked, accessible HTML (spec §6).

Output layout (paths relative to the output directory):
    index.html          shell: title, contents, first chunk inline, a slot per chunk
    chunks/0001.html    each chunk as a full standalone page (works without JS)
    toc.json            every heading → chunk + anchor
    assets/             viewer.css (transcript.css + viewer.css), viewer.js
review.json, document.json, the layout sidecars, page images (pages/) and figures (figures/)
are written by reflow.output.publish and reflow.analyze.enrich.describe; the renderer scores
nothing and reads the document as it is given.
"""

from __future__ import annotations

import json
import math
import os
import warnings
import re
import shutil
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path

from jinja2 import Environment, PackageLoader, select_autoescape
from markupsafe import Markup, escape

from reflow.analyze.sections import heading_of
from reflow.model import MARK_RANK, Document, Mark, Node, PageInfo, Role, Source, Span, figure_role
from reflow.render.alt import figure_alt, figure_headings
from reflow.render.annotations import SEPARATOR, annotations
from reflow.analyze.language import (
    block_language,
    document_language,
    is_ltr_text,
    is_rtl_text,
    ltr_block_language,
    page_languages,
    detect_latin_language,
    second_block_language,
    STOPWORDS,
)
from reflow.render.pagenames import page_count_text, page_text
from reflow.render.pages import page_filename
from reflow.run import PAGE_WIDTH

# Chunks are whole pages. The first chunk is small, because the viewer fetches it before
# anything else and its size is the viewer's first-load cost: it takes page 1, then more pages
# only while they keep it within FIRST_TARGET_BYTES. Later chunks start a new chunk at a page
# boundary once the current one reaches TARGET_BYTES, or at a page that opens a top-level
# section once it has MIN_BYTES. The shell (index.html) inlines chunks until the same rule
# would close the section (see inline_count).
FIRST_TARGET_BYTES = 30_000
MIN_BYTES = 40_000
TARGET_BYTES = 150_000
# Headings up to this level appear in the inline contents; toc.json has all of them.
TOC_DEPTH = 3
TOC_MAX_INLINE = 400  # past this many entries, inline contents only lists h2

HEADINGS = {Role.H1: 1, Role.H2: 2, Role.H3: 3, Role.H4: 4, Role.H5: 5, Role.H6: 6}
# Roman numerals up to 39 (the list markers the layout reads: "i" to "xxxix").
ROMAN_NUMERAL = re.compile(r"^x{0,3}(ix|iv|v?i{0,3})$", re.I)
ROMAN_VALUE = {"i": 1, "v": 5, "x": 10}


def attribute(name: str, *parts: object) -> str:
    """Write one quoted attribute, or omit invalid None values in production.

    Tests enable REFLOW_STRICT_HTML_ATTRIBUTES to expose malformed model states.
    Parts allow generated prefixes/suffixes without stringifying None first.
    """
    if any(part is None for part in parts):
        message = f"HTML attribute {name!r} cannot be None"
        if os.environ.get("REFLOW_STRICT_HTML_ATTRIBUTES") == "1":
            raise ValueError(message)
        warnings.warn(message, RuntimeWarning, stacklevel=2)
        return ""
    return f'{name}="' + "".join(str(escape(part)) for part in parts) + '"'


def _is_legal_label(marker: str) -> bool:
    """A parenthesized label as printed: "(a)", "(1)", "(A)", "(ii)"."""
    return marker.startswith("(") and marker.endswith(")")


def _roman_value(token: str) -> int | None:
    """The value of a roman numeral token ("iv" is 4), or None when it is not one."""
    if not token or not ROMAN_NUMERAL.match(token):
        return None
    vals = [ROMAN_VALUE[c] for c in token.lower()]
    return sum(-v if i + 1 < len(vals) and v < vals[i + 1] else v for i, v in enumerate(vals))


def _ordered_attrs(markers: list[str]) -> str:
    """The type and start of an ordered list from its printed markers: "3." starts at 3, "iv."
    is roman from 4, "c." is the letter from 3. A lone "i" is a letter unless "ii" follows it."""
    token = (markers[0] if markers else "").strip("().")
    if token.isdigit():
        return f" {attribute('start', int(token))}" if token != "1" else ""
    value = _roman_value(token)
    if value is not None and (len(token) > 1 or (len(markers) > 1 and
                                                  _roman_value(markers[1].strip("().")) == 2)):
        kind = "i" if token.islower() else "I"
        return f" {attribute('type', kind)}" + (f" {attribute('start', value)}" if value != 1 else "")
    if len(token) == 1 and token.isalpha():
        kind = "a" if token.islower() else "A"
        start = ord(token.lower()) - 96
        return f" {attribute('type', kind)}" + (f" {attribute('start', start)}" if start != 1 else "")
    return ""


# Authoring-tool defaults that say nothing about the field: "Text1", "Text Field 3",
# "undefined_2", "Check Box1", "fill_4", "Field12", a bare number.
_JUNK_FIELD_NAME = re.compile(
    r"^(?:(?:text(?: ?field| ?box)?|check ?box|checkbox|radio(?: ?button)?|button|"
    r"combo(?: ?box)?|list(?: ?box)?|dropdown|drop down|undefined|fill|field|f)"
    r" ?\d*(?: \d+)?|\d+)$", re.I)


@dataclass
class Chunk:
    number: int
    pages: list[int] = field(default_factory=list)
    html: str = ""
    first_heading: str | None = None
    opens_section: bool = False  # its first page opens with a top-level heading

    @property
    def href(self) -> str:
        return f"chunks/{self.number:04d}.html"

    @property
    def page_range(self) -> str:
        return (str(self.pages[0]) if len(self.pages) == 1
                else f"{self.pages[0]}–{self.pages[-1]}")


def anchor(node: Node) -> str:
    """Stable HTML id from the node id ("12:ab12cd" → "n12-ab12cd")."""
    return "n" + re.sub(r"[^0-9a-zA-Z_-]", "-", node.id)


def _in_capitals(text: str) -> bool:
    """A heading printed in capitals: two capital letters or more and no lower-case one. The
    stylesheet spaces its letters a little (.caps); the text keeps the case it was printed in."""
    return sum(c.isupper() for c in text) >= 2 and not any(c.islower() for c in text)


def _bold_lead_in(node: Node) -> bool:
    """A paragraph set wholly in bold, such as a lead-in over the paragraph it introduces. The
    stylesheet keeps it close to what follows (.lead)."""
    text = node.text or ""
    start, end = len(text) - len(text.lstrip()), len(text.rstrip())
    return end > start and any(m.kind == "strong" and m.start <= start and m.end >= end and
                               text[m.start:m.end] == m.text for m in node.marks)


# Patterns for what linkify turns into a link. URLs: http(s):// or www., up to whitespace or a
# closing paren (trailing punctuation is cut off the link). Emails. US phone numbers, formatted
# only, so plain 10-digit figures (budget amounts, IDs) stay text: (480) 827-5780,
# 480-827-5780, 1-800-555-1212. Groups of the phone pattern are 4/5 = area (with or without
# parentheses), 6 = exchange, 7 = subscriber.
_URL = r'https?://[^\s)]+|www\.[^\s)]*[^\s).,;:?!]'
_EMAIL = r'[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}'
_PHONE = (r'(?<![\d-])(?:\+?1[-.\s])?(?:\(([0-9]{3})\)\s?|([0-9]{3})[-.])'
          r'([0-9]{3})[-.]([0-9]{4})(?![\d-])')
_AUTO_LINK = re.compile(f'({_URL})|({_EMAIL})|({_PHONE})')


def auto_links(text: str) -> list[tuple[int, int, str]]:
    """The URLs, emails and phone numbers in `text` as (start, end, href): the range the link
    covers, without the punctuation that ends a sentence after a URL."""
    found = []
    for match in _AUTO_LINK.finditer(text):
        if match.group(1):
            url = match.group(1)
            while url and url[-1] in '.,;:)?!':
                url = url[:-1]
            href = url if url.startswith('http') else f'https://{url}'
            found.append((match.start(), match.start() + len(url), href))
        elif match.group(2):
            found.append((match.start(), match.end(), f'mailto:{match.group(2)}'))
        else:
            tel = f'+1{match.group(4) or match.group(5)}{match.group(6)}{match.group(7)}'
            found.append((match.start(), match.end(), f'tel:{tel}'))
    return found


def linkify(text: str) -> str:
    """Convert URLs, emails, and phone numbers in text to HTML links, escaping the rest."""
    out, at = [], 0
    for start, end, href in auto_links(text):
        out.append(f"{escape(text[at:start])}<a {attribute('href', href)}>{escape(text[start:end])}</a>")
        at = end
    out.append(str(escape(text[at:])))
    return Markup("".join(out))


SAFE_LINK = re.compile(r"^(https?://|mailto:|tel:|ftp://|#)", re.I)


def _href(target: str) -> str | None:
    """The href a link span's target becomes, or None when the target is not one a page may
    link to. "#p12" is a page: a placeholder resolve_links points at the chunk file holding it."""
    page = re.fullmatch(r"#p(\d+)", target)
    if page:
        return f"\x00p{page.group(1)}\x00"
    return target if SAFE_LINK.match(target) else None


def ref_id(note: str, count: str | int = "") -> str:
    """The id of a note reference: "r-<note>" for the first, "r-<note>-<n>" for the n-th."""
    return f"r-{note}" + (f"-{count}" if count and str(count) != "1" else "")


def _anchor_tags(span: Span, page: int | None) -> tuple[str, str]:
    """The opening and closing tags of a span's anchor; none for a link target a page may not
    link to (its text stays plain)."""
    if span.kind == "noteref":
        # The note is on the same page; a bare "#n-<id>" would resolve against the chunk's
        # <base href="../">, so it goes through the page placeholder like a page link. The
        # marker is raised, as the page sets it (notes.find_references reads only raised runs).
        note, _, count = span.target.partition("#")
        frag = f"n-{note}"
        href = f"\x00p{page}:{frag}\x00" if page is not None else f"#{frag}"
        return (f"""<sup><a role="doc-noteref" {attribute('href', href)} {attribute('id', ref_id(note, count))}>""",
                "</a></sup>")
    href = _href(span.target)
    if href is None:
        return "", ""
    rel = ' rel="noopener"' if re.match(r"https?://", href, re.I) else ""
    return f"<a {attribute('href', href)}{rel}>", "</a>"


_DOUBT = "OCR is unsure of this word"
# Nesting by rank, outermost first: an anchor (a link or note reference) at 0, then the marks
# in the model's order (MARK_RANK), one rank further in.
_ANCHOR_RANK = 0
_UNREAD = ('<del class="unread-word" data-generated><span role="img" '
           'aria-label="struck word, unreadable"></span></del>')


def _mark_tags(mark: Mark) -> tuple[str, str]:
    if mark.kind == "fix":   # a reviewer's correction: the page shows the word, the tooltip OCR's reading
        was = escape(mark.alt)
        return (f'<span class="reviewed-fix" {attribute("data-was", was)} '
                f'{attribute("title", "Corrected by a reviewer. OCR read: ", was)}>'), "</span>"
    if mark.kind == "doubt":
        if mark.alt:
            alt = escape(mark.alt)
            return (f'<span class="ocr-doubt" {attribute("data-alt", alt)} '
                    f'{attribute("title", _DOUBT, ". The document suggests: ", alt)}>'), "</span>"
        return f"""<span class="ocr-doubt" {attribute('title', _DOUBT)}>""", "</span>"
    return f"<{mark.kind}>", f"</{mark.kind}>"


@dataclass
class _Element:
    """One element over text[start:end]: what the emitter opens and closes."""
    start: int
    end: int
    rank: int
    open: str
    close: str


def _emit(text: str, spans: list[Span], marks: list[Mark], lo: int, hi: int, page: int | None,
          auto: bool) -> Markup:
    """text[lo:hi] as HTML: spans (an offset range over the whole text) as anchors, marks as
    their elements, and, when `auto`, the URLs, emails and phones of the stretches no span
    covers as links. The elements nest by rank, outermost first (anchor, ins/del, strong, em,
    doubt, sup); where a higher-ranked element starts or ends inside a lower-ranked one, the lower
    is closed and re-opened, so the HTML is always well nested. An anchor is outermost, so it
    is never split. A sup inside a note reference is left out (the reference is already
    raised). The spans and marks fit the text: Node.check_inline holds them to it."""
    elements: list[_Element] = []
    free: list[tuple[int, int]] = []        # the stretches of [lo, hi) that no span covers
    raised: list[tuple[int, int]] = []      # the note references, set as <sup> already
    at = lo
    for span in sorted(spans, key=lambda sp: (sp.start, sp.end)):
        if span.kind == "noteref":
            raised.append((span.start, span.end))
        start, end = max(span.start, lo), min(span.end, hi)
        if end <= start:
            continue
        free.append((at, start))
        elements.append(_Element(start, end, _ANCHOR_RANK, *_anchor_tags(span, page)))
        at = end
    free.append((at, hi))
    if auto:
        for start, end in free:
            for a, b, href in auto_links(text[start:end]):
                elements.append(_Element(start + a, start + b, _ANCHOR_RANK, f"<a {attribute('href', href)}>", "</a>"))
    points: dict[int, int] = {}
    for mark in marks:
        if mark.kind == "sup" and any(a <= mark.start and mark.end <= b for a, b in raised):
            continue
        if mark.kind == "del-unread":
            if lo <= mark.start <= hi:
                points[mark.start] = points.get(mark.start, 0) + 1
            continue
        start, end = max(mark.start, lo), min(mark.end, hi)
        if start < end:
            elements.append(_Element(start, end, MARK_RANK[mark.kind] + 1, *_mark_tags(mark)))
    elements.sort(key=lambda e: (e.rank, e.start, -e.end))
    cuts = sorted({lo, hi, *points, *(p for e in elements for p in (e.start, e.end))})
    out: list[str] = []
    stack: list[_Element] = []

    def settle(want: list[_Element]) -> None:
        """Close the open elements down to the ones `want` shares with them, then open the rest."""
        keep = 0
        while keep < min(len(stack), len(want)) and stack[keep] is want[keep]:
            keep += 1
        out.extend(e.close for e in reversed(stack[keep:]))
        out.extend(e.open for e in want[keep:])
        stack[:] = want

    for here, there in zip(cuts, [*cuts[1:], None]):
        if here in points:
            settle([e for e in elements if e.start < here < e.end])
            out.append(_UNREAD * points[here])
        if there is not None:
            settle([e for e in elements if e.start <= here and there <= e.end])
            out.append(str(escape(text[here:there])))
    settle([])
    return Markup("".join(out))


def inline(node: Node, *, auto: bool = True) -> Markup:
    """The node's text as HTML: its spans (links, note references) and marks (strong, em, OCR
    marks) in place, and links for the URLs, emails and phones they do not cover. `auto=False`
    leaves the rest as plain escaped text."""
    text = node.text or ""
    return _emit(text, node.spans, node.marks, 0, len(text), node.page, auto)


def status(node: Node) -> str:
    """What the page says about the node beside its text (render.annotations): what a status
    icon beside it means, from the page's legend ("Accepting New Patients", see
    reflow.analyze.layout.find_legend), and a calendar day's key labels and list notes. Words
    copied from elsewhere on the page sit in a span that says where from (data-from) and the
    boxes they are printed in (data-bbox), so they are never taken for the cell's own text."""
    out = []
    for a in annotations(node):
        if a.origin == "legend":
            out.append(f' <span class="status">— {escape(a.text)}</span>')
            continue
        kind = "day-status" if a.kind == "status" else "day-note"
        boxes = json.dumps([list(b) for b in a.sources], separators=(",", ":"))
        out.append(f'{SEPARATOR}<span {attribute("class", kind)} '
                   f'{attribute("data-from", a.origin)} '
                   f'{attribute("data-bbox", boxes)}>{escape(a.text)}</span>')
    return "".join(out)


# A contents page number links to its page with a placeholder, filled in by resolve_links once
# the chunks exist (the chunk a page lands in is only known after rendering).
# "\x00p12\x00" points at page 12; "\x00p12:n-ab\x00" at the element n-ab, which is on page 12.
PAGE_LINK = re.compile("\x00p(\\d+)(?::([^\x00]*))?\x00")


FIELD_RUN_GAP = 36.0  # boxes this close on one row are one row of a date or a number (pt)


def _same_row_run(a: Node, b: Node) -> bool:
    """b is a text box right after a on the same printed row."""
    return (abs((a.bbox[1] + a.bbox[3]) / 2 - (b.bbox[1] + b.bbox[3]) / 2) <= 3
            and -1 <= b.bbox[0] - a.bbox[2] <= FIELD_RUN_GAP)


class NodeRenderer:
    def __init__(self, figures: dict[str, tuple[str, int, int]], labels: dict[int, str],
                 page_of_label: dict[str, int] | None = None, rtl_document: bool = False,
                 ltr_lang: str | None = None, second_lang: str | None = None,
                 doc_lang: str = "en", version: str = "",
                 page_langs: dict[int, str] | None = None,
                 headings: dict[str, str] | None = None):
        self.figures = figures  # node id → (filename, width, height)
        self.headings = headings or {}  # figure id → the heading before it (render.alt)
        self.labels = labels
        self.page_of_label = page_of_label or {}  # printed page label → page number
        self.rtl_document = rtl_document  # the whole document is right-to-left
        self.ltr_lang = ltr_lang  # the language of its left-to-right blocks, when clear
        self.second_lang = second_lang
        self.doc_lang = doc_lang
        self.page_langs = page_langs or {}  # page number → the language a whole page is in
        self.version_query = f"?v={version}" if version else ""

    def _lang_dir(self, text: str, page: int | None = None) -> str:
        """The block's direction and language when they differ from the document's."""
        tag = block_language(text, self.doc_lang, self.ltr_lang, self.page_langs.get(page))
        lang = f" {attribute('lang', tag)}" if tag else ""
        if not self.rtl_document:
            return (' dir="rtl"' if is_rtl_text(text) else "") + lang
        if is_ltr_text(text):
            return f' dir="ltr"{lang}'
        return lang

    def _heading_text(self, text: str) -> Markup:
        """Tag a short translated half of a bilingual heading when the block is too short."""
        left, separator, right = text.rpartition(" / ")
        primary = self.doc_lang.split("-", 1)[0].lower()
        right_lang = detect_latin_language([right], min_stopwords=1) if separator else None
        lang = right_lang if right_lang and right_lang != primary else self.second_lang
        primary_words = STOPWORDS.get(primary, set())
        right_words = {word for word in re.findall(r"[^\W\d_]+", right.lower())}
        if (lang and self.second_lang and lang != primary and
                left.strip().casefold() != right.strip().casefold() and
                not (right_words & primary_words)):
            return Markup(f"{escape(left)}{escape(separator)}<span {attribute('lang', lang)}>{escape(right)}</span>")
        return escape(text)

    def render(self, node: Node) -> str:
        html = self._render(node)
        if node.attrs.get("provenance") != "ai-drafted":
            return html
        handwritten = node.attrs.get("handwritten") is True
        label = "Handwritten · AI-drafted, not reviewed" if handwritten else "AI-drafted, not reviewed"
        bbox = escape(json.dumps(node.bbox))
        # Decorative art a model chose to leave out leaves its badge out with it.
        hidden = " hidden" if out_of_sight(node) else ""
        return (f'<div class="ai-draft"{hidden} data-provenance="ai-drafted" data-reviewed="false" '
                f'{attribute("data-handwritten", str(handwritten).lower())} '
                f'{attribute("data-bbox", bbox)}>'
                f'<small class="ai-badge" role="note" data-generated>{label}</small>{html}</div>')

    def section(self, heading: Node | None, body: str) -> str:
        """A <section> named by its heading. `heading` is None for the part of a section that
        continues from an earlier page: it has no heading here to name it, so it is a plain
        grouping and not a landmark."""
        label = f" {attribute('aria-labelledby', anchor(heading))}" if heading is not None else ""
        return f"<section{label}>{body}</section>"

    def _render(self, node: Node) -> str:
        role = node.role
        if role in HEADINGS:
            text = (inline(node, auto=False) if node.spans or node.marks
                    else self._heading_text(node.text or ""))
            caps = _in_capitals(node.text or "")
            if role == Role.H1:
                return (f'<p {attribute("class", "title caps" if caps else "title")}'
                        f'{self._lang_dir(node.text or "", node.page)} '
                        f'{node_attrs(node)}>{text}</p>')
            n = HEADINGS[role]
            css = f' {attribute("class", "caps")}' if caps else ""
            return (f'<h{n} {attribute("id", anchor(node))}{css}'
                    f'{self._lang_dir(node.text or "", node.page)} '
                    f'{node_attrs(node)}>{text}{status(node)}</h{n}>')
        if role == Role.SECTION:
            return self.section(heading_of(node), self._cell_fields(node.children))
        if role == Role.LIST:
            return self._list(node)
        if role == Role.FIGURE:
            return self._figure(node)
        if role == Role.TABLE:
            return self._table(node)
        if role == Role.FIELD:
            return self._field(node)
        if role == Role.GROUP:
            return self._group(node)
        if role == Role.BOX:
            return self._box(node)
        if role == Role.CAPTION:
            text = inline(node)
            return (f'<p class="caption"{self._lang_dir(node.text or "", node.page)} '
                    f'{node_attrs(node)}>{text}</p>')
        if role == Role.NOTE and node.attrs.get("marker"):
            return self._footnote(node)
        if role == Role.NOTE:
            text = inline(node)
            return (f'<p class="note"{self._lang_dir(node.text or "", node.page)} '
                    f'{node_attrs(node)}>{text}</p>')
        if node.attrs.get("context"):
            return (f'<p class="continued"{self._lang_dir(node.text or "", node.page)} '
                    f'{node_attrs(node)}>{inline(node, auto=False)}</p>')
        # Linkify paragraphs but not headings
        lines = node.attrs.get("lines")
        text = self._lines(node, lines) if lines else inline(node)
        classes = " ".join(name for name, on in (("i", node.attrs.get("italic")),
                                                 ("lead", _bold_lead_in(node))) if on)
        css = f" {attribute('class', classes)}" if classes else ""
        dir_attr = self._lang_dir(node.text or " ".join(lines or []), node.page)
        return f'<p{css}{dir_attr} {node_attrs(node)}>{text}{status(node)}</p>'

    def _lines(self, node: Node, lines: list[str]) -> Markup:
        """A paragraph set line by line (an address): `node.text` is the lines joined by one
        space, so each line takes the spans and marks that fall in its range. When the text
        was edited since and no longer matches the lines, the paragraph is set as one line,
        so a span or mark is not dropped (a missing line break is cosmetic)."""
        text, at, parts = node.text or "", 0, []
        if not (node.spans or node.marks):
            return Markup("<br>").join(linkify(l) for l in lines)
        if text != " ".join(lines):
            return inline(node)
        for line in lines:
            parts.append(_emit(text, node.spans, node.marks, at, at + len(line), node.page, True))
            at += len(line) + 1
        return Markup("<br>").join(parts)

    def _footnote(self, node: Node) -> str:
        """A footnote: DPUB-ARIA doc-footnote, with a backlink to the reference (the noteref
        span on the body text carries id "r-<id>", later ones "r-<id>-2"...; one backlink per reference)."""
        marker = str(node.attrs["marker"])
        page = node.page
        backs = []
        for count in range(1, int(node.attrs.get("refs", 1)) + 1):
            frag = ref_id(node.id, count)
            back = f"\x00p{page}:{frag}\x00" if page is not None else f"#{frag}"
            many = int(node.attrs.get("refs", 1)) > 1
            label = f"Back to reference {count} to note {marker}" if many \
                else f"Back to the reference to note {marker}"
            text = marker if count == 1 else f"\u21a9{count}"
            backs.append(f"""<a role="doc-backlink" {attribute('href', back)} {attribute('aria-label', label)}>{escape(text)}</a>""")
        return (f'<aside class="footnote" role="doc-footnote" {attribute("id", "n-", node.id)}'
                f'{self._lang_dir(node.text or "", node.page)} '
                f'{node_attrs(node)}>{" ".join(backs)} {inline(node)}</aside>')

    def _item(self, node: Node, label: bool = False) -> str:
        # An item may hold a nested list: its sub-entries, or lettered sub-items. In a legal
        # list (see _list) the item shows its printed label as text, so "(ii)" stays "(ii)".
        nested = "".join(self._list(c) for c in node.children if c.role == Role.LIST)
        if not node.attrs.get("contents"):
            shown = (f'<span class="marker">{escape(node.attrs.get("marker", ""))}</span> '
                     if label and node.attrs.get("marker") else "")
            return (f'<li{self._lang_dir(node.text or "", node.page)} {node_attrs(node)}>'
                    f'{shown}{inline(node)}{status(node)}{nested}</li>')
        # A contents entry: the title, then its page number (linked when it is a page here).
        ref = node.attrs.get("page_ref", "")
        target = self.page_of_label.get(ref)
        number = f"<a {attribute('href', '\x00p', target, '\x00')}>{escape(ref)}</a>" if target else escape(ref)
        return f'<li {node_attrs(node)}>{escape(node.text or "")} {number}{nested}</li>'

    def _list(self, node: Node) -> str:
        if not node.attrs.get("ordered"):
            items = "".join(self._item(c) for c in node.children if c.role == Role.LI)
            return f'<ul {node_attrs(node)}>{items}</ul>'
        markers = [c.attrs.get("marker", "") for c in node.children if c.role == Role.LI]
        if markers and _is_legal_label(markers[0]):
            # A legal list keeps each label as printed, shown as text (see _item): the browser
            # would number "(a)" as "a." and "(1)" as "1.", and would not restart a nested run.
            items = "".join(self._item(c, label=True) for c in node.children if c.role == Role.LI)
            return f'<ol class="legal" role="list" {node_attrs(node)}>{items}</ol>'
        items = "".join(self._item(c) for c in node.children if c.role == Role.LI)
        return f'<ol{_ordered_attrs(markers)} {node_attrs(node)}>{items}</ol>'

    def _table(self, node: Node) -> str:
        caption = next((c for c in node.children if c.role == Role.CAPTION), None)
        rows = [c for c in node.children if c.role == Role.TR]
        # The header band is every leading row of column headers, so a span that starts in one
        # header row and runs into the next stays in the same thead.
        header = []
        for tr in rows:
            if not tr.children or not all(c.role == Role.TH and "scope" not in c.attrs
                                          for c in tr.children):
                break
            header.append(tr)

        def row_html(tr: Node) -> str:
            out = []
            for c in tr.children:
                span = "".join(f" {attribute(k, int(c.attrs[k]))}" for k in ("colspan", "rowspan")
                               if c.attrs.get(k))
                tag = "th" if c.role == Role.TH else "td"
                scope = f" {attribute('scope', c.attrs.get('scope', 'col'))}" if tag == "th" else ""
                cell_id = f" {attribute('id', c.attrs['id'])}" if c.attrs.get("id") else ""
                headers = (f" {attribute('headers', ' '.join(c.attrs['headers']))}"
                           if c.attrs.get("headers") else "")
                bar = "".join(self.render(h) for h in c.children if h.role in HEADINGS)
                fields = bar + self._cell_fields([f for f in c.children
                                                  if f.role in (Role.FIELD, Role.GROUP)])
                trace = f' {node_attrs(c)}' if c.bbox else ""
                out.append(f"<{tag}{scope}{span}{cell_id}{headers}{trace}>{inline(c)}{status(c)}"
                           f"{fields}</{tag}>")
            return f"<tr>{''.join(out)}</tr>"

        label = (caption.text if caption and caption.text
                 else f"Table on page {self.labels.get(node.page or 0, node.page)}")
        cap = f"<caption>{inline(caption)}</caption>" if caption else ""
        head = f"<thead>{''.join(row_html(r) for r in header)}</thead>" if header else ""
        body = f"<tbody>{''.join(row_html(r) for r in rows[len(header):])}</tbody>"
        # The viewer makes this region keyboard-focusable only while the table overflows.
        return (f'<div class="table-wrap" role="region" {attribute("aria-label", label[:120])}>'
                f'<table {attribute("id", anchor(node))} '
                f'{node_attrs(node)}>{cap}{head}{body}</table></div>')

    def _field_name(self, node: Node) -> str:
        """The accessible name of a control with no tooltip, printed label or cell header: its
        PDF field name (last segment, without index brackets), else a generic one. The review
        queue still flags the field; this only keeps the control from being unnamed."""
        raw = str(node.attrs.get("name") or "")
        segment = next((s for s in reversed(raw.split(".")) if re.sub(r"\[\d+\]$", "", s)), "")
        words = re.sub(r"[_\-\s]+", " ", re.sub(r"\[\d+\]$", "", segment)).strip()
        if words and not _JUNK_FIELD_NAME.match(words):
            return words[:160]
        kind = node.attrs.get("kind")
        what = {"checkbox": "Checkbox", "radio": "Option"}.get(kind, "Form field")
        return f"{what} on page {self.labels.get(node.page or 0, node.page)}"

    def _cell_fields(self, fields: list, other=None) -> str:
        """Controls in reading order. Text boxes printed side by side (month / day / year) stay
        on one row; everything else stacks. `other` renders what is not a control."""
        other = other or self.render

        def box(f) -> bool:
            return (isinstance(f, Node) and f.role == Role.FIELD
                    and f.attrs.get("kind") in ("text", "combo") and bool(f.bbox))

        out, run = [], []

        def flush() -> None:
            if len(run) > 1:
                out.append('<div class="field-row">' + "".join(self.render(f) for f in run) + "</div>")
            else:
                out.extend(self.render(f) for f in run)
            run.clear()

        for f in fields:
            if box(f) and run and _same_row_run(run[-1], f):
                run.append(f)
                continue
            flush()
            if box(f):
                run.append(f)
            else:
                out.append(other(f))
        flush()
        return "".join(out)

    def _prefers_caption(self, node: Node) -> bool:
        """A field of a non-English document whose tooltip is English but whose printed caption
        is bound to it: the reader hears the caption, not a translation of the form's source."""
        a = node.attrs
        if a.get("label") != "tooltip" or not node.text or not a.get("aria"):
            return False
        if self.doc_lang.split("-", 1)[0].lower() == "en":
            return False
        caption = detect_latin_language([node.text], min_stopwords=1)
        tooltip = detect_latin_language([a["aria"]], min_stopwords=1)
        if caption == "en" or tooltip not in (None, "en"):
            return False
        # Short names ("Patient Name") have no function words to detect, so a tooltip that
        # shares no word with the caption is taken for a translation of it, not the same words.
        def words(text: str) -> set[str]:
            return {w for w in re.findall(r"[^\W\d_]{3,}", text.lower())}
        return not words(a["aria"]) & words(node.text)

    def _field(self, node: Node) -> str:
        """A form control and its label. Typing is for reading along only: nothing is submitted
        (there is no <form>), and ids are the page and annotation index, unique per document."""
        a = node.attrs
        kind, fid = a.get("kind"), a.get("fid")
        attrs = [attribute("id", fid), node_attrs(node)]
        # Where the control lives in the PDF: the AcroForm field's fully qualified name, and for
        # a checkbox or radio its export value. The viewer's "Download filled PDF" fills the
        # original with these (radios of one group share the field name).
        if a.get("name"):
            attrs.append(attribute('data-pdf-field', a['name']))
            if kind in ("checkbox", "radio") and a.get("export"):
                attrs.append(attribute('data-pdf-value', a['export']))
        name = a.get("aria") or ("" if node.text else self._field_name(node))
        if self._prefers_caption(node):
            name = ""   # the <label> names it; the English tooltip stays as its title
        if name:
            attrs.append(attribute('aria-label', name))
        if a.get("label") == "assist":
            attrs.append('data-label-source="assist"')   # an AI answer, not a rule's
        if a.get("detected"):
            attrs.append('data-field-source="scan"')   # found on a scanned page, not in the PDF
        tip = a.get("tooltip")
        if tip and tip != name:
            attrs.append(attribute('title', tip))
        if a.get("required"):
            attrs.append("required")
        if a.get("readonly"):
            attrs.append("readonly" if kind == "text" else "disabled")
        width = a.get("width")
        size = f" {attribute('style', '--w:', f'{width:g}', 'pt')}" if width and kind in ("text", "combo", "list") else ""
        joined = " ".join(attrs)
        if kind in ("combo", "list"):
            chosen = set(a.get("selected") or [])
            options = "".join(
                f"<option {attribute('value', o.strip())}{(' selected' if i in chosen else '')}>{escape(o.strip())}</option>" for i, o in enumerate(a.get("options") or []))
            multiple = " multiple" if kind == "list" else ""
            control = f"<select {joined}{multiple}{size}>{options}</select>"
        elif kind in ("checkbox", "radio"):
            name = a.get("group") or fid
            value = escape(a.get("export") or "on")
            checked = " checked" if a.get("checked") else ""
            control = (f"<input {attribute('type', kind)} {attribute('name', name)} {attribute('value', value)} {joined}{checked}>")
        elif a.get("multiline") and not a.get("password"):
            rows = max(2, round(a.get("height", 0) / 12))
            control = (f"<textarea {joined}{size} {attribute('rows', rows)}>{escape(a.get('value', ''))}</textarea>")
        else:
            maxlen = f" {attribute('maxlength', int(a['maxlen']))}" if a.get("maxlen") else ""
            if a.get("password"):  # the stored value is never published, so no value attribute
                control = f'<input type="password" {joined}{maxlen}{size} autocomplete="off">'
            else:
                control = (f"""<input type="text" {joined}{maxlen}{size} autocomplete="off" {attribute('value', a.get('value', ''))}>""")
        label = (f"<label {attribute('for', fid)}{self._lang_dir(node.text or '', node.page)}>{escape(node.text)}</label>" if node.text else "")
        check = kind in ("checkbox", "radio")
        css = "field field-check" if check else "field"
        return f"<div {attribute('class', css)}>{(control + label if check else label + control)}</div>"

    def _group(self, node: Node) -> str:
        """Related controls under a question: a fieldset whose legend is the question (hidden
        from sight when the question is printed elsewhere and only names the group)."""
        legend = (f"<legend>{escape(node.text)}</legend>" if node.text else
                  f'<legend class="sr-only">{escape(node.attrs.get("aria", ""))}</legend>')
        kids = "".join(self.render(c) for c in node.children)
        return f'<fieldset class="fields" {node_attrs(node)}>{legend}{kids}</fieldset>'

    def _box(self, node: Node) -> str:
        """A ruled box of text (analyze.boxes): its blocks in one framed group, named by its
        first line as printed."""
        name = node.attrs.get("name")
        label = f" {attribute('aria-label', name)}" if name else ""
        kids = self._cell_fields(node.children)
        return f'<section class="ruled-box" role="group"{label} {node_attrs(node)}>{kids}</section>'

    def _figure(self, node: Node) -> str:
        """A figure shown as its role in the model says (model.figure_role, #169): a
        picture at the size it is printed, a logo or an icon as a compact chip with its
        description, and decorative art out of sight. Its role is in `data-figure`."""
        caption = next((c for c in node.children if c.role == Role.CAPTION), None)
        resolved = figure_alt(node, self.labels.get(node.page or 0, str(node.page)),
                              self.headings.get(node.id))
        alt, role = resolved.text, resolved.role
        img = ""
        if node.id in self.figures:
            name, w, h = self.figures[node.id]
            by = ' data-alt-by="reviewer"' if resolved.source == "reviewer" else ""
            # The printed width, in points, for a picture shown at its own size.
            size = (f" {attribute('style', '--w:', f'{node.bbox[2] - node.bbox[0]:g}', 'pt')}"
                    if role == "content" and node.bbox and node.bbox[2] > node.bbox[0] else "")
            img = (f'<img {attribute("src", "figures/", name, self.version_query)} '
                   f'{attribute("alt", alt)} {attribute("width", w)} '
                   f'{attribute("height", h)}{size}{by} loading="lazy" decoding="async">')
            if role in ("logo", "icon") and alt and resolved.source in DESCRIBED and not caption:
                # Its description beside the mark, for sighted readers; a screen reader has
                # it once, from the alt. Not page text, so Find skips it. A captioned mark has
                # its caption instead (its alt is then only the kind, render.alt rule 5).
                img += f'<span class="figure-chip-label" aria-hidden="true" data-generated>{escape(alt)}</span>'
        elif alt:
            # No image file (the crop failed): the alt the <img> would carry, as a labelled
            # placeholder, so the figure is not silent.
            # An alt reflow wrote itself (the fallback, its note, the kind) is not page text.
            own = "" if resolved.source in ("author", "reviewer") else " data-generated"
            # A figure with no description says only that its image is missing: the fallback
            # alt ("Picture on page 4; no description yet") is for a screen reader, not the flow.
            shown = ('<span class="figure-alt-label" data-generated>Image not available</span>'
                     if resolved.source == "fallback" else
                     f'<span class="figure-alt-label" data-generated>Image not available: </span>'
                     f'<span{own}>{escape(alt)}</span>')
            img = f'<p class="figure-alt" role="img" {attribute("aria-label", alt)}>{shown}</p>'
        cap = f"<figcaption>{inline(caption)}</figcaption>" if caption else ""
        unread = ""
        if node.attrs.get("unread"):
            # Writing no text transcribes (#84): reflow's note, which Find skips; never OCR's guess.
            unread = f""" class="unread" {attribute('data-kind', node.attrs.get('kind'))}"""
            img += UNREAD_NOTE
        desc = node.attrs.get("description")
        # A model's description is not page text: Find skips it (data-generated).
        generated = " data-generated" if resolved.source == "ai-draft" else ""
        details = (f"<details{generated}><summary>Image description</summary><p>{escape(desc)}</p></details>"
                   if desc and not node.attrs.get("decorative") else "")
        # A chart's labels and figures, folded into the picture: still text for every reader.
        labels = [c for c in node.children if c.attrs.get("figure_label")]
        if labels:
            items = "".join(f"<li>{inline(c)}</li>" for c in labels)
            details += f"<details><summary>Text in the figure</summary><ul>{items}</ul></details>"
        hidden = " hidden" if out_of_sight(node) else ""
        return (f"<figure {attribute('id', anchor(node))}{unread} {attribute('data-figure', role)}"
                f"{hidden} {node_attrs(node)}>{img}{cap}{details}</figure>")


# Where an alt describes the picture, so a chip may show it: not reflow's fallback or the kind.
DESCRIBED = ("author", "reviewer", "ai-draft")


def out_of_sight(node: Node) -> bool:
    """Whether a figure is left out of the reading flow (`hidden`): decorative art with no words
    of the page in it, no caption and no labels. It keeps its node, so it still traces to its box
    and the inspector lists it. Decorative art with a caption shows, for the caption's sake."""
    return (node.role == Role.FIGURE and figure_role(node) == "decorative"
            and not node.attrs.get("unread")
            and not any(c.role == Role.CAPTION or c.attrs.get("figure_label") for c in node.children))


UNREAD_NOTE = '<p class="unread-note" data-generated>Not transcribed: check the original page.</p>'


def is_ocr(node: Node) -> bool:
    """Whether OCR read the node's text (text_evidence.flag_ocr_marks writes `attrs["ocr"]` on
    every OCR-origin node, whatever its engine)."""
    return "ocr" in node.attrs or node.source == Source.OCR


def node_attrs(node: Node) -> str:
    """The attributes that trace a block to its node: `data-node`, and `data-source="ocr"` when
    OCR read it, which the React viewer keeps (it reads the page's inner HTML)."""
    source = ' data-source="ocr"' if is_ocr(node) else ""
    return f"{attribute('data-node', node.id)}{source}"


FORM_NOTE = ('<p class="form-note" role="note">This document has fillable fields. They are '
             'here for reading and typing along: what you type stays in your '
             'browser and is not sent anywhere. You can download or print it from the '
             'contents.</p>')

SCAN_FORM_NOTE = ('<p class="form-note" role="note">The fields in this document were found by '
                  'reading the scanned page, so some may be missing or in the wrong place. '
                  'Typing is for reading along: what you type stays in your browser and is not '
                  'sent anywhere. You can download or print the transcript with what you typed '
                  'from the contents.</p>')


def ocr_note(page: PageInfo, has_ocr_text: bool) -> str:
    """The note that says OCR read the page (#83), or "": for a page reflow OCR'd, how many
    words it left out; for OCR text the PDF brought with it, that nobody checked it. Marked
    `data-generated`: the reader's Find skips text reflow wrote itself."""
    facts = {f.code: f for f in page.facts}
    if "ocr-page" in facts:
        part = (facts["ocr-page"].data or {}).get("reason") == "textless-band"
        text = "Part of the text on this page was read by OCR." if part else \
            "Text on this page was read by OCR."
        if omitted := facts.get("ocr-words-omitted"):
            n = int(omitted.data.get("count", 0))
            text += (f" {n} words it could not read are not shown; see the original page." if n != 1
                     else " 1 word it could not read is not shown; see the original page.")
    elif has_ocr_text:
        text = "Text on this page comes from an OCR layer in the PDF and was not checked."
    else:
        return ""
    return f'<p class="ocr-note" role="note" data-generated>{escape(text)}</p>'


REVIEW_NOTE_WORDS = 5   # words a page note names before it counts the rest


def review_note(items: list[Node | Slice]) -> str:
    """The note that says a reviewer corrected words on the page (docs/review-decisions.md), or
    "": what OCR read and what the page shows, at most REVIEW_NOTE_WORDS words and then a count.
    Marked `data-generated`: the reader's Find skips it; the corrected word itself is page text."""
    fixes = [(m.alt, m.text) for item in leaves(items) for n in item.walk() for m in n.marks
             if m.kind == "fix"]
    if not fixes:
        return ""

    def listed(words: list[str]) -> str:
        shown = ", ".join(f"‘{w}’" for w in words[:REVIEW_NOTE_WORDS])
        more = len(words) - REVIEW_NOTE_WORDS
        return f"{shown} and {more} more" if more > 0 else shown

    n = len(fixes)
    text = (f"A reviewer corrected {n} word{'s' if n != 1 else ''} on this page. "
            f"OCR read {listed([w for w, _ in fixes])}; "
            f"the page shows {listed([w for _, w in fixes])}.")
    return f'<p class="review-note" role="note" data-generated>{escape(text)}</p>'


@dataclass
class Slice:
    """The part of a SECTION that falls on one page."""
    section: Node
    items: list[Node | Slice]


def split_by_page(children: list[Node], out: dict[int, list[Node | Slice]]) -> None:
    """Distribute reading-order nodes over pages, keeping each SECTION as a Slice on every
    page it touches. Artifacts are dropped; nodes on pages outside `out` are dropped."""
    for node in children:
        if node.role == Role.SECTION:
            heading_of(node)  # Validate even sections whose children have no page.
            inner: dict[int, list[Node | Slice]] = {number: [] for number in out}
            split_by_page(node.children, inner)
            for number, items in inner.items():
                if items:
                    out[number].append(Slice(node, items))
        elif node.role != Role.ARTIFACT and node.page in out:
            out[node.page].append(node)


def leaves(items: list[Node | Slice]) -> Iterator[Node]:
    for item in items:
        if isinstance(item, Slice):
            yield from leaves(item.items)
        else:
            yield item


def _items_html(items: list[Node | Slice], r: NodeRenderer) -> str:
    def one(item: Node | Slice) -> str:
        if isinstance(item, Slice):
            heading = item.items[0] if item.items[0] is heading_of(item.section) else None
            return r.section(heading, _items_html(item.items, r))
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
        note = SCAN_FORM_NOTE if any(n.attrs.get("detected") for n in fields) else FORM_NOTE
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
                                        if n.role in HEADINGS and n.role != Role.H1), None)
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


def drop_repeats(entries: list[dict]) -> list[dict]:
    """`entries` without an entry that only repeats the one before it: the same text (case and
    spacing aside) at the same or a deeper level (an entity name printed at the top of two
    pages, a name and its title set as two headings). The heading stays in the transcript. The
    children of a dropped entry nest under the one before it."""
    kept: list[dict] = []
    merged: dict[str, str] = {}  # a dropped entry's id -> the entry it repeats

    def norm(entry: dict) -> str:
        return " ".join(entry["text"].casefold().split())

    for entry in entries:
        last = kept[-1] if kept else None
        if last and entry["level"] >= last["level"] and norm(entry) == norm(last):
            merged[entry["id"]] = merged.get(last["id"], last["id"])
            continue
        kept.append(entry)
    return [{**e, "parent": merged.get(e["parent"], e["parent"])} if e["parent"] in merged else e
            for e in kept]


# A heading the bookmarks leave out is listed under the bookmark before it at most this many
# levels deeper (outline_levels).
OUTLINE_NEST_DEPTH = 2


def outline_levels(heads: list[Node]) -> dict[int, int]:
    """The contents level of each heading listed when the bookmarks are the contents, by id().
    A bookmarked heading takes its bookmark's depth, the top depth at level 2; a lone first
    bookmark that holds all the others is the document's title, and its depth does not count.
    A heading the bookmarks leave out is listed when it falls under a bookmark with no
    bookmarks under it (one per chapter, #157), up to the next bookmark: as many levels under
    that bookmark as it is under the bookmarked heading, to OUTLINE_NEST_DEPTH, or beside the
    bookmark when it is at the bookmarked heading's level or above."""
    marks = [n.attrs.get("outline") for n in heads]
    depths = [m["level"] for m in marks if m]
    top = min(depths, default=1)
    if len(depths) > 1 and depths[0] == top and depths.count(top) == 1:
        top = min(depths[1:])  # the title's bookmark, over the chapters
    following: list[int | None] = [None] * len(heads)  # the depth of the next bookmark
    nxt = None
    for i in range(len(heads) - 1, -1, -1):
        following[i] = nxt
        if marks[i]:
            nxt = marks[i]["level"]
    levels: dict[int, int] = {}
    leaf: tuple[int, int] | None = None  # (contents level, heading level) of the open leaf bookmark
    for i, (n, mark) in enumerate(zip(heads, marks)):
        if mark:
            level = min(max(mark["level"] - top + 2, 2), 6)
            levels[id(n)] = level
            ends = following[i] is None or following[i] <= mark["level"]
            leaf = (level, HEADINGS[n.role]) if ends else None
        elif leaf is not None:
            depth = HEADINGS[n.role] - leaf[1]
            if depth <= OUTLINE_NEST_DEPTH:
                levels[id(n)] = min(leaf[0] + max(depth, 0), 6)
    return levels


def cell_headings(node: Node) -> list[Node]:
    """The headings in a table's cells: the section bars of a form table (#163)."""
    if node.role != Role.TABLE:
        return []
    return [h for tr in node.children if tr.role == Role.TR for cell in tr.children
            for h in cell.children if h.role in HEADINGS]


def toc_entries(doc: Document, chunks: list[Chunk]) -> list[dict]:
    """The contents: the headings, or, when the PDF's bookmarks name them (root attrs
    "toc" == "bookmarks", set by analyze.evidence.outline_toc), the bookmarked headings
    as the page prints them, nested as the bookmarks nest (their top level is level 2,
    under the title), with the headings under a bookmark that has none under it
    (outline_levels)."""
    chunk_of = {p: c for c in chunks for p in c.pages}
    outline = doc.root.attrs.get("toc") == "bookmarks"
    entries: list[dict] = []
    by_level: list[dict] = []  # the open entries by level, for headings outside any SECTION

    def listed(n: Node) -> bool:
        return n.role in HEADINGS and n.role != Role.H1 and n.page in chunk_of

    def heads(nodes: list[Node]) -> Iterator[Node]:
        for n in nodes:
            if n.role == Role.SECTION:
                yield heading_of(n)
                yield from heads(n.children[1:])
            else:
                yield n
                yield from cell_headings(n)

    levels = outline_levels([n for n in heads(doc.root.children) if listed(n)]) if outline else {}

    def add(n: Node, parent: str | None, by_section: bool) -> dict | None:
        if not listed(n) or (outline and id(n) not in levels):
            return None
        entry = {"level": levels[id(n)] if outline else HEADINGS[n.role],
                 "text": n.text, "id": anchor(n),
                 "page": n.page, "href": f"{chunk_of[n.page].href}#{anchor(n)}"}
        if not by_section:
            while by_level and by_level[-1]["level"] >= entry["level"]:
                by_level.pop()
            parent = by_level[-1]["id"] if by_level else None
            by_level.append(entry)
        entry["parent"] = parent
        entries.append(entry)
        return entry

    def walk(nodes: list[Node], parent: str | None) -> None:
        for n in nodes:
            if n.role == Role.SECTION:
                # The bookmarks nest by their own levels, not by the sections.
                entry = add(heading_of(n), parent, by_section=not outline)
                walk(n.children[1:], entry["id"] if entry else parent)
            else:
                add(n, None, by_section=False)
                for h in cell_headings(n):
                    add(h, None, by_section=False)

    walk(doc.root.children, None)
    return drop_repeats(entries)


def nest_toc(entries: list[dict]) -> list[dict]:
    """The contents entries as the nested list the <ol> renders: each under its `parent`
    (the entry of the enclosing SECTION's heading), when that one is in `entries`."""
    nested = {e["id"]: {**e, "children": []} for e in entries}
    root: list[dict] = []
    for e in entries:
        parent = nested.get(e["parent"]) if e["parent"] else None
        (parent["children"] if parent else root).append(nested[e["id"]])
    return root


def _lines(node: Node) -> int:
    """Rows of text a block takes: a paragraph that breaks its lines counts each line."""
    lines = node.attrs.get("lines")
    return len(lines) if lines else 1


def page_text_sizes(doc: Document) -> dict[int, list[int]]:
    """Per page: [characters, blocks, lines] of the transcript text, so a front end can
    estimate how tall the page's transcript is before it loads. A block is a paragraph,
    heading, caption, note, figure, list item or table row. Artifacts are not printed,
    so they are not counted."""
    sizes = {p.number: [0, 0, 0] for p in doc.pages}
    # A ruled box counts as the blocks it holds.
    for node in (c for n in doc.flow() for c in (n.children if n.role == Role.BOX else [n])):
        if node.role == Role.ARTIFACT or node.page not in sizes:
            continue
        size = sizes[node.page]
        if node.role == Role.LIST:
            stack = list(node.children)
            while stack:  # items, and the items of any list nested in them
                item = stack.pop()
                if item.role == Role.LIST:
                    stack.extend(item.children)
                    continue
                size[0] += len(item.text or "")
                size[1] += 1
                size[2] += _lines(item)
                stack.extend(c for c in item.children if c.role == Role.LIST)
        elif node.role == Role.TABLE:
            for row in node.children:
                if row.role == Role.TR:
                    size[0] += sum(len(cell.text or "") for cell in row.children)
                    size[1] += 1
                    size[2] += 1
                elif row.role == Role.CAPTION:
                    size[0] += len(row.text or "")
                    size[1] += 1
                    size[2] += 1
        else:
            size[0] += len(node.text or "")
            size[1] += 1
            size[2] += _lines(node)
    return sizes


TEXT_SIZE_BASE = 1.1  # the manifest's "textBase": each size step is a factor of 1.1


def _encode_size(n: int) -> int:
    """`n` as a step on a geometric scale: k = round(log(n + 1) / log(TEXT_SIZE_BASE)).
    Decoded (round(base**k - 1), as the viewer does) it is off by at most half a step, a
    relative error of sqrt(1.1) - 1 = 4.9%, plus up to 0.5 of integer rounding: at most 5.3% for
    counts from 30 up, at most 1 below."""
    return round(math.log(n + 1) / math.log(TEXT_SIZE_BASE))


def _decode_size(k: int) -> int:
    return round(TEXT_SIZE_BASE ** k - 1)


def make_manifest(doc: Document, title: str, lang: str, rtl: bool, chunks: list[Chunk],
                  toc: list[dict], labels: dict[int, str], has_page_images: bool,
                  version: str = "", page_widths: tuple[int, ...] = (PAGE_WIDTH,),
                  inline_chunks: int = 1) -> dict:
    """Compact index of the output for other front ends (e.g. a web app).

    v2 format: uses the most common page size as default and only includes page
    entries for pages that differ. Page→chunk mapping is derived from chunks.
    "text" is one [characters, blocks, lines] triple per page, in page order, each count
    encoded by _encode_size (see page_text_sizes); it is a parallel array rather than page entries, because every page
    has one.
    "inlineChunks" is how many chunks, from the first, index.html already contains.
    "v" is the format number (2) unless `version` is given: the caller passes a digest of
    the published output (reflow.output.stamp_version), which the viewer appends to its
    asset URLs so that a changed conversion is fetched again.
    """
    # Find the most common page size (rounded to 0.1 pt)
    page_dims = [(round(p.width, 1), round(p.height, 1)) for p in doc.pages]
    size_counts = {}
    for size in page_dims:
        size_counts[size] = size_counts.get(size, 0) + 1
    page_size = max(size_counts, key=size_counts.get)

    # Printed numbering usually runs at a fixed offset from the PDF page number
    # (page 310 prints "308"), so labels are stored only where they break that pattern.
    offsets = Counter(int(v) - n for n, v in labels.items() if v.isdigit())
    label_offset = offsets.most_common(1)[0][0] if offsets else 0

    sizes = page_text_sizes(doc)

    # Build sparse pages object: only include entries with overrides
    pages = {}
    for p in doc.pages:
        overrides = {}
        if (round(p.width, 1), round(p.height, 1)) != page_size:
            overrides["w"] = p.width
            overrides["h"] = p.height
        label = labels.get(p.number, str(p.number))
        if label != str(p.number + label_offset):
            overrides["label"] = label
        if overrides:
            pages[str(p.number)] = overrides

    return {
        "v": version or 2,
        "title": title,
        "lang": lang,
        "dir": "rtl" if rtl else "ltr",  # the text direction of the whole document
        "pageCount": len(doc.pages),
        "pageSize": list(page_size),
        "labelOffset": label_offset,
        "images": has_page_images,  # each page's image is pages/NNNN.webp
        # The widths written, ascending. The first is pages/NNNN.webp; each other is
        # pages/NNNN-<width>.webp. Viewers build srcset from them; absent: the first only.
        **({"imageWidths": list(page_widths)} if has_page_images else {}),
        "pages": pages,
        "inlineChunks": inline_chunks,
        "chunks": [{"href": c.href, "first": c.pages[0], "last": c.pages[-1],
                    "heading": c.first_heading} for c in chunks],
        "toc": [{"level": e["level"], "text": e["text"], "href": e["href"], "page": e["page"]}
                for e in toc],
        # Only used to size a page's placeholder before its chunk loads, so the counts are
        # stored as steps of a geometric scale (_encode_size; "textBase" marks it, absent: the
        # plain counts of older manifests): exact numbers cost ~10 KB gzip on a 2,600-page
        # document, and a step is within 4.9% of the count, so a placeholder is never more
        # than ~5% off.
        "textBase": TEXT_SIZE_BASE,
        "text": [[_encode_size(c), _encode_size(b), _encode_size(l)]
                 for c, b, l in (sizes[p.number] for p in doc.pages)],
    }


def render_html(doc: Document, title: str, out_dir: Path, *,
                figures: dict[str, tuple[str, int, int]] | None = None,
                labels: dict[int, str] | None = None, has_page_images: bool = True,
                original_pdf: str | None = "original.pdf", version: str = "",
                page_widths: tuple[int, ...] = (PAGE_WIDTH,)) -> dict:
    """Write the HTML output. Returns what it measured: chunks, headings, index_bytes,
    largest_chunk_bytes (reflow.output.SiteStats). `version` is the digest of the output the
    manifest carries as "v" (see make_manifest)."""
    labels = labels or {}
    page_of_label: dict[str, int] = {}
    for page in doc.pages:
        page_of_label.setdefault(labels.get(page.number, str(page.number)), page.number)
    lang, rtl = document_language(doc)
    ltr_lang = ltr_block_language(doc) if rtl else None
    second_lang = second_block_language(doc, lang, ltr_lang)
    r = NodeRenderer(figures or {}, labels, page_of_label, rtl_document=rtl, ltr_lang=ltr_lang,
                     second_lang=second_lang, doc_lang=lang, version=version,
                     page_langs=({} if rtl else page_languages(doc, lang)),
                     headings=figure_headings(doc))
    chunks = make_chunks(doc, r, has_page_images)
    chunk_of_page = {number: chunk for chunk in chunks for number in chunk.pages}
    inlined = inline_count(chunks)
    toc = toc_entries(doc, chunks)
    inline = [e for e in toc if e["level"] <= TOC_DEPTH]
    if len(inline) > TOC_MAX_INLINE:
        inline = [e for e in toc if e["level"] == 2]
    shown = len(inline) == len(toc)
    inline = drop_repeats(inline)  # entries only the depth cut made adjacent

    env = Environment(loader=PackageLoader("reflow.render", "templates"),
                      autoescape=select_autoescape(["html"]), trim_blocks=True,
                      lstrip_blocks=True)
    env.filters["pages"] = page_count_text
    common = dict(title=title, lang=lang, rtl=rtl, page_count=len(doc.pages),
                  original_pdf=original_pdf, version=version)

    (out_dir / "chunks").mkdir(parents=True, exist_ok=True)
    for i, chunk in enumerate(chunks):
        page = env.get_template("chunk.html").render(
            **common, chunk=chunk, content=Markup(resolve_links(chunk.html, chunk_of_page)),
            prev=chunks[i - 1] if i else None,
            next=chunks[i + 1] if i + 1 < len(chunks) else None)
        (out_dir / chunk.href).write_text(page, encoding="utf-8")

    index = env.get_template("index.html").render(
        **common, chunks=chunks,
        inlined=[Markup(resolve_links(c.html, chunk_of_page)) for c in chunks[:inlined]],
        toc=nest_toc(inline),
        toc_complete=shown)
    (out_dir / "index.html").write_text(index, encoding="utf-8")
    (out_dir / "toc.json").write_text(json.dumps(toc, ensure_ascii=False), encoding="utf-8")
    # The manifest carries the same top-level contents as the inline list; the full
    # contents (every provider in a directory) stays in toc.json.
    manifest = make_manifest(doc, title, lang, rtl, chunks, inline, labels or {}, has_page_images,
                             version, page_widths, inlined)
    manifest["tocComplete"] = shown
    if any(n.role == Role.FIELD and n.attrs.get("name") for n in doc.root.walk()):
        manifest["fillable"] = True  # the original PDF has named AcroForm fields to fill
    if ltr_lang:
        manifest["ltrLang"] = ltr_lang  # the language of the left-to-right blocks
    if (ledger := (doc.meta.get("decisions") or {}).get("ledger")) is not None:
        # a reviewer's decisions were read (analyze.decisions): how many changed this document
        manifest["reviewed"] = {
            "corrections": sum(e["kind"] == "correct" for e in ledger["applied"]),
            "alts": sum(e["kind"] == "alt" for e in ledger["applied"]),
            "dismissed": len(ledger["dismissed"]), "orphaned": len(ledger["orphaned"])}
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    assets = out_dir / "assets"
    assets.mkdir(exist_ok=True)
    viewer = resources.files("reflow.viewer")
    # One stylesheet: the transcript's rules, shared with the web viewer, then the page's own.
    (assets / "viewer.css").write_text(
        (viewer / "transcript.css").read_text(encoding="utf-8") + "\n"
        + (viewer / "viewer.css").read_text(encoding="utf-8"), encoding="utf-8")
    with resources.as_file(viewer / "viewer.js") as src:
        shutil.copyfile(src, assets / "viewer.js")

    return {"chunks": len(chunks), "index_bytes": len(index.encode()),
            "largest_chunk_bytes": max(len(c.html.encode()) for c in chunks),
            "headings": len(toc)}
