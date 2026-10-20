"""Heuristic layout analysis for born-digital pages: lines → content nodes.

Stages: artifacts (running headers/footers, page numbers) → columns and reading order →
blocks → headings / list items / paragraphs → figures. Every node gets a confidence so
later stages (and people) know what to double-check.
"""

from __future__ import annotations

import math
import re
import unicodedata
from bisect import bisect_right
from collections import Counter
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass, field, replace
from statistics import median

from reflow.analyze.forms import FormPlan, place_flow, plan_forms
from reflow.analyze.text_quality import ocr_noise_reason
from reflow.extract import SOFT_HYPHEN, Icon, Line, PageContent
from reflow.extract.tables import (CODE_START, NUMBER, TableData, aligned_tables, chart_grid,
                                   merge_tables, repair_ruled, unheld_lines)
from reflow.leaders import is_contents_entry, parse_contents_entry
from reflow.model import BBox, Node, Role, Source, make_id

# Running headers/footers live in the outer MARGIN fraction of the page height.
MARGIN = 0.1
# A margin line (digits ignored) is running text when it repeats on this share of all pages,
# or on this share of the pages between its first and last appearance (chapter headers).
REPEAT_SHARE = 0.25
CHAPTER_SHARE = 0.5
MIN_REPEATS = 3
# ...and sits at the same height: this share of its appearances lie within POSITION_TOLERANCE
# points of the median top. A section title or table row repeats without that.
POSITION_SHARE = 0.9
POSITION_TOLERANCE = 2.0
# A line this close (in font sizes) to a body line in its column is text of that column, not
# furniture: a column heading, a section banner or a table row sits right against its body.
TIGHT_GAP = 0.5
# A running head or foot is one or two lines; a longer stack of tight margin lines is a table
# header or a list, which is text.
MAX_HEADER_LINES = 2
# A page number follows the page index: another page within PAGE_CHAIN pages prints the same
# offset (printed value - page index).
PAGE_CHAIN = 2
PAGE_TOP_TOLERANCE = 1.0  # × the line's height: a folio sits at the same height from page to page
MAX_DIGIT_SHARE = 0.3  # see _margin_key
PAGE_NUMBER = re.compile(r"^(page\s*)?([0-9]+|[ivxlcdm]+)(\s*(of|/)\s*[0-9]+)?$", re.I)
# "Page 12 of 142 · Fileid …": the folio leads a longer running line.
PAGE_OF_PREFIX = re.compile(r"^page\s+([0-9]+)\s+of\s+[0-9]+\b", re.I)

# Headings: at least this much larger than body text, or bold and short.
HEADING_SCALE = 1.15
TWIN_GAP = 3.0  # see _has_row_twin
HEADING_MAX_CHARS = 200
BOLD_HEADING_MAX_CHARS = 120
# A page reference at the end of a line: "Emergency Fund ....1201", "Tax ..... 3, 10, 15".
PAGE_REFERENCE = re.compile(r"\.{3,}\s*\d[\d,\s–-]*$")
# A page is an index when at least this many of its blocks end in page references, and at least
# this share of them do.
INDEX_PAGE_MIN = 5
INDEX_PAGE_SHARE = 0.25
# Dot leaders: "Office for Civil Rights ........ 339" in an index or a table of contents.
DOT_LEADER = re.compile(r"\.{4,}|(\.\s){4,}")
# A stray dash that an OCR text layer puts before a title's second line: "- CURVE OF A ...".
TITLE_DASH = re.compile(r"^\s*-\s+")
# An index entry that ends in page numbers without leaders: "Losses 23", "Tax 3, 10, 15".
INDEX_REFERENCE = re.compile(r"\s\d[\d,\s–-]*$")
# An index entry line: words, then page numbers, with no brackets (a phone number is not one).
ENTRY_REFERENCE = re.compile(r"^[A-Za-z][^()]*\s\d[\d,\s–-]*$")
# A sentence's modal verb in lower case: "Employers can register to use" is not a title.
MODALS = frozenset({"can", "could", "may", "might", "must", "should", "will", "would", "shall"})
TERMINAL = (".", ":", ";", "?", "!", ",")
# A lone roman numeral: a folio ("i") or a list letter, never a heading.
ROMAN_ONLY = re.compile(r"^(?=[ivxlcdm])m{0,4}(cm|cd|d?c{0,3})(xc|xl|l?x{0,3})(ix|iv|v?i{0,3})[.)]?$",
                        re.I)

# Symbol and Wingdings draw bullets from the Private Use Area: the page shows a bullet, but the
# text layer holds U+F0xx, which Unicode leaves undefined. Each code point maps to the bullet it
# shows. F0B7 and F0D8 are confirmed on NASA p47. The others are from the Symbol and Wingdings
# charts and are unverified against a sample.
PUA_BULLETS = {
    0xF0B7: "•",  # Symbol bullet
    0xF0A7: "▪",  # Wingdings small square
    0xF0D8: "➢",  # Wingdings arrowhead
    0xF0FC: "✓",  # Wingdings check mark
    0xF06C: "●",  # Wingdings filled circle
    0xF06E: "■",  # Wingdings filled square
    0xF075: "◆",  # Wingdings filled diamond
    0xF0A8: "◦",  # outline bullet (Symbol/Wingdings)
    0xF076: "❖",  # Wingdings diamond with plus
    0xF0D7: "➔",  # Wingdings heavy arrow
    0xF0E0: "⇨",  # Wingdings arrow
    0xF0F0: "⇨",  # Wingdings arrow
    0xF0B2: "▫",  # Wingdings small outline square
}

# Bullets, "1." / "12)", "(1)", "a." / "(a)", "iv." / "(iv)". Parenthesized numbers stop
# at two digits so phone area codes like "(520) 555-0100" aren't list markers. The bullet
# set includes every glyph in PUA_BULLETS.
LIST_MARKER = re.compile(r"^([•◦▪▫●○■□‣⁃➢✓◆❖➔⇨\-–—*·]|[0-9]{1,3}[.)]|\([0-9]{1,2}\)|\(?[a-z][.)]"
                         r"|\(?[ivx]{1,4}[.)])\s+", re.I)
# Two legal labels run together, the outer one opening the inner: "(a)(1) The Judicial", "(A)(i)"
LEGAL_CHAIN = re.compile(r"^(\((?:[a-z]{1,4}|[A-Z]{1,4}|\d{1,2})\))(\((?:[a-z]{1,4}|[A-Z]{1,4}|\d{1,2})\))\s+")
# Repeated context at the top of a page ("CARDIOLOGY (continued)"): not a new section.
CONTINUED = re.compile(r"\(\s*continued\s*\)\s*$", re.I)
BARE_CONTINUED = re.compile(r"^\(\s*continued\s*\)$", re.I)
# Address and contact blocks keep their line breaks. Strong cues: a line ending in a
# state + ZIP, a line that is only a formatted phone number, or a contact label.
STATE_ZIP = re.compile(r"\b[A-Z]{2}\s+\d{5}(-\d{4})?$")
PHONE_LINE = re.compile(r"^(\+?1[-.\s])?(\(\d{3}\)\s?|\d{3}[-.])\d{3}[-.]\d{4}$")
CONTACT_LABEL = re.compile(r"^(website|phone|fax|languages?|e-?mail|hours)\s*:", re.I)
# Prose: most lines run (nearly) the full block width and wrap after a lowercase word.
PROSE_WIDTH = 0.85
PROSE_END = re.compile(r"(^|\s)[a-z]+[.,;:]?$")
# Inside an address block a lone lowercase token after a line ending in "." or "/" is the
# rest of a wrapped web address ("Website: www." + "example." + "com"), and a line that
# ends in a unit word continues on the next ("Bldg 2, Ste" + "203").
URL_TAIL = re.compile(r"(^|\s)\S*([a-z0-9-]{3,}\.|/)$")
URL_REST = re.compile(r"^[a-z0-9][a-z0-9./_-]*$")
UNIT_END = re.compile(r"\b(ste|suite|bldg|building|unit|apt|rm|room|fl|floor|#)\.?$", re.I)
UNIT_REST = re.compile(r"^#?[0-9A-Z][0-9A-Za-z-]*$")
CAPTION = re.compile(r"^(figure|fig\.|chart|exhibit|image|table)\s+[0-9]+[a-z]?\b", re.I)
# A caption sets its label apart: "Table 3. Error rates", "Figure 5: ...". "Table 3 shows
# that ..." is body text that mentions a table. (CAPTION above also finds figure labels.)
CAPTION_BLOCK = re.compile(r"^(figure|fig\.|chart|exhibit|image|table)\s+[A-Z]{0,2}-?[0-9]+"
                           r"(-[0-9]+|-[A-Z])?[a-z]?\s*[.:]", re.I)  # also "Table A-1.", "Table ES-1:", "Figure 4-A."
TABLE_CAPTION = re.compile(r"^table\b", re.I)
# A caption label with its title and no punctuation: "Table D-1 Requirements Verification"
CAPTION_TITLE = re.compile(r"^(figure|fig\.|chart|exhibit|table)\s+[A-Z]{0,2}-?[0-9]+(-[0-9]+|-[A-Z])?\s+[A-Za-z]",
                           re.I)
SECTION_HEADING = re.compile(r"^section\s+\d+\s*[-–—:]\s+\S", re.I)


def is_section_heading(text: str | None) -> bool:
    return bool(SECTION_HEADING.match((text or "").strip()))

# Images smaller than this share of the page are decorations (bullets, rules, logos).
MIN_FIGURE_AREA = 0.01
# A cluster of vector drawing operations is a figure (chart, diagram) when it has at
# least this many paths, covers MIN_DRAWING_AREA of the page, and text covers less than
# MAX_DRAWING_TEXT of its area. Ruled tables are full of text, so they don't qualify.
MIN_DRAWING_PATHS = 8
MIN_DRAWING_AREA = 0.01
MAX_DRAWING_TEXT = 0.3
# Solid shapes with no outlines (banners, backdrops, bars) with this many lines of words on
# them are text on a background, not a picture: the lines stay text. Diagrams and charts have
# strokes (box outlines, arrows, axes) and are never fill-only.
BACKDROP_WORD_LINES = 2
# Short lines (labels) this close to a vector figure belong to it.
LABEL_DISTANCE = 12.0
LABEL_MAX_CHARS = 20
# A shape with this many prose-length lines (≥ PROSE_CHARS) inside is a backdrop behind
# text (shaded boxes, header bars, side tabs), not a figure.
PROSE_LINES = 3
PROSE_CHARS = 20
# A caption this close above or below a figure (and overlapping it horizontally) is its.
CAPTION_DISTANCE = 40.0

# Confidence values for heuristic decisions.
CONF_SIZE_HEADING = 0.8
CONF_BOLD_HEADING = 0.6
CONF_PARAGRAPH = 0.9
CONF_COLUMNS = 0.7  # reading order on multi-column pages
CONF_FIGURE_NO_ALT = 0.2
CONF_TABLE = 0.6  # structure from ruling lines; header row is a guess
CONF_ALIGNED_TABLE = 0.5  # structure from text alignment alone: a guess at every column


BULLET_GLYPHS = "•◦▪▫●○■□‣⁃➢✓◆❖➔⇨"  # unambiguous bullets: a list on their own
# A callout's label on its own line ("TIP", "CAUTION:"): it names the note that follows
CALLOUT_LABEL = re.compile(r"^(TIP|CAUTION|NOTE|WARNING|IMPORTANT)\s*:?$")
# A wrapped line of a list item sits right of its marker by this many font sizes or more
# (the hanging indent). A line at or left of the marker, with no marker, ends the item.
HANGING_MIN = 0.5
# A line belongs to a list item when it sits at the item's text x (the x of the first character
# after the marker), within this share of the font size. Right of the marker is not enough: a
# paragraph's first line can be indented just past the marker, and its later lines fall back.
ALIGN_TOL = 0.3
MIN_WRAPS = 2  # wrapped lines that must agree on an item text offset at one marker x
# A sentence that ends this many font sizes short of its column's right edge ends its paragraph
PARAGRAPH_GAP = 5.0
# An item indented at least this many font sizes past its parent is nested under it
NEST_INDENT = 0.5
ROMAN_VALUES = {"i": 1, "v": 5, "x": 10}


@dataclass(frozen=True)
class Marker:
    """A list-marker-looking start of a line. `value` orders numbers and letters, so that
    1./2./3. or a./b./c. in consecutive blocks make a run."""
    kind: str  # "bullet", "dash", "num", "alpha" or "roman"
    text: str  # as printed: "3.", "(b)", "•"
    value: int = 0
    initial: bool = False  # a single letter then a capitalized word: "R. M. Hazen"
    inner: "Marker | None" = None  # the second label of a chain: "(a)(1)" is (a) with inner (1)


def _ends_hyphenated(text: str) -> bool:
    """A line that ends in a hyphen after a letter or digit: "ResNet-", "de-". Extraction
    turns a line-end hyphen into a soft hyphen, so both spellings count."""
    t = text.rstrip()
    return len(t) >= 2 and t[-1] in "-" + SOFT_HYPHEN and t[-2].isalnum()


def _roman(s: str) -> int:
    vals = [ROMAN_VALUES[c] for c in s]
    return sum(-v if i + 1 < len(vals) and v < vals[i + 1] else v for i, v in enumerate(vals))


def marker_of(text: str, prev: str = "") -> Marker | None:
    """The list marker that starts `text`, or None. `prev` is the text of the line before it:
    a number that finishes a hyphenated word ("ResNet-" / "34. Right") is not a marker."""
    t = text.strip()
    if prev and _ends_hyphenated(prev):
        return None
    chain = LEGAL_CHAIN.match(t + " ")
    if chain:
        outer = marker_of(chain[1] + " ")
        inner = marker_of(chain[2] + " ")
        if outer is not None and inner is not None and outer.kind in ("alpha", "num", "roman"):
            if inner.kind == "alpha" and inner.text.strip("()").lower() in ROMAN_VALUES:
                inner = Marker("roman", inner.text, _roman(inner.text.strip("()").lower()))
            return replace(outer, text=chain[1] + chain[2], inner=inner)
    m = LIST_MARKER.match(t + " ")
    if not m:
        return None
    token = m[1]
    if token in BULLET_GLYPHS:
        return Marker("bullet", token)
    if token in "-–—*·":
        return Marker("dash", token)
    core = token.strip("().")
    if core.isdigit():
        return Marker("num", token, int(core))
    letters = core.lower()
    # "R. M. Hazen" is an initial; "(A) In General" is a legal label, never an initial.
    initial = not token.startswith("(") and bool(re.match(r"\s+[A-Z]", t[len(token):]))
    if len(letters) == 1:
        return Marker("alpha", token, ord(letters) - ord("a") + 1, initial)
    return Marker("roman", token, _roman(letters))


def _follows(prev: Marker, cur: Marker) -> bool:
    """Whether `cur` continues the sequence `prev` started: 2. after 1., b. after a. A chained
    label "(a)(1)" opens both its levels, so "(2)" follows it too."""
    if prev.inner is not None and cur.inner is None and _follows(prev.inner, cur):
        return True
    if cur.inner is not None:
        cur = replace(cur, inner=None)
    if prev.kind != cur.kind:
        return False
    if cur.kind in ("bullet", "dash"):
        return prev.text == cur.text
    return cur.value == prev.value + 1


@dataclass
class Block:
    lines: list[Line] = field(default_factory=list)
    why: str | None = None  # why this block starts where it does (see break_reason)
    marker: Marker | None = None  # the list-marker-looking start of the block, if any
    item: bool = False  # a list item: its marker has list context (see _list_items)
    entry: bool = False  # a wrapped index entry and its page number (see join_wrapped_headings)
    label: str | None = None  # a worksheet line number: lines[0] is the number (see worksheet_rows)
    row: bool = False  # a lettered worksheet row, kept whole as a paragraph (see worksheet_rows)

    @property
    def first(self) -> Line: return self.lines[0]
    @property
    def bbox(self) -> BBox:
        return (min(l.x0 for l in self.lines), min(l.top for l in self.lines),
                max(l.x1 for l in self.lines), max(l.bottom for l in self.lines))
    @property
    def size(self) -> float: return Counter(l.size for l in self.lines).most_common(1)[0][0]
    @property
    def bold(self) -> bool: return all(l.bold for l in self.lines)
    @property
    def text(self) -> str:
        lines = self.lines
        if self.label is not None and self.label.isdigit():
            lines = lines[1:]  # the number is not text
        elif self.label is not None:
            first = replace(lines[0], text=lines[0].text.strip()[len(self.label) + 1:])
            lines = [first, *lines[1:]]  # the sub-item's letter is not text
        return join_lines(_logical_rows(lines))


def _rtl(text: str) -> bool:
    """Whether most strong directional characters read right to left."""
    counts = Counter(unicodedata.bidirectional(ch) for ch in text) if not text.isascii() else {}
    return counts.get("R", 0) + counts.get("AL", 0) > counts.get("L", 0)


def _logical_rows(lines: Sequence[Line]) -> list[str]:
    """Rows top to bottom, with RTL fragments on each row reading right to left."""
    extraction_order = {id(line): i for i, line in enumerate(lines)}
    rows: list[list[Line]] = []
    for line in sorted(lines, key=lambda l: l.top):
        if rows and abs(line.top - rows[-1][0].top) <= 0.25 * min(line.size, rows[-1][0].size):
            rows[-1].append(line)
        else:
            rows.append([line])
    texts = []
    for row in rows:
        if not _rtl(" ".join(line.text for line in row)):
            texts.extend(line.text for line in sorted(row, key=lambda line: extraction_order[id(line)]))
            continue
        text = ""
        prev = None
        for line in sorted(row, key=lambda l: -l.x1):
            fragment = line.text.strip()
            orphan_mark = bool(fragment and unicodedata.combining(fragment[0]))
            # A leading combining mark has no base in this extracted fragment.
            while fragment and unicodedata.combining(fragment[0]):
                fragment = fragment[1:]
            continuation = orphan_mark and prev is not None and line.x0 < prev.x0 < line.x1
            separator = " " if prev is not None and not continuation else ""
            text += separator + fragment
            prev = line
        texts.append(text)
    return texts


def join_wrapped(prev: str, nxt: str) -> str:
    """Join two text fragments, handling wrapped URLs/emails without inserting spaces.

    When `prev`'s last token looks URL-like (starts with http(s)://|www. or contains @)
    and ends with special characters (. / - _), and `nxt` starts with a domain-like token,
    join without a space. RTL text keeps a space after a hyphen.
    Otherwise join with a space.
    """
    if not prev or not nxt:
        return f"{prev}{nxt}" if not prev or not nxt else f"{prev} {nxt}"

    if prev.endswith(("-", SOFT_HYPHEN)) and (_rtl(prev) or _rtl(nxt)):
        return f"{prev} {nxt}"

    # Don't join if nxt starts with uppercase letter (likely a new sentence)
    if nxt and nxt[0].isupper():
        return f"{prev} {nxt}"

    # Split tokens
    prev_tokens = prev.split()
    nxt_tokens = nxt.split()
    if not prev_tokens or not nxt_tokens:
        return f"{prev} {nxt}"

    prev_last = prev_tokens[-1]
    nxt_first = nxt_tokens[0]

    # Check if prev_last looks URL-like
    is_url_like = (
        re.match(r'(https?://|www\.)\S*', prev_last) is not None or
        '@' in prev_last
    )

    if not is_url_like:
        return f"{prev} {nxt}"

    # Check if prev_last ends with URL-relevant characters
    ends_with_relevant = prev_last and prev_last[-1] in './-_'
    if not ends_with_relevant:
        return f"{prev} {nxt}"

    # Check if nxt_first looks like a domain continuation
    # Match: lowercase/digits/hyphen, optionally followed by / or .
    if re.match(r'^[a-z0-9-]+(\.com|\.org|\.gov|\.net|\.edu|/|$)', nxt_first, re.IGNORECASE):
        # More strict: must be mostly lowercase letters/digits/hyphens
        if re.match(r'^[a-z0-9][a-z0-9.-]*[a-z0-9]$|^[a-z0-9]$', nxt_first, re.IGNORECASE):
            return f"{prev}{nxt}"
        # Or a path-like start (e.g., "path/to/resource")
        if nxt_first[0].isalpha() and '/' in nxt:
            return f"{prev}{nxt}"

    # Check for common TLDs or domain-like patterns
    tld_pattern = r'^([a-z0-9-]+\.[a-z]{2,}|[a-z0-9-]+(?:/|$)|com|org|gov|net|edu|info|biz)'
    if re.match(tld_pattern, nxt_first, re.IGNORECASE):
        return f"{prev}{nxt}"

    return f"{prev} {nxt}"


def join_lines(texts: list[str]) -> str:
    """Join lines into running text, rejoining words split at a line end.

    A hyphen at a line end (extraction marks it as a soft hyphen) is a word break when the
    next line goes on in lowercase: "de-" + "pendent" is "dependent". Otherwise it is part
    of the word and stays: "ResNet-" + "34." is "ResNet-34.", "well-" + "Known" is
    "well-Known". RTL lines keep their word boundaries. Wrapped URLs and emails go
    through join_wrapped.
    """
    out = ""
    for t in texts:
        t = t.strip()
        if not t:
            continue
        if out and _ends_hyphenated(out) and not (_rtl(out) or _rtl(t)):
            stem = out.rstrip()[:-1]
            if _is_url_like(out.split()[-1]):
                # A wrapped URL keeps its hyphen: a URL is not hyphenated by typesetting
                out = join_wrapped(f"{stem}-", t)
            elif t[0].islower():
                out = stem + t  # the hyphen only broke the word
            elif t[0].isalnum():
                out = f"{stem}-{t}"  # a compound that wrapped at its hyphen
            else:
                out = f"{stem}- {t}"
        else:
            # Normal case: use join_wrapped for intelligent spacing
            out = join_wrapped(out, t) if out else t
    return out.replace(SOFT_HYPHEN, "")


def _is_url_like(token: str) -> bool:
    return bool(re.match(r"(https?://|www\.)", token, re.I)) or "@" in token


def visual_lines(texts: list[str]) -> list[str]:
    """Lines of an address block as printed, except that a line wrapped mid-token (a URL
    that join_wrapped or URL_REST rejoins, a word split by a soft hyphen) is rejoined with
    the next one, and a suite number wrapped after "Ste" or a value wrapped after its label
    ("Website:") goes back on its line."""
    out: list[str] = []
    for t in (t.strip() for t in texts):
        if not t:
            continue
        prev = out[-1] if out else ""
        if prev.endswith(SOFT_HYPHEN) and not (_rtl(prev) or _rtl(t)):
            out[-1] = prev[:-len(SOFT_HYPHEN)] + t
        elif prev and (join_wrapped(prev, t) == prev + t
                       or (URL_TAIL.search(prev) and URL_REST.match(t))):
            out[-1] = prev + t
        elif prev and ((UNIT_END.search(prev) and UNIT_REST.match(t))
                       or ((m := CONTACT_LABEL.match(prev)) and m.end() == len(prev))):
            out[-1] = f"{prev} {t}"
        else:
            out.append(t)
    return [t.replace(SOFT_HYPHEN, "") for t in out]


def address_lines(block: Block) -> list[str] | None:
    """The visual lines of an address or contact block, or None for anything else.

    Conservative: two or more lines with a strong cue (state + ZIP, a phone-only line, a
    "Website:"-style label), and not shaped like wrapped prose."""
    if len(block.lines) < 2:
        return None
    texts = [l.text.replace(SOFT_HYPHEN, "").strip() for l in block.lines]
    if not any(STATE_ZIP.search(t) or PHONE_LINE.match(t) or CONTACT_LABEL.match(t)
               for t in texts):
        return None
    x0, _, x1, _ = block.bbox
    width = max(x1 - x0, 1.0)
    # The last line of a paragraph is short, and a "Website: www.example.com" line can be
    # the widest one; judge the shape on the other lines.
    shape = list(zip(block.lines, texts))[:-1]
    prose = sum(1 for l, t in shape if (l.x1 - l.x0) >= PROSE_WIDTH * width
                and PROSE_END.search(t) and not CONTACT_LABEL.match(t))
    if 2 * prose >= len(shape):
        return None
    lines = visual_lines([l.text for l in block.lines])
    return lines if len(lines) >= 2 else None


# --- artifacts -------------------------------------------------------------------------

def _margin_key(line: Line, page_height: float) -> str | None:
    """Key for comparing margin lines across pages. Digits are ignored only in mostly
    alphabetic lines ("Page 12 of 142 · Fileid ..."); otherwise every address of the same
    shape ("4150 N 108th Ave, Ste 142") at the top of a column would look like one
    running header."""
    if line.top > page_height * MARGIN and line.bottom < page_height * (1 - MARGIN):
        return None
    text = " ".join(line.text.lower().split())
    digits = sum(c.isdigit() for c in text)
    letters = sum(c.isalpha() for c in text)
    if digits <= MAX_DIGIT_SHARE * (digits + letters):
        text = re.sub(r"\d+", "#", text)
    return text


def _rotated_key(text: str) -> str:
    """Key for comparing rotated lines across pages: lower case, digits ignored ("Page 3" and
    "Page 4" are one stamp)."""
    return re.sub(r"\d+", "#", " ".join(text.lower().split()))


def find_artifacts(pages: list[PageContent], body: float | None = None) -> set[int]:
    """ids of Line objects that are running headers/footers, page numbers or rotated."""
    return set(artifact_reasons(pages, body))


def _numeral(text: str) -> int:
    """The value of a printed page number: "12", or a roman numeral (PAGE_NUMBER lets only
    the letters i, v, x, l, c, d, m through)."""
    if text.isdigit():
        return int(text)
    values = {"i": 1, "v": 5, "x": 10, "l": 50, "c": 100, "d": 500, "m": 1000}
    total, prev = 0, 0
    for ch in reversed(text.lower()):
        v = values[ch]
        total += -v if v < prev else v
        prev = max(prev, v)
    return total


def _is_table_text(line: Line) -> bool:
    """Margin text that is a table's, not a running head's: a figure (a value, a dash) or a
    row that starts with a row code ("4000 Budget authority, gross"). "Chapter 13 How To…" and
    "REPORT NO. 914 …" are running heads."""
    text = " ".join(line.text.split())
    return bool(NUMBER.match(text)) or bool(CODE_START.match(text))


def _shares_row(line: Line, page: PageContent, furniture: Collection[int]) -> bool:
    """Whether other text sits on the same row as the line, in any column: body text, or margin
    text that is a table's (see _is_table_text: a value or a row code, as in a table row in the
    bottom band, "4000 Budget authority … 7"). Running headers and footers (`furniture`), other
    margin text (a page's own running head, which varies from page to page), rules, icons and
    rotated stamps don't count."""
    return any(o is not line and o.top < line.bottom and line.top < o.bottom
               and not o.rotated and any(ch.isalnum() for ch in o.text)
               and id(o) not in furniture
               and (_margin_key(o, page.height) is None or _is_table_text(o))
               for o in page.lines)


def _page_number_ids(pages: list[PageContent], furniture: Collection[int] = ()) -> set[int]:
    """ids of the lines that print their own page's number. A page-number-shaped margin line
    alone on its row counts only if its value follows the page index: another page within
    PAGE_CHAIN pages prints the same offset (value - page) at the same height and edge
    distance. A table cell "1" or a stray publication number "501" on one page has no such
    partner. A number on a row with other text (a table row in the margin, "4000 Budget
    authority, gross ... 7") is content, never a folio. `furniture` holds the ids of the
    running headers and footers, which do not count as other text on the row."""
    # (page, offset, edge, line, bare): a folio-shaped margin line alone on its row. bare means
    # the line is nothing but the number, so only a bare one can be dropped as a page number.
    # edge is its distance from the nearer outer side, so facing pages' mirrored folios match.
    found: list[tuple[int, int, float, Line, bool]] = []
    for page in pages:
        for line in page.lines:
            if _margin_key(line, page.height) is None or _shares_row(line, page, furniture):
                continue
            edge = min(line.x0, page.width - line.x1)
            text = line.text.strip()
            if m := PAGE_NUMBER.match(text):
                found.append((page.number, _numeral(m.group(2)) - page.number, edge, line, True))
            elif m := PAGE_OF_PREFIX.match(text):
                found.append((page.number, int(m.group(1)) - page.number, edge, line, False))
    by_offset: dict[int, list[tuple[int, float, Line]]] = {}  # offset → (page, edge, line)
    for number, offset, edge, line, _ in found:
        by_offset.setdefault(offset, []).append((number, edge, line))

    def tracks(number: int, offset: int, edge: float, line: Line) -> bool:
        # The partner sits where the folio sits: same height and same edge distance, to a line.
        tol = PAGE_TOP_TOLERANCE * line.height
        return any(other != number and abs(other - number) <= PAGE_CHAIN
                   and abs(p_line.top - line.top) <= tol and abs(p_edge - edge) <= tol
                   for other, p_edge, p_line in by_offset[offset])

    return {id(line) for number, offset, edge, line, bare in found
            if bare and tracks(number, offset, edge, line)}


def _repeats_across(occurrences: list[tuple[PageContent, Line]], page_count: int) -> bool:
    """Whether a text appears on enough pages to be furniture: REPEAT_SHARE of all pages, or
    CHAPTER_SHARE of the pages from its first to its last appearance. Position is not checked (a
    side tab sits at a different height on each page)."""
    nums = sorted({page.number for page, _ in occurrences})
    span = nums[-1] - nums[0] + 1
    if len(nums) < MIN_REPEATS:
        return False
    return len(nums) >= REPEAT_SHARE * page_count or len(nums) >= CHAPTER_SHARE * span


def _repeats_in_place(occurrences: list[tuple[PageContent, Line]], page_count: int) -> bool:
    """Whether a margin line repeats as page furniture: its text (digits ignored) appears on
    REPEAT_SHARE of all pages or on CHAPTER_SHARE of the pages from its first to its last
    appearance, and in each half of the page (a header and a footer may both repeat) it sits
    at the same height on POSITION_SHARE of its appearances. A count alone is not enough: a
    section title or a table row can repeat many times. A sideways copy (the footer of a
    landscape page, read as displayed) is compared only with the other sideways copies."""
    nums = sorted({page.number for page, _ in occurrences})
    span = nums[-1] - nums[0] + 1
    if len(nums) < MIN_REPEATS:
        return False
    if len(nums) < REPEAT_SHARE * page_count and len(nums) < CHAPTER_SHARE * span:
        return False
    groups: dict[tuple[bool, bool], list[float]] = {}
    for page, line in occurrences:
        groups.setdefault((line.rotated, line.top < page.height / 2), []).append(line.top)
    for group in groups.values():
        if not group:
            continue
        mode = median(group)
        in_place = sum(abs(top - mode) <= POSITION_TOLERANCE for top in group)
        if in_place < POSITION_SHARE * len(group):
            return False
    return True


def _tight(a: Line, b: Line) -> bool:
    """Whether b sits within TIGHT_GAP of a's font size above or below a, in the same column."""
    if b.x0 >= a.x1 or b.x1 <= a.x0:
        return False
    return max(b.top - a.bottom, a.top - b.bottom) <= TIGHT_GAP * a.size


def _is_text_block(page: PageContent, line: Line) -> bool:
    """Whether a margin line is part of text rather than furniture: a body line sits right
    against it in its column, or the stack of margin lines it sits in is longer than
    MAX_HEADER_LINES (a table's header or a list, not a running head or foot)."""
    stack, frontier = {id(line)}, [line]
    while frontier:
        current = frontier.pop()
        for other in page.lines:
            if id(other) in stack or not _tight(current, other):
                continue
            if _margin_key(other, page.height) is None:
                return True  # body text right against the stack
            stack.add(id(other))
            frontier.append(other)
    return len(stack) > MAX_HEADER_LINES


# A rotated stamp is a short line at the page edge (a side tab, a running head set sideways): no
# longer than this share of the page's longer side, and within this share of the shorter side
# from an edge. Rotated text in a block (a sideways table's rows) is content, never a stamp.
STAMP_MAX_SHARE = 0.5
STAMP_EDGE_SHARE = 0.15


def _near(a: Line, b: Line, gap: float) -> bool:
    """Whether two boxes lie within `gap` points of each other."""
    return max(a.x0 - b.x1, b.x0 - a.x1, a.top - b.bottom, b.top - a.bottom) < gap


# A side tab is a rotated line of at most this many words whose centre sits within this share of
# the page width from an edge ("Pima County", a section tab): furniture even on a few pages.
TAB_MAX_WORDS = 3
TAB_EDGE_SHARE = 0.10


def _rotated_stamps(pages: list[PageContent]) -> set[int]:
    """ids of the rotated lines that are furniture. A side tab (see TAB_MAX_WORDS) is furniture
    wherever it appears. Otherwise a short, isolated margin line is furniture when its text repeats
    across the pages (see _repeats_across). A block of sideways lines (a table's rows) and longer
    sideways text are content, read where they sit."""
    stamps: set[int] = set()
    occurrences: dict[str, list[tuple[PageContent, Line]]] = {}
    for page in pages:
        longer, shorter = max(page.width, page.height), min(page.width, page.height)
        for line in page.lines:
            if not line.rotated:
                continue
            if any(o is not line and o.rotated and _near(o, line, 2 * line.size)
                   for o in page.lines):
                continue  # part of a block of sideways lines: content
            length = max(line.x1 - line.x0, line.bottom - line.top)
            if length > STAMP_MAX_SHARE * longer:
                continue
            centre = (line.x0 + line.x1) / 2
            if (len(line.text.split()) <= TAB_MAX_WORDS
                    and min(centre, page.width - centre) <= TAB_EDGE_SHARE * page.width):
                stamps.add(id(line))
                continue
            edge = min(line.x0, page.width - line.x1, line.top, page.height - line.bottom)
            if edge <= STAMP_EDGE_SHARE * shorter:
                occurrences.setdefault(_rotated_key(line.text), []).append((page, line))
    stamps |= {id(line) for occ in occurrences.values()
               if _repeats_across(occ, len(pages)) for _, line in occ}
    return stamps


# A watermark is text drawn faint (its ink on white below WATERMARK_INK: a pale or transparent
# fill, see extract._ink) or at a diagonal (more than DIAGONAL_MARGIN degrees from every axis).
# It repeats on the same pages at the same place (see _watermarks), and it is not a label on a
# filled drawing or an image: white or pale text on a banner is content.
WATERMARK_INK = 0.3
DIAGONAL_MARGIN = math.radians(15)


def _is_diagonal(line: Line) -> bool:
    """Whether a line's text runs at a diagonal: rotated, and not within DIAGONAL_MARGIN of a
    level, upright, or vertical reading."""
    if not line.rotated:
        return False
    a = line.angle % (math.pi / 2)
    return DIAGONAL_MARGIN < a < math.pi / 2 - DIAGONAL_MARGIN


def _on_backdrop(line: Line, page: PageContent) -> bool:
    """Whether a line sits on a filled drawing or an image: a label on a banner, not a watermark."""
    return (any(d.fills and _inside(line.bbox, d.bbox, slack=1) for d in page.drawings)
            or any(_inside(line.bbox, box, slack=1) for box in page.images))


def _watermarks(pages: list[PageContent]) -> dict[int, str]:
    """id(Line) → reason for the lines that are watermarks. A faint or diagonal line is a
    watermark when its text (digits ignored) repeats across the pages (see _repeats_across) and
    sits at the same centre on POSITION_SHARE of its appearances. A rotated line with other
    rotated lines beside it is a block (a table's sideways headers), which is content."""
    occurrences: dict[str, list[tuple[PageContent, Line, str]]] = {}
    for page in pages:
        for line in page.lines:
            if not any(ch.isalnum() for ch in line.text):
                continue
            diagonal = _is_diagonal(line)
            faint = line.ink < WATERMARK_INK and not _on_backdrop(line, page)
            if not (diagonal or faint):
                continue
            if line.rotated and any(o is not line and o.rotated and _near(o, line, 2 * line.size)
                                    for o in page.lines):
                continue
            kind = "diagonal" if diagonal else "faint"
            occurrences.setdefault(_rotated_key(line.text), []).append((page, line, kind))

    marks: dict[int, str] = {}
    for occ in occurrences.values():
        if not _repeats_across([(page, line) for page, line, _ in occ], len(pages)):
            continue
        centres = [((line.x0 + line.x1) / 2, (line.top + line.bottom) / 2) for _, line, _ in occ]
        mx, my = median(c[0] for c in centres), median(c[1] for c in centres)
        in_place = sum(abs(cx - mx) <= POSITION_TOLERANCE and abs(cy - my) <= POSITION_TOLERANCE
                       for cx, cy in centres)
        if in_place < POSITION_SHARE * len(occ):
            continue
        repeats = len({page.number for page, _, _ in occ})
        for _, line, kind in occ:
            marks[id(line)] = f"watermark: {kind} text repeated on {repeats} pages"
    return marks


def _margin_number_ids(page: PageContent) -> set[int]:
    """Isolated numbering columns, including single glyphs misread by OCR.

    A run must span the page beside body text, with a clear gutter and consecutive
    numbers or repeated rotated OCR fragments. Table cells and labels attached to their
    text are content.
    """
    found: set[int] = set()
    for left in (True, False):
        candidates = []
        for line in page.lines:
            text = line.text.strip()
            short = text.isalnum() and len(text) <= 3
            narrow = line.x1 - line.x0 <= max(18, 2 * line.size)
            edge = line.x1 <= page.width * 0.15 if left else line.x0 >= page.width * 0.85
            if narrow and edge and (short or line.ocr and line.rotated):
                candidates.append(line)
        columns: list[list[Line]] = []
        for line in sorted(candidates, key=lambda l: l.x1 if left else l.x0):
            anchor = line.x1 if left else line.x0
            if (columns and abs(anchor - median(l.x1 if left else l.x0 for l in columns[-1]))
                    <= max(8, line.size)):
                columns[-1].append(line)
            else:
                columns.append([line])
        for column in columns:
            column.sort(key=lambda l: l.top)
            top, bottom = column[0].top, max(l.bottom for l in column)
            size = median(l.size for l in column)
            if len(column) < 6 or bottom - top < page.height * 0.3:
                continue
            numbers = [int(l.text.strip()) for l in column if l.text.strip().isdecimal()]
            rotated_ocr = (len(column) >= 8 and all(l.ocr for l in column)
                           and sum(l.rotated for l in column) >= len(column) / 2)
            if not rotated_ocr and sum(b == a + 1 for a, b in zip(numbers, numbers[1:])) < 3:
                continue
            x0, x1 = min(l.x0 for l in column), max(l.x1 for l in column)
            content = [l for l in page.lines if l.bottom >= top and l.top <= bottom
                       and l.x1 - l.x0 >= page.width * 0.25]
            if not content:
                continue
            gap = min(l.x0 for l in content) - x1 if left else x0 - max(l.x1 for l in content)
            if gap < size:
                continue
            if any(d.rules >= MIN_RULED_RULES and d.bbox[0] <= x0 and d.bbox[2] >= x1
                   and d.bbox[1] <= top and d.bbox[3] >= bottom for d in page.drawings):
                continue
            found.update(id(l) for l in column)
    return found


def artifact_reasons(pages: list[PageContent], body: float | None = None) -> dict[int, str]:
    """id(Line) → why the line is dropped: running header/footer, page number, rotated or
    no letters or digits (see find_artifacts for the rules).

    A margin line (digits ignored) is running text when it repeats at the same height (see
    _repeats_in_place) and is not text of its own column (see _is_text_block). Its first
    appearance stays content when it is heading-sized: that is where the section starts, so
    it belongs in the outline once. A page number is dropped only when its value follows the
    page index (see _page_number_ids).
    """
    margin: dict[str, list[tuple[PageContent, Line]]] = {}
    for page in pages:
        for line in page.lines:
            if (key := _margin_key(line, page.height)) is not None:
                margin.setdefault(key, []).append((page, line))

    running: dict[int, str] = {}  # id(line) → reason, for repeating margin lines
    for occurrences in margin.values():
        if not _repeats_in_place(occurrences, len(pages)):
            continue
        first = min(page.number for page, _ in occurrences)
        repeats = len({page.number for page, _ in occurrences})
        for page, line in occurrences:
            if page.number == first and body is not None and line.size >= body * HEADING_SCALE:
                continue  # the section's opening title: keep it once
            running[id(line)] = f"running header or footer, repeats on {repeats} pages"

    stamps = _rotated_stamps(pages)
    marks = _watermarks(pages)

    numbers = _page_number_ids(pages, running)
    reasons: dict[int, str] = {}
    for page in pages:
        margin_numbers = _margin_number_ids(page)
        for line in page.lines:
            if id(line) in margin_numbers:
                reasons[id(line)] = "margin line numbering"
            elif id(line) in stamps:
                reasons[id(line)] = "rotated text (margin stamp)"
            elif not any(ch.isalnum() for ch in line.text):
                reasons[id(line)] = "rule or icon, no letters or digits"  # "____", "!"
            elif id(line) in numbers:
                reasons[id(line)] = "page number"
            elif id(line) in running and not _is_text_block(page, line):
                reasons[id(line)] = running[id(line)]
            elif id(line) in marks:
                reasons[id(line)] = marks[id(line)]
    return reasons


def collect_page_number_candidates(pages: list[PageContent]) -> dict[int, list[str]]:
    """Collect page-number-like strings from page margins.

    Returns a dict mapping 1-based page number to list of candidate strings
    found in the top or bottom margin.
    """
    candidates: dict[int, list[str]] = {}
    for page in pages:
        page_candidates = []
        for line in page.lines:
            if _margin_key(line, page.height) is None:
                continue
            # Check if this line looks like a page number.
            if PAGE_NUMBER.match(line.text.strip()):
                page_candidates.append(line.text.strip())
        if page_candidates:
            candidates[page.number] = page_candidates
    return candidates


# --- columns and reading order ---------------------------------------------------------

# Vertical whitespace crossed by no line separates columns when it is this wide (points): the
# 8 pt of earlier versions, less a margin for rounding of the glyph boxes. A narrower gap (down
# to MIN_GUTTER_EM font sizes: a directory's narrow columns) must have text on both sides, since
# table cells sit just as close together.
WIDE_GUTTER = 7.5
MIN_GUTTER_EM = 0.5
# Horizontal whitespace at least this many body-line heights tall separates bands.
MIN_BAND_GAP = 1.2
# Lines whose left edges sit this close (points) share a column's left edge.
COLUMN_EDGE_TOL = 1.0
# A column run (the lines between the lines crossing a soft gutter) needs this many lines
# on each side of the gutter. A soft gutter needs this many lines on its smaller side,
# counted over its column runs.
MIN_RUN_SIDE = 3
MIN_COLUMN_SIDE = 3
# Column text has words on each side: a side whose lines have fewer words (median) is a
# table's cells (numbers, single labels), which read row by row. Two-word lines are not: the
# address and contact lines of a directory ("Phoenix, AZ", "Website: www.x.com") are columns.
MIN_COLUMN_WORDS = 2
# A drawing with this many rules (table grid, boxed table) is a ruled table: its text is read
# row by row, never split into columns.
MIN_RULED_RULES = 4
# A crossing line this share of the region's width is a full-width break between bands; a
# shorter one is text of a column (a title, a form row), kept with the column it mostly overlaps.
FULL_WIDTH_SHARE = 0.6
# Lines whose middles sit within this many points of each other form a centred block (a title).
CENTRE_TOL = 3.0
# A centred block is set larger than the body text (a title or a heading).
CENTRED_SIZE = 1.15
# A gutter that partial lines cross (lines that are neither full-width breaks nor part of a band)
# is not a gutter: column text does not run across one, so a form or a table whose text crosses
# a strip at many places is not split there.
MAX_PARTIAL_CROSS = 0.1
# Blocks this short (words) are fragments: table cells, form labels, chart labels.
SHORT_BLOCK_WORDS = 3
# A form row: two short labels on one baseline, one on each side of a gutter. Tops and bottoms
# agree within this share of the line height. The right label must have no right-side text
# within FORM_ROW_GAP font sizes above or below it (it stands alone in its column).
FORM_ROW_TOL = 0.25
FORM_ROW_GAP = 0.5


def merge_list_markers(lines: list[Line]) -> list[Line]:
    """Join a bare list marker ("1.", "•") to the text beside it on the same row.
    Hanging indents put a tab-sized gap after the marker, which splits the line."""
    markers = [l for l in lines if LIST_MARKER.match(l.text.strip() + " ")
               and LIST_MARKER.match(l.text.strip() + " ").end() >= len(l.text.strip())]
    if not markers:
        return lines
    used: set[int] = set()
    out = []
    for line in lines:
        if id(line) in used:
            continue
        if line in markers:
            mate = min((m for m in lines if m is not line and id(m) not in used
                        and 0 <= m.x0 - line.x1 < 4 * line.size
                        and abs(m.top - line.top) < 0.5 * line.height),
                       key=lambda m: m.x0, default=None)
            if mate is not None:
                used.add(id(mate))
                line = Line(line.page, (line.x0, min(line.top, mate.top), mate.x1,
                                        max(line.bottom, mate.bottom)),
                            f"{line.text.strip()} {mate.text}", mate.size, mate.bold,
                            mate.italic, mate.font, line.unicode_errors + mate.unicode_errors,
                            ocr=line.ocr or mate.ocr)
        out.append(line)
    return out


# A worksheet's line numbers: bare numbers down the left margin, each starting a line item whose
# text (and amount, on the right) sits on the same rows, up to the next number. The numbers are
# set apart from their text, so they are lines of their own; a run of consecutive numbers with
# text beside them is a worksheet, not a page reference or a year.
WORKSHEET_LABEL = re.compile(r"[0-9]{1,2}")
WORKSHEET_MIN_RUN = 3
WORKSHEET_EDGE_TOL = 1.5  # the numbers' right edges agree (a 10 and a 9 are both right-aligned)
WORKSHEET_ROW_TOL = 0.5  # × font size: lines this close in height share a row
WORKSHEET_SUB_START = BULLET_GLYPHS + "{}"  # a bullet or a bracket: a sub-list, its own block


def _on_row(label: Line, line: Line) -> bool:
    return (abs(line.top - label.top) <= WORKSHEET_ROW_TOL * label.size
            and bool(line.text.strip()) and not line.rotated
            and not WORKSHEET_LABEL.fullmatch(line.text.strip()))


def _hangs(label: Line, lines: list[Line]) -> bool:
    """Whether a worksheet number starts its row: text sits just right of it (within two font
    sizes, the hanging gap), and nothing is to its left. A table's amount in a middle column,
    with cells on its left, is not one."""
    row = [l for l in lines if l is not label and _on_row(label, l)]
    return (any(0 < l.x0 - label.x1 <= 2 * label.size for l in row)
            and not any(l.x1 <= label.x0 for l in row))


def _label_runs(lines: list[Line]) -> list[list[Line]]:
    """Runs of consecutive worksheet line numbers, top to bottom: each run's numbers go 1, 2,
    3… with one right edge, and most of them have text beside them."""
    labels = sorted((l for l in lines
                     if not l.rotated and WORKSHEET_LABEL.fullmatch(l.text.strip())),
                    key=lambda l: l.top)
    runs: list[list[Line]] = []
    for label in labels:
        value = int(label.text.strip())
        for run in runs:
            last = run[-1]
            if (int(last.text.strip()) + 1 == value
                    and abs(last.x1 - label.x1) <= WORKSHEET_EDGE_TOL and label.top > last.top):
                run.append(label)
                break
        else:
            runs.append([label])
    out = []
    for run in runs:
        if len(run) < WORKSHEET_MIN_RUN:
            continue
        hanging = sum(_hangs(label, lines) for label in run)
        if 3 * hanging >= 2 * len(run):
            out.append(run)
    return out


def _row_order(lines: list[Line]) -> list[Line]:
    """Lines in reading order by row: lines on one row (their tops within a font size) read
    left to right, so a row's amount ("1a $") comes after its text."""
    out: list[Line] = []
    row: list[Line] = []
    for line in sorted(lines, key=lambda l: (l.top, l.x0)):
        if row and line.top - row[0].top > WORKSHEET_ROW_TOL * row[0].size:
            out += sorted(row, key=lambda l: l.x0)
            row = []
        row.append(line)
    return out + sorted(row, key=lambda l: l.x0)


WORKSHEET_SUB_LETTER = re.compile(r"([a-z]) \S")  # "a Enter your total income": a sub-line


def _lettered_sub_lines(band: list[Line]) -> list[tuple[Line, str]]:
    """The lettered sub-lines of a worksheet item, in order from "a": each at the left edge of
    the item's text, two or more of them. A lone wrapped line that starts "a person" is not one."""
    texts = [l for l in band if l.text.strip()[:1] not in WORKSHEET_SUB_START]
    if not texts:
        return []
    edge = min(l.x0 for l in texts)
    out: list[tuple[Line, str]] = []
    want = "a"
    for line in sorted(texts, key=lambda l: l.top):
        m = WORKSHEET_SUB_LETTER.match(line.text.strip())
        if m and m[1] == want and abs(line.x0 - edge) <= ALIGN_TOL * line.size:
            out.append((line, want))
            want = chr(ord(want) + 1)
    return out if len(out) >= 2 else []


WORKSHEET_LETTER_ROW = re.compile(r"([A-Z])\. \S")  # "B. Multiply line A by 50%": a lettered row
WORKSHEET_STUB = re.compile(r"([A-Z])\.(?:\s+(\S.*))?")  # "B." or "A. $1,500": the answer box
WORKSHEET_VALUE = re.compile(r"[$(]?[0-9][0-9,.]*\)?%?|[-–]0[-–]")  # "750", "$18,450", "-0-"
WORKSHEET_STUB_GAP = 5.0  # × font size: the answer box sits this far right of the row's left edge


def _lettered_rows(lines: list[Line]) -> list[tuple[list[Line], list[Line]]]:
    """The rows of lettered worksheets whose lines end in an answer box that repeats the row's
    letter ("A. Enter the total amount ..." then, at the right edge, "A. $1,500", or "B." beside
    a "750"). Each row is (the lines it reads, label line first, with the box's value added to
    the line it sits beside; the lines it took from the page, box and value included). A row's
    lines run down to the next letter, a "Note:" line or a gap. A run of lettered lines with
    no answer boxes (an outline: "A. Introduction") is not a worksheet."""
    cands = sorted((l for l in lines if not l.rotated and WORKSHEET_LETTER_ROW.match(l.text.strip())),
                   key=lambda l: l.top)
    runs: list[list[Line]] = []
    for line in cands:
        for run in runs:
            last = run[-1]
            if (ord(last.text.strip()[0]) + 1 == ord(line.text.strip()[0])
                    and abs(last.x0 - line.x0) <= ALIGN_TOL * line.size and line.top > last.top):
                run.append(line)
                break
        else:
            if line.text.strip()[0] == "A":
                runs.append([line])
    out: list[tuple[list[Line], list[Line]]] = []
    for run in runs:
        if len(run) < WORKSHEET_MIN_RUN:
            continue
        ends = [r.top - WORKSHEET_ROW_TOL * r.size for r in run[1:]] + [math.inf]
        # Each row's answer box, and the value that follows it, nearest first.
        boxes: list[tuple[Line, list[Line]] | None] = []
        for label, end in zip(run, ends):
            letter = label.text.strip()[0]
            stubs = sorted((l for l in lines if not l.rotated and l is not label
                            and label.top - WORKSHEET_ROW_TOL * label.size <= l.top < end
                            and l.x0 > label.x0 + WORKSHEET_STUB_GAP * label.size
                            and (m := WORKSHEET_STUB.fullmatch(l.text.strip())) and m[1] == letter
                            and (not m[2] or WORKSHEET_VALUE.fullmatch(m[2]))),
                           key=lambda l: l.x0)
            if not stubs:
                boxes.append(None)
                continue
            stub, values = stubs[0], []
            reach = stub
            while not WORKSHEET_STUB.fullmatch(stub.text.strip())[2]:
                nxt = [l for l in lines if l is not reach and not l.rotated
                       and abs(l.top - stub.top) <= WORKSHEET_ROW_TOL * stub.size
                       and 0 <= l.x0 - reach.x1 <= 4 * stub.size
                       and WORKSHEET_VALUE.fullmatch(l.text.strip())]
                if not nxt:
                    break
                reach = min(nxt, key=lambda l: l.x0)
                values.append(reach)
            boxes.append((stub, values))
        if 3 * sum(b is not None for b in boxes) < 2 * len(run):
            continue
        out_rows = []
        right = max(max(l.x1 for l in [b[0], *b[1]]) for b in boxes if b is not None)
        for label, end, box in zip(run, ends, boxes):
            band: list[Line] = []
            prev = label
            for l in sorted((l for l in lines if l is not label and l.text.strip() and not l.rotated
                             and label.top - WORKSHEET_ROW_TOL * label.size <= l.top < end
                             and label.x0 - ALIGN_TOL * label.size <= l.x0 and l.x1 <= right + 1
                             and l.size >= 0.75 * label.size), key=lambda l: (l.top, l.x0)):
                if l.text.strip().startswith("Note") or l.top - prev.bottom > 1.5 * label.size:
                    break
                band.append(l)
                prev = l if l.top > prev.top else prev
            rest, text = [label, *band], ""
            if box is not None:
                stub, vals = box
                m = WORKSHEET_STUB.fullmatch(stub.text.strip())
                text = m[2] or " ".join(l.text.strip() for l in vals)
                drop = [stub, *vals]
                rest = [l for l in rest if all(l is not d for d in drop)]
                if text:  # the value joins the line it sits beside, or the row's last line
                    beside = [l for l in rest if abs(l.top - stub.top) <= WORKSHEET_ROW_TOL * stub.size
                              and l.x1 <= stub.x0 + 1]
                    at = max(beside, key=lambda l: l.x1) if beside else rest[-1]
                    frame = (at.x0, min(at.top, stub.top), max(at.x1, *(d.x1 for d in drop)),
                             max(at.bottom, stub.bottom))
                    joined = replace(at, text=f"{at.text.rstrip()} {text}", bbox=frame)
                    rest = [joined if l is at else l for l in rest]
                band += [d for d in drop if all(d is not b for b in band)]
            out_rows.append((rest, [label, *band]))
        out += out_rows
    return out


def worksheet_rows(lines: list[Line]) -> tuple[list[Line], dict[int, str], set[int]]:
    """Gather each worksheet line item in one piece: its number, then the lines below it down to
    the next number, in the rows of the item's band. Returns the lines in that order, the number
    text of each line number by id(line), and the ids of the lines that belong to a band. A line
    in the band that is left of the text, smaller, or outside the band stays where it was."""
    runs = _label_runs(lines)
    lettered = _lettered_rows(lines)
    if not runs and not lettered:
        return lines, {}, set()
    labels: dict[int, str] = {}
    members: set[int] = set()
    chunks: dict[int, list[Line]] = {}
    claimed: set[int] = set()
    for rest, taken in lettered:  # a lettered row is whole, at its label's place on the page
        labels[id(rest[0])] = ""
        members |= {id(l) for l in rest[1:]}
        chunks[id(taken[0])] = [rest[0], *sorted(rest[1:], key=lambda l: (l.top, l.x0))]
        claimed |= {id(l) for l in taken}
    numbers = {id(label) for run in runs for label in run}
    for run in runs:
        starts = [label.top - WORKSHEET_ROW_TOL * label.size for label in run]
        pitch = median(b.top - a.top for a, b in zip(run, run[1:]))
        ends = starts[1:] + [starts[-1] + pitch]
        bands: list[list[Line]] = [[] for _ in run]
        for line in lines:
            if id(line) in claimed or id(line) in numbers or line.rotated or not line.text.strip():
                continue
            # A bracket is tall: it belongs to the number its middle sits beside, not its top.
            at = ((line.top + line.bottom) / 2 if line.text.strip()[:1] in WORKSHEET_SUB_START
                  else line.top)
            for i, label in enumerate(run):
                if starts[i] <= at < ends[i]:
                    if line.x0 > label.x1 and line.size >= 0.9 * label.size:
                        bands[i].append(line)
                    break
        chunk: list[Line] = []
        for i, label in enumerate(run):
            labels[id(label)] = label.text.strip()
            for line, letter in _lettered_sub_lines(bands[i]):
                labels[id(line)] = letter  # a sub-item: its letter is its marker
            members |= {id(l) for l in bands[i]}
            # The item's own rows first; a bullet or bracket under it comes after, as its sub-list.
            text = [l for l in bands[i] if l.text.strip()[:1] not in WORKSHEET_SUB_START]
            subs = sorted((l for l in bands[i] if l.text.strip()[:1] in WORKSHEET_SUB_START),
                          key=lambda l: (l.top, l.x0))
            chunk += _row_order([label] + text) + subs
            claimed |= {id(label)} | {id(l) for l in bands[i]}
        chunks[id(run[0])] = chunk
    out: list[Line] = []
    for line in lines:
        if id(line) in chunks:
            out += chunks[id(line)]
        elif id(line) not in claimed:
            out.append(line)
    return out, labels, members


def min_gutter(lines: list[Line]) -> float:
    """The narrowest gutter that separates columns among these lines (see MIN_GUTTER_EM)."""
    return MIN_GUTTER_EM * median(l.size for l in lines) if lines else 0.0


def _column_gutter(lines: list[Line], gaps: list[tuple[float, float]]
                   ) -> tuple[float, float] | None:
    """The widest of the clear gaps that separates two columns of text (see WIDE_GUTTER)."""
    best: tuple[float, float] | None = None
    for lo, hi in gaps:
        if hi - lo < WIDE_GUTTER:
            left = [l for l in lines if l.x1 <= lo + 0.01]
            right = [l for l in lines if l.x0 >= hi - 0.01]
            if min(_median_words(left), _median_words(right)) < MIN_COLUMN_WORDS:
                continue
        if best is None or hi - lo > best[1] - best[0]:
            best = (lo, hi)
    return best


def _gaps(intervals: list[tuple[float, float]], min_gap: float) -> list[tuple[float, float]]:
    """Empty stretches between the union of `intervals`, at least `min_gap` wide."""
    gaps = []
    intervals = sorted(intervals)
    end = intervals[0][1]
    for start, stop in intervals[1:]:
        if start - end >= min_gap:
            gaps.append((end, start))
        end = max(end, stop)
    return gaps


# How a region's reading order was found (xy_cut's second result; the max over regions).
SPLIT_NONE, SPLIT_COLUMNS, SPLIT_SOFT = 0, 1, 2
SPLIT_NAMES = {SPLIT_NONE: "single reading order", SPLIT_COLUMNS: "columns (clean gutters)",
               SPLIT_SOFT: "columns (soft gutter, crossed by a few lines)"}


def _in_ruled(line: Line, ruled: Sequence[BBox]) -> bool:
    """Whether the middle of `line` sits inside one of the ruled boxes."""
    cx, cy = (line.x0 + line.x1) / 2, (line.top + line.bottom) / 2
    return any(b[0] - 2 <= cx <= b[2] + 2 and b[1] - 2 <= cy <= b[3] + 2 for b in ruled)


def _gutter_runs(lines: list[Line], lo: float, hi: float, ruled: Sequence[BBox] = ()
                 ) -> tuple[list[list[Line]], list[list[Line]], dict[int, str]]:
    """The lines that cross the strip (lo, hi) or sit in a ruled table, grouped into breaks,
    and the runs of the other lines between the breaks: run k holds the lines whose middle sits
    below k breaks. A break is a full-width line (see FULL_WIDTH_SHARE), a line of a ruled
    table, or a band of consecutive crossing lines (a multi-line title). Any other crossing line
    mostly overlaps one column: it stays in that column's run, and `sides` maps its id to "L" or
    "R". Each run is a stretch of the region where the strip is clear."""
    def crossing(line: Line) -> bool:
        return line.x1 > lo + 1 and line.x0 < hi - 1

    crossers = sorted((l for l in lines if crossing(l)), key=lambda l: (l.top, l.x0))
    x_min = min(l.x0 for l in lines)
    x_max = max(l.x1 for l in lines)
    gap = MIN_BAND_GAP * median(l.height for l in lines)
    # A crossing line with a crossing neighbour close above or below is part of a band.
    near = set()
    for a, b in zip(crossers, crossers[1:]):
        if b.top - a.bottom <= gap:
            near.update((id(a), id(b)))
    centred = _centred_lines(lines, gap)
    sides: dict[int, str] = {}
    is_break: dict[int, bool] = {}
    for l in crossers:
        full = l.x1 - l.x0 >= FULL_WIDTH_SHARE * (x_max - x_min)
        if full or id(l) in near:
            is_break[id(l)] = True
        else:
            is_break[id(l)] = False
            left = max(0.0, min(l.x1, lo) - max(l.x0, x_min))
            right = max(0.0, min(l.x1, x_max) - max(l.x0, hi))
            sides[id(l)] = "L" if left >= right else "R"
    for l in lines:
        if id(l) in centred:
            is_break[id(l)] = True
    # Consecutive breaks in reading order, close together vertically, form one unit.
    ordered = sorted((l for l in lines if id(l) in is_break and is_break[id(l)]),
                     key=lambda l: (l.top, l.x0))
    units: list[list[Line]] = []
    prev: Line | None = None
    for l in ordered:
        if prev is not None and l.top - prev.bottom <= gap:
            units[-1].append(l)
        else:
            units.append([l])
        prev = l
    bottoms = [max(u.bottom for u in unit) for unit in units]
    runs: list[list[Line]] = [[] for _ in range(len(units) + 1)]
    for line in lines:
        if not (id(line) in is_break and is_break[id(line)]):
            runs[bisect_right(bottoms, (line.top + line.bottom) / 2)].append(line)
    return units, runs, sides


def _centred_lines(lines: list[Line], gap: float) -> set[int]:
    """Ids of lines that form a centred block: lines whose middles sit on one axis, close
    together vertically, with different left edges, and at least two of them set larger than the
    body text: a multi-line title with its sub-line. Body text is not centred."""
    out: set[int] = set()
    body = median(l.size for l in lines)
    by_centre = sorted(lines, key=lambda l: (l.x0 + l.x1) / 2)
    cluster: list[Line] = []
    clusters: list[list[Line]] = []
    for l in by_centre:
        if cluster and (l.x0 + l.x1) / 2 - (cluster[-1].x0 + cluster[-1].x1) / 2 > CENTRE_TOL:
            clusters.append(cluster)
            cluster = []
        cluster.append(l)
    if cluster:
        clusters.append(cluster)
    for cl in clusters:
        cl.sort(key=lambda l: l.top)
        block: list[Line] = []
        for l in cl + [None]:  # type: ignore[list-item]
            if l is not None and (not block or l.top - block[-1].bottom <= gap):
                block.append(l)
                continue
            large = sum(1 for b in block if b.size >= CENTRED_SIZE * body)
            if (len(block) >= 2 and large >= 2
                    and max(b.x0 for b in block) - min(b.x0 for b in block) > CENTRE_TOL):
                out.update(id(b) for b in block)
            block = [l] if l is not None else []
    return out


def _side(line: Line, lo: float, hi: float, sides: dict[int, str]) -> str | None:
    """"L" or "R": the column a line of a gutter run belongs to, or None."""
    if id(line) in sides:
        return sides[id(line)]
    if line.x1 <= lo + 1:
        return "L"
    if line.x0 >= hi - 1:
        return "R"
    return None


def _is_column_run(run: list[Line], lo: float, hi: float, sides: dict[int, str]) -> bool:
    """Whether a run of the strip (lo, hi) is two columns: enough lines on each side."""
    left = [l for l in run if _side(l, lo, hi, sides) == "L"]
    right = [l for l in run if _side(l, lo, hi, sides) == "R"]
    return (len(left) >= MIN_RUN_SIDE and len(right) >= MIN_RUN_SIDE
            # Cells beside labels (a worksheet's values, a table's numbers) read row by row.
            and min(_median_words(left), _median_words(right)) >= MIN_COLUMN_WORDS)


def _median_words(lines: list[Line]) -> float:
    return median(len(l.text.split()) for l in lines) if lines else 0.0


def xy_cut(lines: list[Line], line_height: float, ruled: Sequence[BBox] = ()
           ) -> tuple[list[Line], int]:
    """Recursive XY-cut: columns (left to right) before bands (top to bottom).
    Returns the lines in reading order and how they were split: SPLIT_NONE, SPLIT_COLUMNS
    (clean gutters), or SPLIT_SOFT (a gutter crossed by a few lines, the least reliable).
    `ruled` are the boxes of ruled tables (see MIN_RULED_RULES): their text is never split into
    columns by a soft gutter."""
    if len(lines) <= 1:
        return lines, SPLIT_NONE
    column = _column_gutter(lines, _gaps([(l.x0, l.x1) for l in lines], min_gutter(lines)))
    if column:
        # Split at the widest gutter; recursion handles the others.
        lo, hi = column
        left = [l for l in lines if l.x1 <= lo + 0.01]
        right = [l for l in lines if l.x0 >= hi - 0.01]
        a, ma = xy_cut(left, line_height, ruled)
        b, mb = xy_cut(right, line_height, ruled)
        rows = _form_rows(lines, lines, lo, hi, {}, ruled)
        return _join_form_rows(a, b, rows), max(SPLIT_COLUMNS, ma, mb)
    bands = _gaps([(l.top, l.bottom) for l in lines], MIN_BAND_GAP * line_height)
    if bands:
        out, split = [], SPLIT_NONE
        edges = [g[0] for g in bands] + [float("inf")]
        start = float("-inf")
        for edge in edges:
            part = [l for l in lines if start <= l.top and l.bottom <= edge + 0.01]
            ordered, s = xy_cut(part, line_height, ruled)
            out += ordered
            split = max(split, s)
            start = edge
        return out, split
    soft = _soft_gutter(lines, ruled)
    if soft:
        return _split_around_spanning(lines, soft, line_height, ruled), SPLIT_SOFT
    return sorted(lines, key=lambda l: (round(l.top), l.x0)), SPLIT_NONE


def _soft_gutter(lines: list[Line], ruled: Sequence[BBox] = ()) -> tuple[float, float] | None:
    """A gutter that other lines cross, in some stretch of the region. Candidates: a column
    starts at a left edge that several lines share (hi), and the gutter starts after a line's
    right edge (lo). A candidate counts the lines in its column runs (see _gutter_runs), not
    all of them: a form or a full-width heading above a two-column text crosses the gutter, but
    the text below it is still two columns. Both sides must hold enough lines of text: the
    candidate with the most lines on its smaller side wins (a sidebar's edge has many on one
    side only)."""
    if len(lines) < 2 * MIN_COLUMN_SIDE:
        return None
    xs0 = sorted(l.x0 for l in lines)
    edges = sorted({v for i, v in enumerate(xs0)
                    if bisect_right(xs0, v + COLUMN_EDGE_TOL) - i >= MIN_RUN_SIDE})
    rights = sorted({l.x1 for l in lines})
    gutter = min_gutter(lines)
    best: tuple[float, float] | None = None
    best_key: tuple[int, int, float] = (0, 0, 0.0)  # (smaller side, breaks, width)
    for hi in edges:
        # The gutter starts after the rightmost line that ends clear of it: a line that ends
        # inside the gutter's reach counts as spanning, one that ends before it does not.
        ends = [x for x in rights if x <= hi - gutter]
        if not ends:
            continue
        lo = ends[-1]
        units, runs, sides = _gutter_runs(lines, lo, hi, ruled)
        if len(sides) > MAX_PARTIAL_CROSS * len(lines):
            continue
        column = [run for run in runs if _is_column_run(run, lo, hi, sides)]
        left = [l for run in column for l in run if _side(l, lo, hi, sides) == "L"]
        right = [l for run in column for l in run if _side(l, lo, hi, sides) == "R"]
        if min(len(left), len(right)) < MIN_COLUMN_SIDE:
            continue
        if min(_median_words(left), _median_words(right)) < MIN_COLUMN_WORDS:
            continue
        # Ties on the smaller side go to the strip that cuts through the most breaks: a title
        # across the gutter is then one unit, not split from the text beside it.
        key = (min(len(left), len(right)), sum(len(u) for u in units), hi - lo)
        if key > best_key:
            best, best_key = (lo, hi), key
    return best


def _same_baseline(a: Line, b: Line) -> bool:
    """Whether two lines sit on one baseline: their tops and bottoms agree to a fraction of the
    line height."""
    tol = FORM_ROW_TOL * min(a.height, b.height)
    return abs(a.top - b.top) <= tol and abs(a.bottom - b.bottom) <= tol


def _form_rows(run: list[Line], lines: list[Line], lo: float, hi: float,
               sides: dict[int, str], ruled: Sequence[BBox] = ()) -> dict[int, list[Line]]:
    """Form rows in a column run: id(left piece) → the right pieces on its baseline. A row is a
    short label on the left and a short label on the right on one baseline ("U.S. person" and
    "Date" of a signature line). The right piece must stand alone on its side of `lines` (no
    right-side line sits right above or below it): a directory's columns run beside each other
    line by line, and their rows must not be joined. The left piece must end its block (no
    left-side line right below it): a flowchart's "No" beside a box would otherwise be read in
    the middle of the box's sentence (p17 p43)."""
    def label(line: Line) -> bool:
        # A short label of words in running type: not a figure, not a capitalised banner or
        # heading, and not a row of labels on its own baseline (a table's year headings "2024 est.
        # 2025 est." are a header row, not a form row).
        # A bold label is a form label only inside a ruled form area ("U.S. person" and "Date"
        # of the W-9 signature row): elsewhere bold is a heading or a banner.
        return (_words(line) <= SHORT_BLOCK_WORDS and sum(ch.isalpha() for ch in line.text) >= 2
                and not any(ch.isdigit() for ch in line.text) and not line.text.isupper()
                and (not line.bold or _in_ruled(line, ruled)))

    left = [l for l in run if _side(l, lo, hi, sides) == "L" and label(l)]
    rows: dict[int, list[Line]] = {}
    for piece in run:
        if _side(piece, lo, hi, sides) != "R" or not label(piece):
            continue
        mates = [a for a in left if _same_baseline(a, piece) and abs(a.size - piece.size) < 0.5
                 and not any(o is not a and _side(o, lo, hi, sides) == "L" and o.top > a.top
                             and o.x0 < a.x1 and a.x0 < o.x1
                             and _gap(o, a) <= FORM_ROW_GAP * a.size for o in lines)]
        if not mates or any(o is not piece and _side(o, lo, hi, sides) == "R"
                            and (_same_baseline(o, piece) or _gap(o, piece) <= FORM_ROW_GAP * piece.size)
                            for o in lines):
            continue
        rows.setdefault(id(max(mates, key=lambda a: a.x1)), []).append(piece)
    return rows


def _words(line: Line) -> int:
    return len(line.text.split())


def _gap(a: Line, b: Line) -> float:
    """Vertical space between two lines (negative when they overlap)."""
    return max(a.top - b.bottom, b.top - a.bottom)


def _join_form_rows(left: list[Line], right: list[Line], rows: dict[int, list[Line]]
                    ) -> list[Line]:
    """A column run in reading order: the left column, with each form row's right piece read
    right after its left piece, then the rest of the right column."""
    attached = {id(p) for pieces in rows.values() for p in pieces}
    out: list[Line] = []
    for line in left:
        out.append(line)
        out += sorted(rows.get(id(line), []), key=lambda l: l.x0)
    out += [l for l in right if id(l) not in attached]
    return out


def _split_around_spanning(lines: list[Line], gutter: tuple[float, float],
                           line_height: float, ruled: Sequence[BBox] = ()) -> list[Line]:
    """Lines crossing the gutter sit between runs (see _gutter_runs). A column run reads its
    left side, then its right side (form rows joined, see _form_rows); any other run keeps the
    reading order of its own region."""
    lo, hi = gutter
    breaks, runs, sides = _gutter_runs(lines, lo, hi, ruled)
    out: list[Line] = []
    for k, run in enumerate(runs):
        if run and _is_column_run(run, lo, hi, sides):
            left = [l for l in run if _side(l, lo, hi, sides) == "L"]
            right = [l for l in run if _side(l, lo, hi, sides) == "R"]
            out += _join_form_rows(xy_cut(left, line_height, ruled)[0],
                                   xy_cut(right, line_height, ruled)[0],
                                   _form_rows(run, lines, lo, hi, sides, ruled))
        elif len(run) == len(lines):  # no line crosses the strip: nothing to split on
            out += sorted(run, key=lambda l: (round(l.top), l.x0))
        elif run:
            out += xy_cut(run, line_height, ruled)[0]
        if k < len(breaks):
            out += sorted(breaks[k], key=lambda l: (round(l.top), l.x0))
    return out


# --- blocks ------------------------------------------------------------------------------

def _at(x: float, text_x: float, size: float) -> bool:
    """Whether x sits at a list item's text x (see ALIGN_TOL)."""
    return abs(x - text_x) <= ALIGN_TOL * size


def _wrap_offsets(lines: list[Line]) -> Counter[tuple[int, float]]:
    """Hanging indents, counted by (marker x, offset): the distance from a marker line to the
    line set right under it. A paragraph's first line just past a list's last item counts as a
    stray, so no single page is trusted: the document's counts decide (see _text_offset)."""
    offsets: Counter[tuple[int, float]] = Counter()
    for prev, nxt in zip(lines, lines[1:]):
        if not prev.text.strip() or not nxt.text.strip() or marker_of(prev.text) is None:
            continue
        d = nxt.x0 - prev.x0
        if (HANGING_MIN * prev.size < d <= 3 * prev.size
                and 0 <= nxt.top - prev.top <= 2 * prev.height):
            offsets[(round(prev.x0), round(d * 2) / 2)] += 1
    return offsets


def _text_offset(marker_x: float, counts: Counter[tuple[int, float]]) -> float | None:
    """How far a list item's text starts right of its marker at marker_x: the most common
    hanging indent of items with a marker at that x across the document, when MIN_WRAPS lines
    agree (one list keeps its tab stop); else the most common across all items; None when no
    item wraps anywhere."""
    at: Counter[float] = Counter()
    everyone: Counter[float] = Counter()
    for (x, d), n in counts.items():
        everyone[d] += n
        if x == round(marker_x):
            at[d] += n
    if at and at.most_common(1)[0][1] >= MIN_WRAPS:
        return at.most_common(1)[0][0]
    return everyone.most_common(1)[0][0] if everyone else None


def _leaves_item(piece: Block, line: Line, text_x: float | None,
                 lines: Sequence[Line] = ()) -> bool:
    """Whether `line` is no longer the text of the list item `piece`. It stays when it sits at
    the item's text x, or when it starts in lowercase directly under the item and in the same
    column (a sentence the layout carried on). A legal item ("(2) at a place") also keeps a line
    that wraps back to the margin, left of its label, when the item's line above ran to the
    column's edge. Anything else (a first-line indent, a line left of the marker) starts the
    next paragraph."""
    last = piece.lines[-1]
    if text_x is not None and _at(line.x0, text_x, piece.first.size):
        return False
    gap = line.top - last.bottom
    under = (-last.height < gap <= 0.5 * last.size
             and line.x0 < last.x1 and last.x0 < line.x1)
    if line.text.strip()[:1].islower() and under:
        return False
    if (under and lines and _legal(piece.marker) and line.x0 < piece.first.x0
            and _line_fills(last, lines)):
        return False
    return True


def _shares_column(a: Line, b: Line) -> bool:
    """Whether two lines overlap horizontally: the same column of text, not two columns."""
    return min(a.x1, b.x1) - max(a.x0, b.x0) > 0


def _wraps_entry(prev: Line, line: Line) -> bool:
    """Whether the contents entry `line` (a title, its dot leader and a page label) is the rest of
    the title above it: `prev` has no page label of its own and is not a finished line, and
    `line` sits at its hanging indent just under it, in the same column. The title of a long
    index entry wraps onto a leader line ("Nonproliferation, Antiterrorism, Demining, and Related"
    / "    Programs ....777"), where the leader keeps the wrapped word from moving up."""
    if not is_contents_entry(line.text) or is_contents_entry(prev.text):
        return False
    if DOT_LEADER.search(prev.text) or INDEX_REFERENCE.search(prev.text) \
            or prev.text.rstrip().endswith(TERMINAL):
        return False
    gap = line.top - prev.bottom
    return (HANGING_MIN * prev.size < line.x0 - prev.x0 <= 3 * prev.size
            and -prev.height < gap <= 0.5 * prev.size and _shares_column(prev, line))


WRAP_CONNECTIVES = frozenset({"AND", "OR", "OF", "THE", "FOR", "TO", "IN", "ON", "BY", "WITH",
                              "A", "AN", "AT", "FROM"})


def _ends_mid_phrase(text: str) -> bool:
    """Whether a line stops where its phrase cannot: after a comma, semicolon, colon or hyphen,
    or on a connective ("AND", "OF", "THE") that needs a word after it."""
    t = text.rstrip()
    if not t:
        return False
    if t[-1] in ",;:-" + SOFT_HYPHEN:
        return True
    words = t.split()
    return words[-1].strip("()").upper() in WRAP_CONNECTIVES


def break_reason(prev: Line, line: Line, starts: bool | None = None,
                 text_x: float | None = None, item: bool = False) -> str | None:
    """Why `line` starts a new block after `prev`, or None if it continues the block.
    `starts` says whether the line begins with a list marker (make_blocks decides that
    with the line before it; by default the marker alone decides). `text_x` is the x where
    the text of the list item that prev's block may open starts: a line set at that x is the
    item's hanging indent, not the first-line indent of a new paragraph. `item` says prev's
    block opens with a marker: a lowercase line set directly under it carries its sentence on
    (its x is checked later, see _leaves_item)."""
    if is_contents_entry(line.text) and not _wraps_entry(prev, line):
        return "contents entry"
    if is_contents_entry(prev.text):
        return "after a contents entry"
    if _ends_hyphenated(prev.text) and not _shares_column(prev, line):
        # "afford-" at the end of a column is not "afford" + the next column's "rural".
        return "a hyphenated line ends and the next line is in another column"
    if abs(prev.size - line.size) > 0.5:
        return f"font size changes from {prev.size:g} to {line.size:g} pt"
    # A bold word split by its hyphen ("de-" then "duction.") is one word, and the rest of it
    # is set in the body's weight: the weight change does not end the paragraph.
    word_split = _ends_hyphenated(prev.text) and line.text.strip()[:1].islower()
    if prev.bold != line.bold and not word_split:
        return "bold changes"
    gap = line.top - prev.bottom
    if gap > 0.5 * max(prev.size, line.size):
        return f"gap of {gap:.1f} pt is more than half the font size"
    if gap < -prev.height:
        return "jumps back up the page (new column)"
    hanging = text_x is not None and _at(line.x0, text_x, prev.size)
    # A centred, all-capital heading that wraps is set solid, and each line is centred, so
    # their x0 differ without being a first-line indent. Only a real wrap counts: the first
    # line ends where a sentence cannot (a comma, a semicolon, a hyphen, a connective). Two
    # distinct stacked headings ("DEPARTMENT OF THE TREASURY" / "INTERNAL REVENUE SERVICE")
    # stay apart.
    centered_caps = (prev.text.strip().isupper() and line.text.strip().isupper()
                     and abs((prev.x0 + prev.x1) / 2 - (line.x0 + line.x1) / 2) <= prev.size
                     and gap <= 0.25 * max(prev.size, line.size)
                     and _ends_mid_phrase(prev.text))
    carried = (item and line.text.strip()[:1].islower()
               and -prev.height < gap <= 0.5 * prev.size
               and line.x0 < prev.x1 and prev.x0 < line.x1)
    if (not hanging and not carried and not centered_caps
            and line.top >= prev.top + 0.5 * prev.height
            and line.x0 - prev.x0 > 0.8 * max(prev.size, line.size)
            and not _wraps_entry(prev, line)):
        return "first-line indent"
    if starts is None:
        starts = LIST_MARKER.match(line.text) is not None
    if starts:
        return "starts with a list marker"
    return None


def make_blocks(lines: list[Line], counts: Counter[tuple[int, float]] | None = None,
                index: bool = False) -> list[Block]:
    """Group lines into blocks. A line that starts with a list marker begins a block; whether
    that block is a list item is decided afterwards, from the blocks around it. `counts` is
    the document's hanging indents (see _wrap_offsets); by default this page's own. On an
    index page (`index`) each entry is a block of its own, and the entries are items."""
    if counts is None:
        counts = _wrap_offsets(lines)
    labels: dict[int, str] = {}
    members: set[int] = set()
    if not index:
        lines, labels, members = worksheet_rows(lines)
    blocks: list[Block] = []
    prev_text = ""
    row_open = False  # the block is a worksheet line item, and its band goes on
    held: Block | None = None  # a callout label that fell inside a word split by its hyphen
    for pos, line in enumerate(lines):
        if not line.text.strip():
            continue
        if (held is None and blocks and CALLOUT_LABEL.match(line.text.strip())
                and _ends_hyphenated(blocks[-1].lines[-1].text) and pos + 1 < len(lines)
                and lines[pos + 1].text.strip()[:1].islower()):
            held = Block([line], why="a callout label between a hyphenated line and its word: "
                          "set after the paragraph")
            continue
        if id(line) in labels and not labels[id(line)]:
            blocks.append(Block([line], row=True,
                                why="worksheet row: its letter, text and answer on one paragraph"))
            row_open = True
            prev_text = line.text
            continue
        if id(line) in labels:
            label = labels[id(line)]
            blocks.append(Block([line], label=label, why="worksheet line number" if label.isdigit()
                                else "worksheet sub-line: a lettered item of the line above"))
            row_open = True
            prev_text = line.text
            continue
        if row_open and id(line) in members and line.text.strip()[:1] not in WORKSHEET_SUB_START:
            blocks[-1].lines.append(line)
            prev_text = line.text
            continue
        row_open = False
        marker = marker_of(line.text, prev_text)
        prev_text = line.text
        if blocks:
            head = blocks[-1]
            offset = _text_offset(head.first.x0, counts) if head.marker else None
            text_x = head.first.x0 + offset if offset is not None else None
            # A bare number ("519.") with no words after it continues the sentence above it.
            starts = marker is not None and bool(line.text.strip()[len(marker.text):].strip())
            reason = break_reason(head.lines[-1], line, starts=starts,
                                  text_x=text_x, item=head.marker is not None)
            if reason is None and head.row:
                reason = "ends the worksheet row"
            if index and reason in ("first-line indent", "bold changes") \
                    and _carries_on(head.lines[-1], line):
                reason = None  # a wrapped index entry: a hanging indent, or a bracket in roman type
            if reason is None and index and not _wraps_entry(head.lines[-1], line) \
                    and _entry_starts(head.lines[-1], line, lines):
                reason = "a new index entry"
            if reason is None and _paragraph_ends(head.lines[-1], line, lines):
                reason = "a short last line ends the paragraph"
        else:
            reason = "first line of the region"
        if reason is None:
            blocks[-1].lines.append(line)
        else:
            if held is not None:
                blocks.append(held)
                held = None
            blocks.append(Block([line], why=reason, marker=marker))
    if held is not None:
        blocks.append(held)
    for b in blocks:
        if b.label is not None and b.label.isdigit() and len(b.lines) == 1:
            b.label = None  # a number with no text beside it is a paragraph of its own
    if index:
        return _index_items(blocks)
    return _list_items(blocks, counts, lines)


def _column_right(line: Line, lines: Sequence[Line]) -> float:
    """The right edge of the column `line` sits in: the furthest right of the lines beside it."""
    return max([l.x1 for l in lines if l is not line and _shares_column(l, line)] or [line.x1])


def _line_fills(line: Line, lines: Sequence[Line]) -> bool:
    """Whether a line runs to the edge of its column, so that the text went on to the next line
    rather than ending there."""
    return line.x1 >= _column_right(line, lines) - 4 * line.size


def _carries_on(prev: Line, line: Line) -> bool:
    """Whether `line` goes on with `prev` in an index: it opens in lower case or in brackets,
    or `prev` leaves a bracket open ("Estimated tax (See this heading:" / "Underpayment ...)")."""
    return (line.text.strip()[:1] in ("(",) or line.text.strip()[:1].islower()
            or prev.text.count("(") > prev.text.count(")"))


def _entry_starts(prev: Line, line: Line, lines: Sequence[Line]) -> bool:
    """Whether `line` begins a new index entry after `prev`. An entry starts with a capital.
    A lower-case line, or one in brackets, carries the entry on; so does a capital that
    wraps a long title, a line that has not reached the column edge, and does not end the
    entry (no page number, no colon)."""
    if _carries_on(prev, line) or not line.text.strip()[:1].isupper():
        return False
    if INDEX_REFERENCE.search(prev.text) or prev.text.rstrip().endswith(":"):
        return True
    return not _line_fills(prev, lines)


def _paragraph_ends(prev: Line, line: Line, lines: Sequence[Line]) -> bool:
    """Whether a short last line ends the paragraph: a sentence ends it well short of the column
    edge, and the next line starts a new sentence at the same indent. ("…sign the return." is
    set short, then "Nonresident alien…" starts a paragraph.)"""
    if not (prev.text.rstrip().endswith((".", "?", "!")) and line.text.strip()[:1].isupper()):
        return False
    if abs(line.x0 - prev.x0) > 1.0 or not _shares_column(prev, line):
        return False
    return _column_right(prev, lines) - prev.x1 > PARAGRAPH_GAP * prev.size


def _index_items(blocks: list[Block]) -> list[Block]:
    """On an index page every entry is a list item (its sub-entries nest under it, see
    _group_lists). A lone letter or symbol ("A", "Q") is a heading mark, not an entry. So is a
    title: a block set larger than the page's text, or a bold line with no page number or colon
    ("Table of Contents", "Alphabetical Index of Network Providers")."""
    body = Counter(round(b.size, 1) for b in blocks).most_common(1)[0][0] if blocks else 0.0
    for b in blocks:
        if len(re.sub(r"[^\w]", "", b.text)) < 2 or b.first.text.strip()[:1] in BULLET_GLYPHS:
            continue
        if b.size > body + 0.5:
            continue
        labelled = bool(INDEX_REFERENCE.search(b.text) or PAGE_REFERENCE.search(b.text)
                        or b.text.rstrip().endswith(":"))
        if b.bold and not labelled:
            continue
        b.item = True
        b.entry = True
        b.why = "index entry"
    return blocks


# A number this large leads a list only in a run of its own (461. 462.): alone it is a page
# or line reference wrapped to the start of a line ("582 U. S. 449," / "462. Moreover").
MAX_LONE_NUMBER = 99


def _large_number(m: Marker) -> bool:
    return m.kind == "num" and m.value > MAX_LONE_NUMBER


def _legal(m: Marker | None) -> bool:
    """A legal label, parenthesized as printed: "(a)", "(1)", "(A)", "(ii)". A worksheet line
    item has no marker on its block, so it is not one."""
    return m is not None and m.text.startswith("(") and m.text.endswith(")")


def _neighbour_marker(blocks: list[Block], i: int, step: int) -> Marker | None:
    """The list marker of the block one or two places before (step -1) or after (step 1) block i,
    if that block starts with a marker that has words after it."""
    for j in (i + step, i + 2 * step):
        if 0 <= j < len(blocks) and blocks[j].marker is not None:
            m = blocks[j].marker
            if blocks[j].text[len(m.text):].strip():
                return m
    return None


def _resolve_romans(blocks: list[Block]) -> None:
    """A single i, v or x is a roman numeral or a list letter. "(i)" after "(h)" is the letter;
    "(i)" before "(ii)", or "(v)" after "(iv)", is the numeral. Decided by the markers beside it."""
    for i, b in enumerate(blocks):
        m = b.marker
        if m is None or m.kind != "alpha" or m.initial:
            continue
        letter = m.text.strip("().").lower()
        if letter not in ROMAN_VALUES:
            continue
        before, after = _neighbour_marker(blocks, i, -1), _neighbour_marker(blocks, i, 1)
        value = ROMAN_VALUES[letter]
        same_case = before is not None and (before.text.strip("().").isupper()
                                            == m.text.strip("().").isupper())
        if same_case and before.kind == "alpha" and before.value == m.value - 1:
            continue  # "(h)" then "(i)": the letters run on; "(H)" then "(i)" does not
        if (after is not None and after.kind == "roman" and after.value == value + 1) or \
                (before is not None and before.kind == "roman" and before.value == value - 1):
            b.marker = Marker("roman", m.text, _roman(letter))


def _sibling_above(blocks: list[Block], i: int) -> bool:
    """Whether block i is the next legal sibling of an item above it: "(B)" after "(A)", with the
    sub-items of "(A)" (indented under it) between them. Blocks in between must be deeper, and
    the sibling must share the column."""
    b = blocks[i]
    m = b.marker
    if m is None or not _legal(m):
        return False
    x, indent = b.first.x0, HANGING_MIN * b.first.size
    for j in range(i - 1, -1, -1):
        p = blocks[j]
        if p.marker is not None and abs(p.first.x0 - x) <= ALIGN_TOL * b.first.size:
            return (p.item and p.marker.kind == m.kind and p.marker.value == m.value - 1
                    and _shares_column(p.first, b.first))
        if p.first.x0 < x + indent:
            return False  # a block at this level or outside it: no sibling above
    return False


def _continues_chain(blocks: list[Block], chain: list[int], m: Marker) -> bool:
    """Whether marker m continues the run `chain`. After a chained label ("(a)(1)", then "(2)")
    the run goes on at either level: "(b)" follows the "(a)" the "(2)" sits under."""
    if _follows(blocks[chain[-1]].marker, m):
        return True
    recent = [blocks[j].marker for j in chain[-3:]]
    if any(r.inner is not None for r in recent) and any(_follows(r, m) for r in recent):
        return True
    # The outer label stays open for the whole chain: "(a)(1)", "(2)" ... "(4)", then "(b)".
    opened = [k for k, j in enumerate(chain) if blocks[j].marker.inner is not None]
    if not opened:
        return False
    tail = [blocks[j].marker for j in chain[opened[-1]:]]
    outer = tail[0]
    if any(t.kind == outer.kind and _follows(outer, t) for t in tail[1:]):
        return False  # the outer level has moved on: its scope is closed
    return _follows(outer, m)


def _list_items(blocks: list[Block], counts: Counter[tuple[int, float]],
                lines: Sequence[Line] = ()) -> list[Block]:
    """Mark the blocks that are list items, and end each item where its list ends. A marker
    is a list only with list context: it runs with the next or previous block's consecutive
    marker (1. 2. / a. b.), or it is followed by a hanging indent (its wrapped lines sit at
    the item's text x, see _text_offset, right of the marker). Bullet glyphs stand alone. Initials
    ("R. M. Hazen") and section numbers need a run of their own. Inside an item, only lines
    at the item's text x (or a lowercase line carried on directly under it) belong to it."""
    _resolve_romans(blocks)
    for b in blocks:
        if b.label is not None:
            b.item = True  # a worksheet line item: its number is the list's, see worksheet_rows
    # Chains of consecutive markers: each follows the one before it, with at most one other
    # block between (a body paragraph under each numbered heading, a column's fragment).
    chains: list[list[int]] = []
    for i, b in enumerate(blocks):
        m = b.marker
        if m is None or not b.text[len(m.text):].strip():
            continue  # a marker with no words after it is not an item (a stray bullet)
        # The chain it continues: the nearest one that ended within two blocks, so a stray
        # marker in between ("U. S., at 450." reads as an initial) does not break a run.
        for chain in reversed(chains):
            if i - chain[-1] <= 2 and _continues_chain(blocks, chain, m):
                chain.append(i)
                break
        else:
            chains.append([i])
    in_chain = {i: len(chain) for chain in chains for i in chain}
    cands = sorted(in_chain)  # blocks that start with a marker that has words after it
    for i in cands:
        b, m = blocks[i], blocks[i].marker
        run = in_chain[i] >= 2
        offset = _text_offset(b.first.x0, counts)
        hanging = (len(b.lines) >= 2 and offset is not None
                   and _at(b.lines[1].x0, b.first.x0 + offset, b.first.size))
        # "R. M. Hazen" is an initial, never a marker, unless a run of three spells out a
        # sequence (a worksheet's lines A to E); "a. You" needs its run.
        if m.initial and m.text.strip("().").isupper():
            b.item = in_chain[i] >= 3
        elif _large_number(m) and not run:
            b.item = False
        else:
            b.item = m.kind == "bullet" or run or (hanging and not m.initial)
    # Nested lists: a letter indented under an item is its sub-item, and a number that
    # is followed by an item one level deeper (its "a." sub-list) is the item it leads.
    # Repeat until nothing changes: "(a)" leads "(1)", which leads "(A)" only once "(A)" is an
    # item, and a pass in document order sees "(A)" after "(a)".
    for _ in range(len(cands)):
        before = sum(blocks[i].item for i in cands)
        for k, i in enumerate(cands):
            b, m = blocks[i], blocks[i].marker
            if b.item or (m.initial and m.text.strip("().").isupper()) or _large_number(m):
                continue
            indent = HANGING_MIN * b.first.size
            prev = cands[k - 1] if k else None
            nxt = cands[k + 1] if k + 1 < len(cands) else None
            under = (prev is not None and blocks[prev].item and i - prev <= 2
                     and m.kind == "alpha" and b.first.x0 > blocks[prev].first.x0 + indent)
            next_marker = blocks[nxt].marker if nxt is not None else None
            # In legal enumerations an uppercase letter can contain lowercase roman
            # numerals: (A) contains (i), though both are parsed as alpha before context.
            changes_legal_level = (next_marker is not None and m.text.startswith("(")
                                   and next_marker.text.startswith("(")
                                   and m.text[1:2].isupper()
                                   and next_marker.text[1:2].islower()
                                   and next_marker.text[1:2] in "ivx")
            leads = (nxt is not None and (blocks[nxt].item or changes_legal_level) and nxt - i <= 2
                     and (blocks[nxt].marker.kind != m.kind or changes_legal_level)
                     and blocks[nxt].first.x0 > b.first.x0 + indent)
            b.item = under or leads or _sibling_above(blocks, i)
        if sum(blocks[i].item for i in cands) == before:
            break
    for i in cands:
        b = blocks[i]
        if not b.item and b.why == "starts with a list marker":
            b.why = "starts like a list marker, but no list context follows"
    out: list[Block] = []
    for b in blocks:
        if not b.item or b.label is not None:
            out.append(b)  # a worksheet line item is whole: its lines are its text
            continue
        offset = _text_offset(b.first.x0, counts)
        text_x = b.first.x0 + offset if offset is not None else None
        piece = Block([b.lines[0]], why=b.why, marker=b.marker, item=True)
        for line in b.lines[1:]:
            if piece.item and _leaves_item(piece, line, text_x, lines):
                if not piece.text[len(b.marker.text):].strip():
                    piece.item = False  # a marker with no words after it is a paragraph
                out.append(piece)
                piece = Block([line], why="ends the list item: not at the item's text x")
            else:
                piece.lines.append(line)
        out.append(piece)
    out = _join_legal_wraps(out, lines)
    joined: list[Block] = []
    i = 0
    while i < len(out):
        block = out[i]
        if (block.item and block.marker is not None and i + 1 < len(out)
                and not out[i + 1].item):
            nxt = out[i + 1]
            offset = _text_offset(block.first.x0, counts)
            text_x = block.first.x0 + offset if offset is not None else None
            same_baseline = (nxt.first.size == block.lines[-1].size
                             and nxt.first.top <= block.lines[-1].bottom
                             - 0.1 * block.lines[-1].size)
            aligned = text_x is not None and _at(nxt.first.x0, text_x, block.first.size)
            # The body is in the bullet's own column (under its text, not beside it) and is
            # plain text: a bold block of its own on that baseline is a heading, not its body.
            last = block.lines[-1]
            in_column = last.x0 <= nxt.first.x0 < last.x1
            plain = not (nxt.first.bold and not block.first.bold)
            if same_baseline and aligned and in_column and plain:
                joined.append(Block(block.lines + nxt.lines, why=block.why,
                                    marker=block.marker, item=True))
                i += 2
                continue
        joined.append(block)
        i += 1
    return joined


def _opens_legal_item(b: Block) -> bool:
    """Whether the block opens with a printed legal label and a capitalized word: "(c) INITIAL
    MANAGEMENT ORDER. After": an item of its own, never the wrapped end of the item above. A
    citation carried onto the next line ("(a) of this section") reads in lowercase."""
    m = b.marker
    return (m is not None and _legal(m) and m.kind in ("alpha", "num", "roman") and not m.initial
            and b.text[len(m.text):].lstrip()[:1].isupper())


def _join_legal_wraps(blocks: list[Block], lines: Sequence[Line]) -> list[Block]:
    """Join a block that wraps back to the margin under a legal item: "(2) at a place ... of the
    United States," / "States, in any manner ..." is one item, and so is "(1) ... 406 U. S., at"
    / "218. Whether ...". The block must sit left of the label, under a line that ran to the
    column's edge, at the same size, and not be a list item of its own."""
    out: list[Block] = []
    for b in blocks:
        prev = out[-1] if out else None
        if prev is not None and prev.item and not b.item and _legal(prev.marker) and lines \
                and not _opens_legal_item(b):
            last, line = prev.lines[-1], b.first
            gap = line.top - last.bottom
            under = (-last.height < gap <= 0.5 * last.size
                     and line.x0 < last.x1 and last.x0 < line.x1)
            if (under and line.x0 < prev.first.x0 and line.bold == last.bold
                    and abs(line.size - last.size) < 0.5 and _line_fills(last, lines)):
                prev.lines.extend(b.lines)
                continue
        out.append(b)
    return out


# A document is a legal text when this many of its blocks are items with a printed legal label
LEGAL_DOCUMENT_ITEMS = 30


def _promote_legal_labels(page_blocks: list[tuple]) -> None:
    """In a legal text (rules, statutes: hundreds of "(a)", "(1)", "(A)", "(ii)" items), a block
    that opens with a printed legal label and a word is an item even when it stands alone on its
    page or in its column, with no run of labels beside it to show it: the first "(c)" after a
    page break, or "(a) REAL PARTY IN INTEREST." over its "(1)". Documents with few legal items
    are left to the context rules of _list_items."""
    pool = [b for entry in page_blocks for b in entry[1]]
    if sum(1 for b in pool if b.item and _legal(b.marker)) < LEGAL_DOCUMENT_ITEMS:
        return
    for b in pool:
        m = b.marker
        if (b.item or m is None or not _legal(m) or m.initial or b.label is not None
                or m.kind not in ("alpha", "num", "roman") or _large_number(m)
                or not _opens_legal_item(b)):
            continue
        b.item = True
        b.why = "starts with a printed legal label in a legal text"


def _continuable(b: Block) -> bool:
    """A legal item with words after its label, numbered or lettered (not a roman or initial)."""
    m = b.marker
    return (_legal(m) and m.kind in ("alpha", "num") and not m.initial
            and bool(b.text[len(m.text):].strip()))


def _roman_label(m: Marker) -> int | None:
    """The value of a parenthesized lowercase roman label, or None. A lone "(i)" last on its
    page was never confirmed as a numeral by a "(ii)" after it, so it is still read as a letter."""
    if not m.text.startswith("(") or m.initial:
        return None
    if m.kind == "roman":
        return m.value
    return 1 if m.kind == "alpha" and m.text == "(i)" else None


def _continue_roman_items(page_blocks: list[tuple]) -> None:
    """A page can open with the next roman subitem of a list from the page before: "(i)" ends
    one page and "(ii)" starts the next. The sequence context is across the page break, so a
    parenthesized roman label that follows the previous page's last block, itself a list item
    with the previous roman label, is an item. Without that item before it, it stays a paragraph."""
    for prev, nxt in zip(page_blocks, page_blocks[1:]):
        if nxt[0].number != prev[0].number + 1 or not prev[1] or not nxt[1]:
            continue
        tail, head = prev[1][-1], nxt[1][0]
        if (tail.item and head.marker is not None and tail.marker is not None
                and head.marker.kind == "roman" and head.marker.text.startswith("(")
                and head.text[len(head.marker.text):].strip()
                and _roman_label(tail.marker) == head.marker.value - 1):
            head.item = True


def _link_pages(page_blocks: list[tuple]) -> None:
    """Continue a legal run across a page break: "(a)" at the foot of one page and "(b)" at the
    head of the next are one list, as they would be on one page. Only the last legal label of
    a page and the first item at its indent on the next are compared: the same kind, the next
    value. Sub-items at the top of the next page continue the sub-list, not this one, so they
    are skipped. Anything else is left as it was."""
    for prev, nxt in zip(page_blocks, page_blocks[1:]):
        if nxt[0].number != prev[0].number + 1:
            continue
        tail = next((b for b in reversed(prev[1]) if _continuable(b)), None)
        if tail is None:
            continue
        head = next((b for b in nxt[1] if _continuable(b)
                     and abs(b.first.x0 - tail.first.x0) <= ALIGN_TOL * b.first.size), None)
        if head is None:
            continue
        t, h = tail.marker, head.marker
        if t.kind != h.kind or h.value != t.value + 1:
            continue
        if t.kind == "alpha" and t.text.strip("().").isupper() != h.text.strip("().").isupper():
            continue
        tail.item = head.item = True
        tail.why = head.why = "continues a list across the page break"


def _join_banner_stacks(blocks: list[Block]) -> list[Block]:
    """Join the lines of a page-top banner that wraps onto several lines: "PSYCHIATRIC NURSE"
    over "PRACTITIONER (continued)" is one banner, so one breadcrumb. Only bold banners at the
    top of the column, one directly above a "(continued)" banner of the same size, are joined;
    a text block whose line breaks differently (an indent) would otherwise split the banner."""
    blocks = list(blocks)
    merged = True
    while merged:
        merged = False
        for i in range(len(blocks) - 1):
            top, nxt = blocks[i], blocks[i + 1]
            if i and not (blocks[i - 1].bold and CONTINUED.search(blocks[i - 1].text)):
                break  # the banner stack starts at the top of the column
            if not (top.bold and nxt.bold and CONTINUED.search(nxt.text)
                    and not CONTINUED.search(top.text) and top.size == nxt.size):
                continue
            gap = nxt.first.top - top.lines[-1].bottom
            if not (-top.lines[-1].height < gap <= 0.5 * top.size
                    and top.bbox[0] < nxt.bbox[2] and nxt.bbox[0] < top.bbox[2]):
                continue
            blocks[i:i + 2] = [Block(top.lines + nxt.lines, why=top.why)]
            merged = True
            break
    return blocks


def attach_continued(blocks: list[Block], artifacts: list[Line]) -> list[Block]:
    """Give a "(continued)" set on its own line back to the heading right above it: the
    previous block (a centered suffix reads as an indent and breaks the block), or a
    running-header line already taken out as an artifact."""
    out: list[Block] = []
    for block in blocks:
        if not BARE_CONTINUED.match(block.text):
            out.append(block)
            continue
        first = block.first

        def above(l: Line) -> bool:
            return (abs(l.size - first.size) <= 0.5 and l.bold == first.bold
                    and -l.height < first.top - l.bottom <= 0.5 * l.size
                    and l.x0 < first.x1 and first.x0 < l.x1)

        if out and above(out[-1].lines[-1]):
            out[-1].lines.extend(block.lines)
        else:
            head = [l for l in artifacts if above(l)]
            out.append(Block(head[-1:] + block.lines))
    # After the bare "(continued)" lines have joined their banners, so each banner is whole.
    return _join_banner_stacks(out)


# --- classification ------------------------------------------------------------------

def body_size(pages: Iterable[PageContent]) -> float:
    sizes: Counter[float] = Counter()
    for page in pages:
        for line in page.lines:
            sizes[line.size] += len(line.text)
    return sizes.most_common(1)[0][0] if sizes else 10.0


def _has_row_twin(block: Block, blocks: list[Block]) -> bool:
    """Another block in the same style right beside this one on the same row: a grid of
    names or labels (e.g. a paper's author list), not a heading. Blocks further apart
    than TWIN_GAP font sizes are in separate columns (directory listings) and don't
    count."""
    top, bottom = block.bbox[1], block.bbox[3]
    for other in blocks:
        if other is block or other.size != block.size or other.bold != block.bold:
            continue
        o = other.bbox
        gap = max(o[0] - block.bbox[2], block.bbox[0] - o[2])
        if gap > TWIN_GAP * block.size:
            continue
        # The row is the line a name sits on: a name joined with a second line ("(F)") does not
        # move the row of the names beside it.
        first = other.first
        if min(bottom, first.bottom) - max(top, first.top) > 0.5 * (bottom - top):
            return True
    return False


def _continues(block: Block, nxt: Block) -> bool:
    """Whether `nxt` is set directly under `block`, in the same column, close enough to go on
    with it: a gap under half the font size and horizontal overlap."""
    last = block.lines[-1]
    gap = nxt.first.top - last.bottom
    return (-last.height < gap <= 0.5 * last.size
            and nxt.first.x0 < last.x1 and last.x0 < nxt.first.x1)


# How far, in font sizes, regular text may start from the end of the bold phrase it continues
RUN_IN_GAP = 1.5


def _runs_in(block: Block, nxt: Block, blocks: list[Block]) -> bool:
    """Whether the regular text of `nxt` goes on from the bold phrase that ends `block`, with no
    column gutter between them. It starts right after the phrase on its line (a gap under
    RUN_IN_GAP font sizes), or it is the next line of the same column, which proves a lead-in
    only when the phrase runs to the column's edge and wraps ("Trump account and new Form" /
    "4547. Recent ..."). A short bold line with body text under it is a heading."""
    lead, text = block.lines[-1], nxt.first
    if text.x0 < lead.x1 and lead.x0 < text.x1:
        return _fills_line(block, blocks)
    return -0.5 * lead.size <= text.x0 - lead.x1 <= RUN_IN_GAP * lead.size


def _is_fragment(block: Block, blocks: list[Block]) -> str | None:
    """Why this block is part of a sentence rather than a heading: it ends in a line-end
    hyphen (its word goes on in the next line), it reads as a sentence (a lower-case modal
    verb and no full stop: "Employers can register to use"), or the block right under it, in
    the same column, starts in lowercase or with a bracket (a bold lead-in or a split word:
    "Getting tax forms and publica" / "tions. Go to IRS.gov"). None when it stands on its own."""
    last = block.lines[-1]
    if _ends_hyphenated(last.text):
        return "ends in a hyphenated split: the word goes on below"
    if (any(w in MODALS for w in block.text.split())
            and not block.text.rstrip().endswith((".", "?", "!"))):
        return "a sentence: a modal verb and no full stop, so it goes on below"
    idx = next((k for k, b in enumerate(blocks) if b is block), None)
    if idx is None or idx + 1 >= len(blocks):
        return None
    nxt = blocks[idx + 1]
    if (block.bold and not nxt.bold and nxt.first.size == last.size
            and not block.text.rstrip().endswith(TERMINAL)
            and nxt.first.top <= last.bottom - 0.1 * last.size
            and _runs_in(block, nxt, blocks)):
        return "regular text continues on the same baseline: a run-in lead, not a heading"
    if not _continues(block, nxt):
        return None
    head = blocks[idx + 1].first.text.strip()[:1]
    if (is_contents_entry(blocks[idx + 1].text) and not block.text.rstrip().endswith(TERMINAL)
            and not INDEX_REFERENCE.search(block.text)
            and (head.islower() or _fills_line(block, blocks))):
        return "a wrapped index entry: its page number is on the line below"
    if head.islower():
        return "the next line goes on in lowercase: a run-in lead or a split sentence"
    if head == "(" and nxt_word(blocks[idx + 1]):
        return "the next line opens with a bracket: a run-in lead or a split name"
    return None


def _index_evidence(block: Block, blocks: list[Block]) -> str | None:
    """Why a candidate that ends in a colon is an index entry rather than a heading, or None.
    A label such as "Requirements:" or "Detailed Budget Estimates by Agency:" stays a heading.
    Evidence: its indented sub-entries end in page references ("Emergency Fund ....1201"), or
    the page is an index (many of its lines end in page references)."""
    idx = next((k for k, b in enumerate(blocks) if b is block), None)
    if idx is not None and idx + 1 < len(blocks):
        nxt = blocks[idx + 1]
        if (nxt.first.x0 > block.first.x0 + HANGING_MIN * block.size
                and PAGE_REFERENCE.search(nxt.text)):
            return "its indented sub-entries end in page references"
    refs = sum(1 for b in blocks if PAGE_REFERENCE.search(b.text))
    if refs >= INDEX_PAGE_MIN and refs >= INDEX_PAGE_SHARE * len(blocks):
        return "the page is an index: many of its lines end in page references"
    return None


def _continues_label(block: Block, under: Block, blocks: list[Block]) -> bool:
    """Whether `under` is the second line of the same short label ("Sign" over "Here"): a
    one- or two-word line in the same style, set right under it, with the smaller type of a
    form row beside them ("Signature of" and "U.S. person"). A heading over a heading has none."""
    gap = under.first.top - block.lines[-1].bottom
    if not (len(under.text.split()) <= 2 and under.size == block.size and under.bold == block.bold
            and -block.size < gap <= block.size):
        return False
    top, bottom = block.bbox[1], block.bbox[3]
    return any(b is not block and b.size < block.size - 1.0 and b.bbox[0] >= block.bbox[2]
               and min(b.bbox[3], bottom) - max(b.bbox[1], top) > 0 for b in blocks)


def _is_form_label(block: Block, body: float, ruled: Sequence[BBox], blocks: list[Block]) -> bool:
    """A one- or two-word label in small type, inside or just beside a ruled form area ("or",
    "Sign", "Here" on a tax form), with no body text under it. A title set in a ruled box is
    large, and a question with an answer under it is body text: both stay as they are."""
    slack = 1.5 * block.size
    if not (len(block.text.split()) <= 2 and block.size < 1.5 * body):
        return False
    box = next((box for box in ruled if _inside(block.bbox, box, slack=slack)), None)
    if box is None:
        return False
    idx = next((k for k, b in enumerate(blocks) if b is block), None)
    if idx is None or idx + 1 >= len(blocks):
        return True
    # Only what is set inside the same box counts as under the label: a heading below the box
    # is the next section's, not the label's.
    under = next((b for b in blocks[idx + 1:idx + 6] if b.first.top >= block.bbox[1]
                  and b.first.top < box[3]
                  and b.first.x0 < block.bbox[2] and block.bbox[0] < b.bbox[2]), None)
    if under is None:
        return True  # nothing set under it, in its column
    if under.size >= body * HEADING_SCALE or (under.bold and under.size >= body - 0.5):
        if not _continues_label(block, under, blocks):
            return False  # a heading under it: a section label of a directory, not a form label
    gap = under.first.top - block.lines[-1].bottom
    return not (-block.size < gap <= 2 * block.size and len(under.text.split()) > 3
                and under.size >= body - 0.5)  # body text right under it stays body text


def _is_column_label(block: Block, blocks: list[Block]) -> bool:
    """A one- or two-word label set in light type on the same row as a larger block, but not under
    it: a column header ("Page" beside "TABLE OF CONTENTS"), not a heading of its own. A bold
    label is a heading, whatever is beside it."""
    if len(block.text.split()) > 2 or block.bold:
        return False
    top, bottom = block.bbox[1], block.bbox[3]
    for other in blocks:
        if other is block or other.size < block.size + 1.0:
            continue
        o = other.bbox
        if min(bottom, o[3]) - max(top, o[1]) <= 0.5 * (bottom - top):
            continue  # not on the same row
        if o[2] <= block.bbox[0] or o[0] >= block.bbox[2]:
            return True
    return False


def _is_checklist_label(block: Block, body: float, blocks: list[Block]) -> bool:
    """A short bold label at body size with a bare number a few lines above or below it, in the
    same column: the column header of a checklist ("Publication" over "501") or its last label
    ("Schedule A (Form 1040)" after "970"). Such a label names the numbers, it is not a heading.
    A bold heading in larger type, or with no number beside it, is not affected."""
    if not (block.bold and body - 0.5 <= block.size < body * HEADING_SCALE
            and len(block.text.split()) <= 4):
        return False
    top, bottom = block.bbox[1], block.bbox[3]
    reach = 3 * block.size
    for other in blocks:
        if other is block or not other.text.strip().isdigit():
            continue
        o = other.bbox
        if min(block.bbox[2], o[2]) - max(block.bbox[0], o[0]) <= 0:
            continue  # not in the same column
        if max(o[1] - bottom, top - o[3]) <= reach:
            return True
    return False


STEP_LABEL = re.compile(r"^Step\s+[0-9]+:\s")


def _is_form_step_label(block: Block, blocks: list[Block]) -> bool:
    """A bold "Step N:" lead-in of a form section, set in a narrow left column so that its title
    wraps onto several lines ("Step 1:" / "Enter" / "Personal" / "Information" on the W-4), with
    the form's instructions beside it. Its line count alone does not make it body text. A run-in
    sentence whose text goes on in regular type is not bold all through, so it stays as it is."""
    if not (block.bold and len(block.lines) <= 5 and STEP_LABEL.match(block.text)):
        return False
    top, bottom = block.bbox[1], block.bbox[3]
    return any(b is not block and b.bbox[0] >= block.bbox[2] and b.bbox[1] < bottom
               and b.bbox[3] > top for b in blocks)


NUMBERED_CAPS = re.compile(r"^\d{1,2}\.\s+[A-Z][A-Z ,&'-]+$")
NUMBERED_CAPS_SCALE = 0.8  # of the body size
STACKED_TITLE_SCALE = 1.5  # a part title is set at least this much larger than the body text
STACKED_TITLE_LINES = 8
STACKED_TITLE_WORDS = 3  # words per line, on average: a title wraps in a narrow column, prose does not


def _is_stacked_title(block: Block, body: float) -> bool:
    """A title set large in a narrow column, so that it runs over many short lines ("Standard /
    Deduction, / Itemized / Deductions, and / Other / Deductions" under "Part Three."). Display
    type that big is a title, not a paragraph; prose would not be set in lines of a word or two."""
    if block.size < body * STACKED_TITLE_SCALE or len(block.lines) > STACKED_TITLE_LINES:
        return False
    if len(block.text) > HEADING_MAX_CHARS or any(l.size != block.size for l in block.lines):
        return False
    return len(block.text.split()) <= STACKED_TITLE_WORDS * len(block.lines)


def _is_standalone_bold_sentence(block: Block, blocks: list[Block]) -> bool:
    """A subheading that is one bold sentence ("Ways to check on the status of your refund."):
    the whole block is bold, and the block under it is set in the regular weight, apart from it.
    A bold lead-in that runs on into its paragraph shares a line with regular type, so its line
    is not bold and the block is not either; a bold item of a list or a sentence that goes on
    below is not a subheading."""
    text = block.text.strip()
    if (not text.endswith(".") or block.item or block.marker is not None or block.entry
            or len(block.lines) > 2 or not text[:1].isupper() or len(text.split()) < 3
            or re.search(r"[.!?]\s", text) or _fills_line(block, blocks)):
        return False
    idx = next((k for k, b in enumerate(blocks) if b is block), None)
    if idx is None or idx + 1 >= len(blocks):
        return False
    under = blocks[idx + 1]
    head = under.first.text.strip()[:1]
    return (not any(l.bold for l in under.lines) and under.size >= block.size - 0.5
            and bool(head) and not head.islower()
            and under.first.top >= block.lines[-1].top
            and under.first.x0 < block.bbox[2] and block.bbox[0] < under.first.x1)


def _is_centred_caps(block: Block, body: float, blocks: list[Block], ruled: Sequence[BBox]) -> bool:
    """A title in capitals on one line at about body size, centred on the text of its page ("AERO-
    NAUTIC SYMBOLS" over a symbols table): a section title, not a paragraph. A line in a ruled box
    is a label of the box, not a title."""
    if len(block.lines) != 1 or len(block.text.split()) < 2 or len(block.text) > BOLD_HEADING_MAX_CHARS:
        return False
    # A numbered title ("1. FUNDAMENTAL AND DERIVED UNITS") is set a size under the title of the
    # page, and the body size of a document is the size of its long lines, so it may be smaller.
    floor = body * NUMBERED_CAPS_SCALE if NUMBERED_CAPS.match(block.text.strip()) else body - 0.5
    if block.size < floor or not block.text.isupper() or any(_inside(block.bbox, box) for box in ruled):
        return False
    x0 = min(b.bbox[0] for b in blocks)
    x1 = max(b.bbox[2] for b in blocks)
    return abs((block.bbox[0] + block.bbox[2]) - (x0 + x1)) / 2 <= CENTRE_TOL


def _ocr_noise(block: Block) -> str | None:
    for line in block.lines:
        if line.ocr and (reason := ocr_noise_reason(line.text, line.unicode_errors)):
            return reason
    return None


def _heading_style(block: Block, body: float, blocks: list[Block], ruled: Sequence[BBox],
                   fragments: bool) -> tuple[tuple[float, bool] | None, str]:
    """The heading decision without its sentence check when `fragments` is False. The
    checks that need the blocks around the candidate are made here, so a candidate that a
    wrapped-heading join would complete is judged in the same context."""
    text = block.text
    if reason := _ocr_noise(block):
        return None, reason
    if block.label is not None:
        return None, "a worksheet line number: a list item, not a heading"
    if (len(block.lines) > 3 and not _is_form_step_label(block, blocks)
            and not _is_stacked_title(block, body)):
        return None, "more than 3 lines"
    if not text:
        return None, "no text"
    if block.entry:
        return None, "a wrapped index entry: its page number ends it"
    if text.lstrip()[:1] in BULLET_GLYPHS:
        return None, "starts with a bullet"
    index_letter = _is_index_letter(block, blocks)
    if not index_letter and len(re.sub(r"[^\w]", "", text)) < 2:
        return None, "a single character or symbol"
    if not index_letter and ROMAN_ONLY.match(text.strip()):
        return None, "a lone roman numeral (a folio or a list letter)"
    if not any(c.isalpha() for c in text):
        return None, "a number alone (a folio, a form number or a logo numeral)"
    if CALLOUT_LABEL.match(text.strip()):
        return None, "a callout label (TIP, CAUTION...): a note, not a heading"
    if fragments and (why := _is_fragment(block, blocks)) is not None:
        display_title = (block.bold and 1 < len(block.lines) <= 3
                         and block.size >= 2 * body and len(text) <= HEADING_MAX_CHARS)
        if not display_title:
            return None, why
    if DOT_LEADER.search(text):
        return None, "dot leaders: an index or table of contents entry"
    if CAPTION_BLOCK.match(text.lstrip()) or CAPTION_TITLE.match(text.lstrip()):
        # A caption at heading size is still a caption; it must not shift the heading levels
        return None, "a caption: starts with Figure, Table or Chart and a number"
    if text.endswith(":") and (why := _index_evidence(block, blocks)) is not None:
        return None, f"ends with a colon and {why}"
    if _has_row_twin(block, blocks):
        return None, "same style beside it on the row (a grid of names or labels)"
    if _is_form_label(block, body, ruled, blocks):
        return None, "a short label inside a ruled form area"
    if _is_column_label(block, blocks):
        return None, "a lone column header beside a larger heading"
    if _is_checklist_label(block, body, blocks):
        return None, "a label of a checklist: the numbers in its column name it, not a heading"
    if block.size >= body * HEADING_SCALE and len(text) <= HEADING_MAX_CHARS:
        return (block.size, block.bold), f"{block.size:g} pt is {block.size / body:.2f}× body text ({body:g} pt)"
    if (block.bold and block.size >= body - 0.5 and len(text) <= BOLD_HEADING_MAX_CHARS
            and (not text.endswith((".", ",", ";")) or _is_standalone_bold_sentence(block, blocks))):
        if block.size < body and not text.isupper():  # capitals are a section title, not an entry
            return None, f"bold but smaller than body text ({block.size:g} pt): an index entry"
        return (block.size, True), f"bold, short, at body size ({block.size:g} pt)"
    if _is_centred_caps(block, body, blocks, ruled):
        return (block.size, block.bold), f"one centred line of capitals at body size ({block.size:g} pt)"
    if block.size >= body * HEADING_SCALE:
        return None, f"longer than {HEADING_MAX_CHARS} characters"
    if block.bold and block.size >= body - 0.5:
        return None, f"bold but longer than {BOLD_HEADING_MAX_CHARS} characters or ends with punctuation"
    return None, f"{block.size:g} pt is body text ({body:g} pt)"


def heading_decision(block: Block, body: float, blocks: list[Block],
                     ruled: Sequence[BBox] = ()) -> tuple[tuple[float, bool] | None, str]:
    """(style, why): the (size, bold) style if this block looks like a heading, else None,
    and the reason either way. `ruled` are the boxes of ruled form areas on the page."""
    return _heading_style(block, body, blocks, ruled, fragments=True)


def heading_style(block: Block, body: float, blocks: list[Block],
                  ruled: Sequence[BBox] = ()) -> tuple[float, bool] | None:
    """(size, bold) if this block looks like a heading, else None."""
    return heading_decision(block, body, blocks, ruled)[0]


def nxt_word(block: Block) -> bool:
    """Whether a block that opens with a bracket goes on in words ("(ATIN)", "(F)") rather
    than a number ("(877) 276-9637" is a phone number, a line of its own)."""
    return block.first.text.strip()[1:2].isalpha()


INDEX_LINE_SHARE = 0.4  # on an index page, this share of the lines end in page numbers
INDEX_PAGE_LINES = 10  # and at least this many lines do: a short page of figures is not one
# An index line ends in a page number of two or more digits ("Losses 23", "Tax 62-66, 76")
INDEX_LINE = re.compile(r"^[A-Za-z][^()]*\s\d{2}[\d,\s–-]*$")


def _is_index_lines(lines: Sequence[Line]) -> bool:
    """Whether a page is an index, by its lines: most end in page numbers, with or without
    dot leaders ("Losses 23", "Emergency Fund ....1201")."""
    refs = sum(1 for l in lines if INDEX_LINE.search(l.text.strip())
               or PAGE_REFERENCE.search(l.text))
    return refs >= INDEX_PAGE_LINES and refs >= INDEX_LINE_SHARE * len(lines)


def _index_page(blocks: list[Block]) -> bool:
    """Whether the blocks are an index: many of them end in page numbers (see _index_evidence)."""
    refs = sum(1 for b in blocks if PAGE_REFERENCE.search(b.text) or ENTRY_REFERENCE.search(b.text))
    return refs >= INDEX_PAGE_MIN and refs >= INDEX_PAGE_SHARE * len(blocks)


def _is_index_letter(block: Block, blocks: list[Block]) -> bool:
    """Whether the block is a section letter of an index ("Q", "R"): a lone capital set larger
    than the index entries on its page. A single character is never a heading elsewhere, but
    on an index the entries are the smaller text, so the letter is a heading."""
    if not re.fullmatch(r"[A-Z]", block.text.strip()) or not _index_page(blocks):
        return False
    entry_sizes = [b.size for b in blocks
                   if PAGE_REFERENCE.search(b.text) or ENTRY_REFERENCE.search(b.text)]
    return bool(entry_sizes) and block.size > max(entry_sizes)


def _fills_line(block: Block, blocks: list[Block]) -> bool:
    """Whether the block's last line runs to the right edge of its column (the widest block that
    sits beside it), so that the text went on to a next line rather than ending there."""
    right = max([b.bbox[2] for b in blocks if b is not block
                 and b.bbox[0] < block.bbox[2] and b.bbox[2] > block.bbox[0]] or [block.bbox[2]])
    return block.lines[-1].x1 >= right - 4 * block.size


def _wrap_kind(top: Block, nxt: Block, body: float, blocks: list[Block],
               ruled: Sequence[BBox], indexy: bool) -> str | None:
    """How `nxt` completes the heading candidate `top`, so that the two are one unit: "index"
    for a wrapped index entry and its page number ("Telecommunications Relay Services Fund,
    Federal Communications" / "Commission 1163"), "style" for a name or title set on two lines
    in the same style ("Felix Tacoronte, Carmen L, MD" / "(F)"), or None. A run-in lead in
    another style is not joined: heading_decision demotes it."""
    if len(top.lines) + len(nxt.lines) > 3 or not _continues(top, nxt):
        return None
    if DOT_LEADER.search(nxt.text) or is_contents_entry(nxt.text):
        return None  # a contents entry: its own path (see reflow.leaders)
    if not _fills_line(top, blocks) or _heading_style(top, body, blocks, ruled, False)[0] is None:
        return None
    if (indexy and top.size <= body + 0.5 and not top.text.rstrip().endswith(TERMINAL)
            and len(nxt.text.split()) <= 4
            and ENTRY_REFERENCE.search(nxt.text) and not re.search(r"\(\s*cont", top.text, re.I)):
        return "index"
    head = nxt.first.text.strip()[:1]
    if nxt.size == top.size and nxt.bold == top.bold and (head.islower() or (head == "(" and nxt_word(nxt))):
        return "style"
    if _is_title_line(top, nxt):
        return "title"
    return None


def _is_title_line(top: Block, nxt: Block) -> bool:
    """Whether `nxt` is the second line of a centred title whose text layer starts it with a
    stray dash ("- CURVE OF A VIBRATING CANTILEVER BEAM" under "EFFECT OF ... ELASTIC"): the same
    style, and both lines centred on one axis."""
    if nxt.size != top.size or nxt.bold != top.bold or not TITLE_DASH.match(nxt.first.text):
        return False
    return abs((top.bbox[0] + top.bbox[2]) - (nxt.bbox[0] + nxt.bbox[2])) / 2 <= CENTRE_TOL
CHAPTER_NUMERAL = re.compile(r"^\d{1,2}\.$")  # a chapter number set alone on its line: "10."


def _numeral_joins(top: Block, nxt: Block, body: float, blocks: list[Block],
                   ruled: Sequence[BBox]) -> bool:
    """Whether `top` is a chapter numeral set alone above the title `nxt` that starts at the same
    left edge ("10." over "Standard Deduction"): the two are one heading. The numeral is set in
    display type and the title sits under it within a line of the numeral. A list number hangs
    to the left of its text and so never overlaps it; a bare number with no title is no heading."""
    if len(top.lines) != 1 or not CHAPTER_NUMERAL.match(top.text.strip()):
        return False
    if top.size < body * HEADING_SCALE:
        return False
    gap = nxt.first.top - top.lines[-1].bottom
    if not 0 <= gap <= top.size:
        return False
    if not (nxt.first.x0 < top.lines[-1].x1 and top.first.x0 < nxt.first.x1):
        return False
    return _heading_style(nxt, body, blocks, ruled, False)[0] is not None


def join_wrapped_headings(blocks: list[Block], body: float,
                          ruled: Sequence[BBox] = ()) -> list[Block]:
    """Join the blocks that one heading candidate runs into (see _is_wrap). A joined index
    entry is marked as one (Block.entry): its page number ends it, so it is never a heading."""
    blocks = list(blocks)
    indexy = _index_page(blocks)
    i = 0
    while i < len(blocks) - 1:
        top, nxt = blocks[i], blocks[i + 1]
        if i + 2 < len(blocks):
            continuation = blocks[i + 2]
            if _wraps_around_overlay(top, nxt, continuation, body, blocks, ruled):
                blocks[i:i + 3] = [Block(top.lines + continuation.lines, why=top.why), nxt]
                continue
        if _numeral_joins(top, nxt, body, blocks, ruled):
            blocks[i:i + 2] = [Block(top.lines + nxt.lines, why=top.why)]
            continue  # the joined block may take another line
        if (kind := _wrap_kind(top, nxt, body, blocks, ruled, indexy)) is not None:
            lines = nxt.lines
            if kind == "title":  # the stray dash is in the text layer only, not on the page
                lines = [replace(lines[0], text=TITLE_DASH.sub("", lines[0].text, count=1))] + lines[1:]
            blocks[i:i + 2] = [Block(top.lines + lines, why=top.why, entry=kind == "index")]
            continue  # the joined block may take another line
        i += 1
    return blocks


def _wraps_around_overlay(top: Block, overlay: Block, continuation: Block, body: float,
                          blocks: list[Block], ruled: Sequence[BBox]) -> bool:
    """Keep a display heading together when a small, right-aligned label overlaps its wrap."""
    return (
        bool(_heading_style(top, body, blocks, ruled, False)[0])
        and _continues(top, continuation)
        and continuation.size == top.size
        and continuation.bold == top.bold
        and continuation.first.text.strip()[:1].islower()
        and abs(continuation.first.x0 - top.first.x0) <= 3
        and len(overlay.lines) <= 2
        and overlay.text.isupper()
        and len(overlay.text.split()) <= 3
        and overlay.size <= 0.6 * top.size
        and overlay.first.x0 > top.first.x0 + (top.bbox[2] - top.bbox[0]) / 2
        and min(top.bbox[3], overlay.bbox[3]) > max(top.bbox[1], overlay.bbox[1])
    )


HEADING_ROLES = [Role.H1, Role.H2, Role.H3, Role.H4, Role.H5, Role.H6]
# A heading style gets its own level only if this share of headings (and at least 2)
# use it; one-off cover text and decorative numbers would otherwise take the top levels.
FREQUENT_STYLE = 0.002
# The share is capped at this many uses. Without the cap, a large document needs more uses of a
# style than a smaller one to give it a level, so one extra style (18 pt plan names: 96 uses in
# maricopa, 12 in pima) moved every smaller style down a level in one directory and not the other.
FREQUENT_USES = 10
MIN_HEADINGS_FOR_FILTER = 20  # short documents: every style counts


def heading_levels(styles: Counter) -> dict[tuple[float, bool], int]:
    """Map heading styles to levels 2-6 (level 1 is reserved for the document title).
    Frequent styles are ranked larger first, bold before regular at the same size;
    rare styles take the level of the frequent style closest in size."""
    total = sum(styles.values())
    short = total < MIN_HEADINGS_FOR_FILTER
    min_uses = 1 if short else max(2, min(FREQUENT_STYLE * total, FREQUENT_USES))
    # In a short document the largest style, used once, is a display line (a form number such as
    # "W-4"), not a section style. It takes the level nearest its size instead of a level of its own,
    # so the sections under it start at h2 rather than h3.
    display = None
    if short and len(styles) > 1:
        top = min(styles, key=lambda st: (-st[0], not st[1]))
        if styles[top] == 1:
            display = top
    frequent = sorted((st for st, n in styles.items() if n >= min_uses and st != display),
                      key=lambda st: (-st[0], not st[1]))
    levels = {st: min(i + 2, 6) for i, st in enumerate(frequent)}
    for st in styles:
        if st not in levels:
            nearest = min(frequent, key=lambda f: (abs(f[0] - st[0]), f[0] < st[0]),
                          default=None)
            levels[st] = levels[nearest] if nearest else 2
    return levels


def fix_heading_levels(nodes: list[Node]) -> None:
    """No skipped levels (OUT-H-001), with siblings kept level.

    Each heading's current level is its "natural" level. A stack holds the natural levels
    of the open sections; a heading closes every section at its level or deeper, opens
    its own, and its output level is its depth in the stack (h2 at the top, under the
    h1 title). So natural levels 2, 3, 5, 5 come out as h2, h3, h4, h4.
    """
    stack: list[int] = []
    index_level: int | None = None  # the natural level of the nearest "Index" heading
    for node in nodes:
        if node.role not in HEADING_ROLES:
            continue
        if node.role == Role.H1:  # the title, from choose_title
            stack = []
            index_level = None
            continue
        natural = max(HEADING_ROLES.index(node.role) + 1, 2)
        if node.text.strip().lower() == "index":
            index_level = natural
        elif node.attrs.get("index_letter") and index_level is not None:
            # The section letters of an index sit under its heading, one level down at most
            # to the third: the document-wide size ranking puts them with the entries.
            natural = min(index_level + 1, 3)
        while stack and stack[-1] >= natural:
            stack.pop()
        stack.append(natural)
        node.role = HEADING_ROLES[min(len(stack) + 1, 6) - 1]


def choose_title(nodes: list[Node], meta_title: str | None) -> str | None:
    """The document's h1. Use the metadata title if there is one (the renderer prints it);
    otherwise promote the largest heading on the first page that has headings."""
    if meta_title:
        return meta_title
    headings = [n for n in nodes if n.role in HEADING_ROLES]
    if not headings:
        return None
    first_page = headings[0].page
    candidates = [n for n in headings if n.page == first_page
                  and not is_section_heading(n.text)]
    if not candidates:
        return None
    title = max(candidates, key=lambda n: n.attrs.get("font_size", 0))
    title.role = Role.H1
    fix_heading_levels(nodes)  # the headings under the title move up a level
    return title.text


# --- figures ---------------------------------------------------------------------------

UNHELD_WHY = "kept in the text: the table's cells did not hold this line"


def _in_table(line: Line, table: TableData) -> bool:
    """Whether a line is one of the table's cells. A table's box can hold other text (a prose
    line beside a schedule), which stays text; a table with no cell boxes uses its box."""
    if not table.cells:
        return _inside(line.bbox, table.bbox, slack=2)
    # A line split into cells (a row code and its label, a row of figures) overlaps them: most of
    # its box is in cells.
    area = _area(line.bbox)
    return sum(_overlap(line.bbox, cell) for cell in table.cells) >= 0.5 * area


def _inside(inner: BBox, outer: BBox, slack: float = 2.0) -> bool:
    return (inner[0] >= outer[0] - slack and inner[1] >= outer[1] - slack
            and inner[2] <= outer[2] + slack and inner[3] <= outer[3] + slack)


def _area(b: BBox) -> float:
    return max(b[2] - b[0], 0) * max(b[3] - b[1], 0)


# Two images are pieces of one picture when they touch or overlap along a whole side: a collage
# cut on a diagonal is two overlapping image objects with the same top and bottom edges. A gutter
# wider than this between them (a grid of photos) keeps them apart.
PIECE_GAP = 1.0
PIECE_EDGE = 3.0  # their shared edges (top and bottom, or left and right) agree within this


def _pieces(a: BBox, b: BBox) -> bool:
    """Whether two boxes together make one rectangle: they overlap or touch across one axis
    (within PIECE_GAP) and have the same extent along the other (within PIECE_EDGE)."""
    def joined(lo: int, hi: int, plo: int, phi: int) -> bool:
        return (max(a[lo], b[lo]) - min(a[hi], b[hi]) <= PIECE_GAP
                and abs(a[plo] - b[plo]) <= PIECE_EDGE and abs(a[phi] - b[phi]) <= PIECE_EDGE)
    return joined(0, 2, 1, 3) or joined(1, 3, 0, 2)


def _join_pieces(boxes: list[BBox]) -> list[BBox]:
    """Merge the images that are pieces of one rectangular picture (see _pieces) into one box."""
    boxes = list(boxes)
    merged = True
    while merged:
        merged = False
        for i, a in enumerate(boxes):
            j = next((j for j in range(i + 1, len(boxes)) if _pieces(a, boxes[j])), None)
            if j is not None:
                b = boxes.pop(j)
                boxes[i] = (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]))
                merged = True
                break
    return boxes


# Figures that are columns or rows of one picture (a diagram drawn as three side-by-side
# networks) touch along one side and sit within this many body-text sizes of each other on the
# other; they are one figure when one caption sits under all of them, each one under its span.
FIGURE_GUTTER = 3.0
FIGURE_CAPTION_GAP = 2.0


def _figure_groups(figures: Sequence[BBox], captions: Sequence[BBox], body: float) -> list[list[BBox]]:
    """Group the figure boxes that are pieces of one figure (see FIGURE_GUTTER), each group
    sitting above a caption that spans every piece. Other boxes stay alone."""
    def adjacent(a: BBox, b: BBox) -> bool:
        gap_x = max(a[0], b[0]) - min(a[2], b[2])
        gap_y = max(a[1], b[1]) - min(a[3], b[3])
        near = FIGURE_GUTTER * body
        return (gap_x <= 0 and gap_y <= near) or (gap_y <= 0 and gap_x <= near)

    parent = list(range(len(figures)))

    def root(i: int) -> int:
        while parent[i] != i:
            i = parent[i]
        return i

    for i, a in enumerate(figures):
        for j in range(i + 1, len(figures)):
            if adjacent(a, figures[j]):
                parent[root(j)] = root(i)
    components: dict[int, list[BBox]] = {}
    for i, f in enumerate(figures):
        components.setdefault(root(i), []).append(f)
    groups: list[list[BBox]] = []
    for members in components.values():
        bottom = max(m[3] for m in members)
        capped = any(
            0 <= cap[1] - bottom <= FIGURE_CAPTION_GAP * body
            and all(min(cap[2], m[2]) > max(cap[0], m[0]) for m in members)
            for cap in captions)
        if len(members) > 1 and capped:
            groups.append(members)
        else:
            groups.extend([m] for m in members)
    return groups


def figure_boxes(page: PageContent, lines: list[Line], body: float | None = None,
                 why: dict[BBox, str] | None = None,
                 labels: dict[BBox, list[Line]] | None = None) -> list[BBox]:
    """Raster images and vector drawings that look like figures, with the text labels
    next to them (axis labels, legends) folded into the figure's box. `body` is the body
    text size; labels are no larger than it. If `why` is given, it's filled with the reason
    each box counts as a figure, keyed by box. A chart (a drawing with chart marks, see
    chart_marks) that a backdrop gate would reject is accepted; then `labels` gets the lines
    that move into it, keyed by box. Its caption, notes and source stay in the flow."""
    area = page.width * page.height
    boxes = _join_pieces([b for b in page.images
                          if MIN_FIGURE_AREA * area <= _area(b)
                          and (_area(b) < 0.9 * area or page.raster_text.get(b, False))
                          and (b not in page.raster_text or page.raster_text[b])])
    if labels is not None:
        for box in boxes:
            if any(_overlap(box, region) > 0.5 * _area(box)
                   for region in page.raster_text):
                labels[box] = []  # its words stay in the transcript beside its pictures
    for b in boxes:
        if why is not None:
            why[b] = f"raster image, {round(b[2] - b[0])}×{round(b[3] - b[1])} pt"
    for d in page.drawings:
        box = d.bbox
        # Only rules (table lines, underlines): never a picture. Its text stays text,
        # even if the table itself wasn't recognized.
        if d.only_rules or d.paths < MIN_DRAWING_PATHS:
            continue
        if not MIN_DRAWING_AREA * area <= _area(box) < 0.9 * area:
            continue
        inside = [l for l in lines if _inside(l.bbox, box, slack=6)]
        # A backdrop (prose on a shape, or words on solid fills) is text, not a picture, unless
        # the shape has chart marks: repeated bars, dots, wedges or ticks (see extract.chart_marks).
        prose_backdrop = sum(1 for l in inside if len(l.text.strip()) >= PROSE_CHARS) >= PROSE_LINES
        solid_backdrop = (d.fill_only
                          and sum(1 for l in inside if len(l.text.split()) >= 2) >= BACKDROP_WORD_LINES)
        if (prose_backdrop or solid_backdrop) and not d.marks:
            continue  # its text is content and stays text (prose), or a banner (solid fills)
        if sum(_area(l.bbox) for l in inside) < MAX_DRAWING_TEXT * _area(box):
            grown = _with_labels(box, lines, body)
            if d.marks:
                grown = _with_axis_text(grown, lines, [l for l in page.lines if l.rotated], body)
            boxes.append(grown)
            if d.marks and labels is not None and not (prose_backdrop or solid_backdrop):
                # The axis text inside the box moves with it: no text is left only in the picture.
                labels[grown] = _chart_labels(grown, lines)
            if prose_backdrop or solid_backdrop:
                if why is not None:
                    why[grown] = (f"chart: {_mark_text(d.marks)}, {_size_text(grown)}, "
                                  f"not a {'prose' if prose_backdrop else 'solid'} backdrop")
                if labels is not None:
                    labels[grown] = _chart_labels(grown, lines)
            elif why is not None:
                why[grown] = (f"vector drawing of {d.paths} paths ({d.outlines} outlined), "
                              f"{_size_text(grown)}, with outlines, not a solid backdrop")
    return boxes


MARK_WORDS = {"bars": "repeated bars", "dots": "dots of one size",
              "wedges": "wedges sharing a centre", "ticks": "axis ticks"}


def _mark_text(marks: tuple[tuple[str, int], ...]) -> str:
    return " + ".join(f"{n} {MARK_WORDS.get(kind, kind)}" for kind, n in marks)


def _size_text(b: BBox) -> str:
    return f"{round(b[2] - b[0])}×{round(b[3] - b[1])} pt"


# Lines that stay in the text flow when they sit inside a chart: its caption (with the title and
# subtitle set under it, which may be larger), its notes and source (with the lines set directly
# against them: a wrapped note, or a footnote just above). Everything else inside the chart is a label.
CAPTION_KEPT = re.compile(r"^(figure|fig\.|chart|exhibit|image|table)\s+[A-Z]?-?[0-9]+(-[0-9]+)?[a-z]?\s*[.:]",
                          re.I)  # "Figure D-1." too (CAPTION_BLOCK has digits only)
NOTE_KEPT = re.compile(r"^(notes?|sources?)\s*[:.]", re.I)


def _stacked(prev: Line, line: Line, same_size: bool = True) -> bool:
    """Whether `line` is set directly under `prev` (the caller also checks the reverse): a gap
    under half the font size, overlapping columns, and, unless `same_size` is False, the same size."""
    height = prev.bbox[3] - prev.bbox[1]
    gap = line.bbox[1] - prev.bbox[3]
    return (-height < gap <= 0.5 * prev.size and (not same_size or abs(line.size - prev.size) <= 0.5)
            and min(line.bbox[2], prev.bbox[2]) > max(line.bbox[0], prev.bbox[0]))


def _chart_labels(box: BBox, lines: Sequence[Line]) -> list[Line]:
    """The lines inside a chart's box that move into the figure as its labels (its axis names,
    category and value labels). The caption, with the title and subtitle set under it, and the
    notes and source, with the lines set against them, stay in the flow (see CAPTION_KEPT)."""
    inside = sorted((l for l in lines if _inside(l.bbox, box, slack=6)),
                    key=lambda l: (l.bbox[1], l.bbox[0]))
    caption = [l for l in inside if CAPTION_KEPT.match(l.text.strip())]
    notes = [l for l in inside if NOTE_KEPT.match(l.text.strip())]
    grew = True
    while grew:
        grew = False
        for l in inside:
            if any(l is k for k in caption + notes):
                continue
            # A caption's title is often set larger than the caption, so its run ignores size.
            if any(_stacked(k, l, same_size=False) or _stacked(l, k, same_size=False) for k in caption):
                caption.append(l)
            elif any(_stacked(k, l) or _stacked(l, k) for k in notes):
                notes.append(l)
            else:
                continue
            grew = True
    return [l for l in inside if not any(l is k for k in caption + notes)]


def _with_labels(box: BBox, lines: list[Line], body: float | None = None) -> BBox:
    """Grow a vector figure's box to take in nearby short labels (axis names, arrows).
    Distances are measured from the drawing itself, never from the grown box, so the
    box can't chain through a column of short lines (phone numbers, "Language: ...")."""
    x0, top, x1, bottom = box
    for line in lines:
        text = line.text.strip()
        if len(text) > LABEL_MAX_CHARS or CAPTION.match(text):
            continue
        if body is not None and line.size > body:
            continue
        l = line.bbox
        dx = max(box[0] - l[2], l[0] - box[2], 0)
        dy = max(box[1] - l[3], l[1] - box[3], 0)
        if dx <= LABEL_DISTANCE and dy <= LABEL_DISTANCE:
            x0, top, x1, bottom = min(x0, l[0]), min(top, l[1]), max(x1, l[2]), max(bottom, l[3])
    return (x0, top, x1, bottom)


AXIS_PAD = 2.0  # pt of margin around axis text the box grows to take in, so descenders aren't cut


def _with_axis_text(box: BBox, lines: Sequence[Line], rotated: Sequence[Line],
                    body: float | None = None) -> BBox:
    """Grow a chart's box to the rest of its axis text that _with_labels stopped short of: the
    wrapped second and third lines of a category label ("Race and" / "ethnicity"), each set
    directly under a label already in the box, and a rotated axis title right beside it.
    Only short lines no larger than the body text, in the chart's own columns, so a caption,
    a note or a body paragraph under the chart is never taken in."""
    x0, top, x1, bottom = box
    held = [l for l in lines if _inside(l.bbox, (x0, top, x1, bottom), slack=6)
            and _is_axis_label(l, body)]
    grew = True
    while grew:
        grew = False
        for line in lines:
            if any(line is h for h in held) or not _is_axis_label(line, body):
                continue
            if not x0 <= (line.bbox[0] + line.bbox[2]) / 2 <= x1:
                continue
            if any(_stacked(h, line) for h in held):
                held.append(line)
                bottom = max(bottom, line.bbox[3] + AXIS_PAD)
                grew = True
    for line in rotated:
        l = line.bbox
        if (_is_axis_label(line, body) and top <= (l[1] + l[3]) / 2 <= bottom
                and max(x0 - l[2], l[0] - x1, 0) <= LABEL_DISTANCE):
            x0, x1 = min(x0, l[0] - AXIS_PAD), max(x1, l[2] + AXIS_PAD)
    return (x0, top, x1, bottom)


def _is_axis_label(line: Line, body: float | None) -> bool:
    """A short line no larger than the body text that can be a chart's label: not a caption,
    a note, or a body-length line."""
    text = line.text.strip()
    return (len(text) <= LABEL_MAX_CHARS and not CAPTION_KEPT.match(text)
            and not NOTE_KEPT.match(text) and not CAPTION.match(text)
            and (body is None or line.size <= body))


def _rotated_labels(box: BBox, rotated: Sequence[Line], body: float | None = None) -> list[Line]:
    """The rotated lines inside a figure that are its labels: a chart's y-axis title ('error (%)'),
    which reads up or down beside the axis. They are laid out apart from the page's text (see
    _rotated_nodes), so without this they would be running text next to the figure."""
    return [l for l in rotated if _inside(l.bbox, box, slack=6) and _is_axis_label(l, body)]


# --- icon legends ------------------------------------------------------------------------

# A legend entry is an icon with a short label right after it: "✓ Accepting New Patients".
LEGEND_MAX_CHARS = 40
LEGEND_GAP = 1.0  # label starts within this many icon widths of the icon's right edge
# The icon → label pair repeats on this many pages (a legend in every page's footer)...
LEGEND_MIN_PAGES = 3
# ...and is this many times more common than any other label beside that icon.
LEGEND_DOMINANCE = 3
# An icon marks the text line on its row within this many icon widths, on either side.
ICON_REACH = 1.5


def _same_row(icon: BBox, line: Line) -> bool:
    overlap = min(icon[3], line.bottom) - max(icon[1], line.top)
    return overlap >= 0.5 * min(icon[3] - icon[1], line.height)


def _label_after(icon: Icon, lines: list[Line]) -> Line | None:
    """The short line starting just right of the icon on its row, if any."""
    reach = LEGEND_GAP * icon.width
    best = min((l for l in lines if -1 <= l.x0 - icon.bbox[2] <= reach
                and _same_row(icon.bbox, l)), key=lambda l: l.x0, default=None)
    if best is None or len(best.text.strip()) > LEGEND_MAX_CHARS:
        return None
    return best


def find_legend(pages: list[PageContent]) -> dict[str, str]:
    """Icon key → meaning, from legend entries: an icon followed by a short label.

    A pair counts when it repeats on LEGEND_MIN_PAGES pages, or appears at least once
    while the icon also marks other text elsewhere; either way the label must be at
    least LEGEND_DOMINANCE times as common (in pages) as any other text after that icon,
    so icons that simply precede names ("✓ Smith, Jane") don't become a legend.
    """
    pairs: dict[str, dict[str, set[int]]] = {}
    uses: Counter[str] = Counter()
    labelled: Counter[str] = Counter()
    for page in pages:
        for icon in page.icons:
            uses[icon.key] += 1
            label = _label_after(icon, page.lines)
            if label is not None:
                labelled[icon.key] += 1
                text = " ".join(label.text.split())
                pairs.setdefault(icon.key, {}).setdefault(text, set()).add(page.number)
    legend = {}
    for key, labels in pairs.items():
        ranked = sorted(labels.items(), key=lambda kv: -len(kv[1]))
        text, on = ranked[0]
        runner_up = len(ranked[1][1]) if len(ranked) > 1 else 0
        if len(on) < LEGEND_DOMINANCE * runner_up:
            continue
        if len(on) >= LEGEND_MIN_PAGES or uses[key] > labelled[key]:
            legend[key] = text
    return legend


def mark_icons(page: PageContent, legend: dict[str, str]) -> tuple[dict[int, str], set[int]]:
    """Apply the legend to one page. Returns (id(line) → meaning) for text lines that a
    legend icon marks, and the ids of the legend's own label lines."""
    marks: dict[int, str] = {}
    legend_lines: set[int] = set()
    for icon in page.icons:
        meaning = legend.get(icon.key)
        if meaning is None:
            continue
        label = _label_after(icon, page.lines)
        if label is not None and " ".join(label.text.split()) == meaning:
            legend_lines.add(id(label))  # the legend entry itself
            continue
        reach = ICON_REACH * icon.width
        near = [(max(l.x0 - icon.bbox[2], icon.bbox[0] - l.x1), l) for l in page.lines
                if _same_row(icon.bbox, l)]
        near = [(gap, l) for gap, l in near if -1 <= gap <= reach]
        if near:
            marks.setdefault(id(min(near, key=lambda g: g[0])[1]), meaning)
    # A legend entry's label is never a provider's line, even when another legend icon
    # sits right after it ("✓ Accepting New Patients ✖ Not Accepting New Patients").
    for line_id in legend_lines:
        marks.pop(line_id, None)
    return marks, legend_lines


# --- driver ---------------------------------------------------------------------------

# Turning a box of rotated text to upright: the text's baseline direction (Line.turn) gives the
# frame the lines read in. Turned lines are laid out as a page of their own (see _rotated_nodes).
def _turn_box(box: BBox, turn: int, width: float, height: float) -> BBox:
    """Box of the page turned so that the text reads left to right: upward text (turn 1) turns
    the page clockwise, downward text (turn -1) counter-clockwise, upside-down text (turn 2)
    half a turn."""
    x0, top, x1, bottom = box
    if turn == 1:
        return (height - bottom, x0, height - top, x1)
    if turn == -1:
        return (top, width - x1, bottom, width - x0)
    return (width - x1, height - bottom, width - x0, height - top)


def _unturn_box(box: BBox, turn: int, width: float, height: float) -> BBox:
    """The inverse of _turn_box: a box in the turned frame (X, Y), back on the page (x, y)."""
    x0, y0, x1, y1 = box
    corners = []
    for big_x, big_y in ((x0, y0), (x1, y1)):
        if turn == 1:  # X = height - y, Y = x
            corners.append((big_y, height - big_x))
        elif turn == -1:  # X = y, Y = width - x
            corners.append((width - big_y, big_x))
        else:  # X = width - x, Y = height - y
            corners.append((width - big_x, height - big_y))
    xs = [c[0] for c in corners]
    ys = [c[1] for c in corners]
    return (min(xs), min(ys), max(xs), max(ys))


def _turned_frame(turn: int, width: float, height: float) -> tuple[float, float]:
    """(width, height) of the frame a turn reads in: a quarter turn swaps the sides."""
    return (height, width) if turn in (1, -1) else (width, height)


SIDEWAYS_HEADINGS = {Role.H1, Role.H2, Role.H3, Role.H4, Role.H5, Role.H6}


def _rotated_nodes(page: PageContent, artifacts: set[int]) -> list[Node]:
    """Nodes of the page's rotated text. Each direction of reading is laid out as a page of its
    own, turned upright, so a sideways table reads row by row in its own order; the nodes come
    back with boxes on the page. Sideways text is never a heading: on a pseudo-page of a few
    lines a chart's axis label ("std") would pass for one, and the outline is the page's."""
    nodes: list[Node] = []
    for turn in (1, -1, 2):
        # A rotated line with no direction of its own reads upward, as the most common turn.
        group = [l for l in page.lines if l.rotated and (l.turn or 1) == turn
                 and id(l) not in artifacts]
        if not group:
            continue
        width, height = _turned_frame(turn, page.width, page.height)
        upright = [replace(l, bbox=_turn_box(l.bbox, turn, page.width, page.height),
                           rotated=False, turn=0) for l in group]
        pseudo = PageContent(page.number, width, height, upright, images=[], drawings=[])
        for node in analyze([pseudo]):
            if node.bbox is not None:
                node.bbox = _unturn_box(node.bbox, turn, page.width, page.height)
                node.id = make_id(node.page, node.bbox, node.text)
            if node.role in SIDEWAYS_HEADINGS:
                node.role = Role.P
            nodes.append(node)
    return nodes


def _place_rotated(nodes: list[Node], rotated: list[Node]) -> list[Node]:
    """Place the rotated text's nodes in the page's reading order: before the first node that
    starts below them, else after the page's last node."""
    if not rotated:
        return nodes
    top = min((n.bbox[1] for n in rotated if n.bbox), default=0.0)
    at = next((i for i, n in enumerate(nodes) if n.bbox and n.bbox[1] > top), len(nodes))
    return nodes[:at] + rotated + nodes[at:]


def analyze(pages: list[PageContent],
            tables: dict[int, list[TableData]] | None = None,
            info: dict | None = None, trace: dict | None = None) -> list[Node]:
    """Turn extracted pages into content nodes in reading order (artifacts included).
    `tables` (from reflow.extract.tables) replaces the text inside each table's box.
    If `info` is given, it's filled with the body size, the heading-style → level map,
    and per-page signals (reading-order split, figures, tables, blocks, short blocks)
    for callers that route hard pages elsewhere (reflow.analyze.hybrid). If `trace` is
    given, it's filled with what each step saw: every line of each page, why it was dropped
    if it was, the reading-order split and its gutters, and the figure boxes."""
    tables = tables or {}
    # Map PUA bullets to the bullets they show before anything reads the text. Other PUA
    # characters have no mapping, so they stay as they are.
    for page in pages:
        # Some scans have a visible OCR layer. A page-sized raster is the same scan
        # evidence used by ingest.classify, even when the PDF text render mode is visible.
        scanned = any(max(0, min(x1, page.width) - max(x0, 0))
                      * max(0, min(y1, page.height) - max(y0, 0))
                      >= 0.9 * page.width * page.height
                      for x0, y0, x1, y1 in page.images)
        for line in page.lines:
            line.text = line.text.translate(PUA_BULLETS)
            line.ocr = line.ocr or scanned
    body = body_size(pages)
    reasons = artifact_reasons(pages, body)
    artifacts = set(reasons)
    legend = find_legend(pages)
    marks: dict[int, str] = {}  # id(line) → what the icon beside it means
    # Hanging indents across the whole document, by marker x (see _text_offset).
    document_offsets: Counter[tuple[int, float]] = Counter()
    for page in pages:
        lines = [l for l in page.lines if id(l) not in artifacts and not l.rotated]
        document_offsets += _wrap_offsets(xy_cut(merge_list_markers(lines), body * 1.2)[0])

    # First pass: blocks per page, so heading styles can be ranked across the document.
    page_blocks: list[tuple[PageContent, list[Block], list[BBox], list[TableData], int,
                            dict[BBox, str], list[BBox]]] = []
    guarded: dict[int, str] = {}  # lines the table text-loss guard kept in the text
    chart_grids: dict[int, list[dict]] = {}  # ruled tables vetoed as chart gridlines, per page
    label_turned: dict[int, set[int]] = {}  # rotated lines a figure keeps as labels, per page
    form_plans: dict[int, FormPlan] = {}  # pages with form widgets
    styles: Counter[tuple[float, bool]] = Counter()
    for page in pages:
        if legend:
            page_marks, legend_lines = mark_icons(page, legend)
            marks |= page_marks
            # Each marked line now carries the meaning; the legend itself is redundant.
            artifacts |= legend_lines
            for lid in legend_lines:
                reasons.setdefault(lid, "icon legend, its meaning is kept on the line it marks")
        # A chart's gridlines are not a table (see chart_grid). The veto runs here, before the
        # figures are weighed against the tables, so the chart can stand as a figure; the
        # lines it drops stay in the text (or become the figure's labels).
        ruled = []
        grids: list[BBox] = []  # the vetoed chart gridlines' boxes
        for t in tables.get(page.number, []):
            why = chart_grid(t, page.drawings)
            if why is None:
                ruled.append(t)
            else:
                grids.append(t.bbox)
                chart_grids.setdefault(page.number, []).append({"bbox": list(t.bbox), "why": why})
        lines = [l for l in page.lines if id(l) not in artifacts and not l.rotated
                 and not any(_inside(l.bbox, t.bbox, slack=2) for t in ruled)]
        # A table's rules are drawings too; they mustn't become a picture of the table.
        fig_why: dict[BBox, str] = {}
        fig_labels: dict[BBox, list[Line]] = {}
        figures = [f for f in figure_boxes(page, lines, body, fig_why, fig_labels)
                   if fig_labels.get(f) == []
                   or not any(_overlap(f, t.bbox) > 0.5 * min(_area(f), _area(t.bbox))
                              for t in ruled)]
        # Pieces of one figure that share a caption beneath them are one figure (see _figure_groups).
        captions = [l.bbox for l in lines if CAPTION_KEPT.match(l.text.strip())]
        pieced = []
        for group in _figure_groups(figures, captions, body):
            if len(group) == 1:
                pieced.append(group[0])
                continue
            box = (min(g[0] for g in group), min(g[1] for g in group),
                   max(g[2] for g in group), max(g[3] for g in group))
            fig_why[box] = f"{len(group)} pieces under one caption, {_size_text(box)}"
            if any(g in fig_labels for g in group):
                # Once one piece keeps its text as labels, the text of the whole figure does: no
                # text is left in the flow beside a picture that holds it (a line across two pieces too).
                fig_labels[box] = _chart_labels(box, lines)
            pieced.append(box)
        figures = pieced
        # The text of a vetoed grid lies in its chart. Whichever route took the chart, its labels
        # move into the figure (as a rescued chart's do), so no text is left only in a picture.
        for f in figures:
            if f not in fig_labels and any(_overlap(f, g) > 0.5 * min(_area(f), _area(g))
                                           for g in grids):
                fig_labels[f] = _chart_labels(f, lines)
        # A chart's rotated axis titles are its labels as well. They join the figure's labels, in
        # reading order, and are kept out of the rotated text laid out beside the page.
        turned = [l for l in page.lines if l.rotated and id(l) not in artifacts]
        for f in figures:
            extra = _rotated_labels(f, turned, body)
            if extra:
                label_turned.setdefault(page.number, set()).update(id(l) for l in extra)
                fig_labels[f] = sorted(fig_labels.get(f, []) + extra,
                                       key=lambda l: (l.bbox[1], l.bbox[0]))
        # Tables with no full grid: found from the text alignment outside figures. Lines inside
        # a ruled table stay in: a ruled table that is only partly ruled (its other columns
        # unruled) is completed by the aligned table that covers it (see merge_tables).
        # Dashes and other lines with no letters or digits are artifacts, but a table's
        # "–" placeholder is cell text: they stay visible to the alignment step.
        glyphs = [l for l in page.lines if id(l) in artifacts
                  and reasons.get(id(l)) == "rule or icon, no letters or digits"]
        text = [l for l in page.lines if id(l) not in artifacts and not l.rotated] + glyphs
        text = [l for l in text if not any(
            _inside(l.bbox, f, slack=6) and fig_labels.get(f) != [] for f in figures)]
        rules = [d.bbox for d in page.drawings if d.rules]
        page_tables = merge_tables(ruled, aligned_tables(page.number, text, page.width, rules),
                                   text)
        # The text-loss guard: a line inside a table's box that no cell holds stays in the
        # text flow, so it can't vanish from the page.
        kept = [l for l in page.lines if id(l) not in artifacts and not l.rotated]
        # A ruled table whose cells lost lines gets them back where it can (see repair_ruled).
        page_tables = [repair_ruled(t, kept, glyphs) if t.method == "ruled" else t
                       for t in page_tables]
        unheld = {id(l): t for t in page_tables for l in unheld_lines(t, kept)}
        lines = [l for l in kept if id(l) in unheld
                 or not any(_in_table(l, t) for t in page_tables)]
        figures = [f for f in figures
                   if fig_labels.get(f) == []
                   or not any(_overlap(f, t.bbox) > 0.5 * min(_area(f), _area(t.bbox))
                              for t in page_tables)]
        # Form fields: each is bound to its printed label, placed in its table cell or in the
        # flow, and the labels they take leave the text (see analyze.forms).
        if page.widgets:
            plan = plan_forms(page, kept, lines, page_tables)
            form_plans[page.number] = plan
            page_tables = plan.tables
            lines = [l for l in lines if id(l) not in plan.consumed]
        content = [l for l in lines if not _leaves_flow(l, figures, fig_labels)]
        ruled = [d.bbox for d in page.drawings if d.rules >= MIN_RULED_RULES]
        ordered, columns = xy_cut(merge_list_markers(content), body * 1.2, ruled)
        blocks = attach_continued(make_blocks(ordered, document_offsets, _is_index_lines(ordered)),
                                  [l for l in page.lines if id(l) in artifacts])
        # Ruled boxes that are not tables: the form areas that labels may sit in (see heading_decision).
        form = [d.bbox for d in page.drawings if d.rules >= MIN_RULED_RULES
                and not any(_overlap(d.bbox, t.bbox) > 0 for t in page_tables)]
        blocks = join_wrapped_headings(blocks, body, form)
        if info is not None:
            info.setdefault("pages", {})[page.number] = {
                "split": columns, "figures": len(figures), "tables": len(page_tables),
                "vector_figures": sum(1 for f in figures if not fig_why.get(f, "").startswith("raster")),
                "rules": sum(d.rules for d in page.drawings), "blocks": len(blocks),
                "short_blocks": sum(1 for b in blocks if len(b.text.split()) <= SHORT_BLOCK_WORDS),
            }
        guarded.update({id(l): UNHELD_WHY for l in kept if id(l) in unheld})
        if trace is not None:
            trace.setdefault("pages", {})[page.number] = {
                "lines": [{"bbox": list(l.bbox), "text": l.text, "size": l.size,
                           "artifact": reasons.get(id(l)),
                           **({"kept_in_text": UNHELD_WHY} if id(l) in unheld else {})}
                          for l in page.lines],
                "split": SPLIT_NAMES[columns],
                "chart_grids": chart_grids.get(page.number, []),
                "gutters": [list(g) for g in _gaps([(l.x0, l.x1) for l in content],
                                                   min_gutter(content))]
                if content else [],
            }
        page_blocks.append((page, blocks, figures, page_tables, columns, fig_why, fig_labels, form))
        styles.update(s for b in blocks if (s := heading_style(b, body, blocks, form)))
    _link_pages(page_blocks)
    _continue_roman_items(page_blocks)
    _promote_legal_labels(page_blocks)
    levels = heading_levels(styles)
    if info is not None:
        info["body"], info["levels"] = body, levels

    nodes: list[Node] = []
    for page, blocks, figures, page_tables, columns, fig_why, fig_labels, form in page_blocks:
        for line in page.lines:
            if id(line) in artifacts:
                nodes.append(Node(Role.ARTIFACT, page=page.number, bbox=line.bbox,
                                  text=line.text.replace(SOFT_HYPHEN, ""),
                                  attrs={"why": [f"dropped: {reasons.get(id(line), 'running text')}"]}))
        page_nodes = [_block_node(b, blocks, page.number, body, levels, columns, form)
                      for b in blocks]
        for b, node in zip(blocks, page_nodes):
            if any(id(l) in guarded for l in b.lines):
                node.attrs.setdefault("why", []).append(UNHELD_WHY)
        if marks:
            _apply_marks(blocks, page_nodes, marks)
        plan = form_plans.get(page.number)
        page_nodes = _attach_tables(page_nodes, page_tables, plan.cells if plan else None)
        for node in (n for top in page_nodes for n in top.walk()):
            if (node.text or node.role == Role.TABLE) and node.bbox and any(
                    _inside(node.bbox, region, slack=6) for region in page.raster_text):
                node.source = Source.OCR
                node.confidence = min(node.confidence, 0.35)
                node.fact("ocr-image-text", Source.OCR, "Text recovered from a text-heavy image")
        page_nodes = _attach_figures(page_nodes, figures, page.number, fig_why, fig_labels)
        if plan and plan.flow:
            page_nodes = place_flow(page_nodes, plan.flow)
        held = artifacts | label_turned.get(page.number, set())
        page_nodes = _place_rotated(page_nodes, _rotated_nodes(page, held))
        nodes += merge_context(_group_lists(page_nodes))

    fix_heading_levels(nodes)
    return nodes


def _block_node(block: Block, blocks: list[Block], page: int, body: float, levels: dict,
                columns: int, form: Sequence[BBox] = ()) -> Node:
    text = block.text
    style, heading_why = heading_decision(block, body, blocks, form)
    why: list[str] = []
    if block.why:
        why.append(f"new block: {block.why}")
    if columns:
        why.append(f"reading order: {SPLIT_NAMES[columns]}")
    source = Source.OCR if any(line.ocr for line in block.lines) else Source.HEURISTIC
    if reason := _ocr_noise(block):
        return Node(Role.P, page=page, bbox=block.bbox, text=text,
                    attrs={"why": why + [f"paragraph: {reason}"]},
                    confidence=0.35, source=source)
    if len(block.lines) == 1 and (entry := parse_contents_entry(text)):
        title, page_ref = entry
        return Node(Role.LI, page=page, bbox=block.bbox, text=title,
                    attrs={"contents": True, "page_ref": page_ref, "size": block.size,
                           "x": block.first.x0,
                           "why": why + ["contents entry: title, dot leader and page number"]},
                    confidence=CONF_PARAGRAPH, source=source)
    if style and CONTINUED.search(text):
        # Emit continued headings as context paragraphs, not as artifacts
        return Node(Role.P, page=page, bbox=block.bbox, text=text,
                    attrs={"context": True, "why": why + ["'(continued)' heading kept as a paragraph"]},
                    confidence=CONF_PARAGRAPH, source=source)
    if style:
        role = HEADING_ROLES[levels[style] - 1]
        if role == Role.H1 and is_section_heading(text):
            role = Role.H2
        conf = CONF_SIZE_HEADING if style[0] >= body * HEADING_SCALE else CONF_BOLD_HEADING
        why.append(f"heading: {heading_why}")
    elif block.item:
        role, conf = Role.LI, CONF_PARAGRAPH
        why.append("index entry: one item, its sub-entries nest under it" if block.entry
                   else "worksheet line item: its number is the list's" if block.label is not None
                   else "list item: starts with a list marker")
    elif CAPTION_BLOCK.match(text):
        role, conf = Role.CAPTION, CONF_PARAGRAPH
        why.append("caption: starts with Figure, Table or Chart and a number")
    elif CALLOUT_LABEL.match(text.strip()):
        role, conf = Role.NOTE, CONF_PARAGRAPH
        why.append("callout: a label such as TIP or CAUTION opens a note")
    else:
        role, conf = Role.P, CONF_PARAGRAPH
        why.append(f"paragraph: not a heading ({heading_why})")
    if columns:
        conf = min(conf, CONF_COLUMNS)
    attrs: dict = {"italic": True} if all(l.italic for l in block.lines) else {}
    if style:
        attrs["font_size"] = style[0]
        attrs["style_level"] = levels[style]  # before fix_heading_levels normalizes it
        if _is_index_letter(block, blocks):
            attrs["index_letter"] = True  # its level comes from the "Index" heading (see fix_heading_levels)
    if role == Role.LI:
        # The nesting of items reads each item's first line: its indent and size (see _nest_items)
        attrs["size"] = block.size
        attrs["x"] = block.first.x0
        if block.label is not None:
            # The number's right edge: worksheet numbers are right-aligned, so the items nest alike
            if block.label.isdigit():
                attrs["x"] = block.first.x1
            attrs["marker"] = block.label
        if block.entry:
            attrs["index"] = True  # an index entry: its text carries no list marker
    if role == Role.P and (lines := address_lines(block)):
        attrs["lines"] = lines
        text = " ".join(lines)
    attrs["why"] = why
    return Node(role, page=page, bbox=block.bbox, text=text, attrs=attrs, confidence=conf,
                source=source)


def _apply_marks(blocks: list[Block], nodes: list[Node], marks: dict[int, str]) -> None:
    """Give each block's node the meaning of a legend icon beside one of its lines
    (attrs["status"], e.g. "Accepting New Patients")."""
    for block, node in zip(blocks, nodes):
        status = next((marks[id(l)] for l in block.lines if id(l) in marks), None)
        if status is not None:
            node.attrs["status"] = status


def _context_label(text: str) -> str:
    """ "FAMILY NURSE PRACTITIONER (continued)" → "Family Nurse Practitioner"."""
    label = CONTINUED.sub("", text).strip()
    if label.isupper():
        label = re.sub(r"[A-Za-z]+('[A-Za-z]+)?", lambda m: m[0].capitalize(), label)
    return label


def merge_context(nodes: list[Node]) -> list[Node]:
    """Fold the "X (continued)" context paragraphs that open a page into one breadcrumb,
    "Continued: Non-Physicians › Family Nurse Practitioner › Gilbert". When the page then
    starts with something other than a heading (addresses of a provider named on the
    previous page), say so. Context paragraphs further down keep their own line."""
    lead = 0
    while lead < len(nodes) and nodes[lead].attrs.get("context"):
        lead += 1
    for node in nodes[lead:]:
        if node.attrs.get("context"):
            node.text = f"Continued: {_context_label(node.text or '')}"
    if not lead:
        return nodes
    head, rest = nodes[:lead], nodes[lead:]
    trail = [label for n in head if (label := _context_label(n.text or ""))]
    text = "Continued: " + " › ".join(trail)
    if rest and rest[0].role not in HEADING_ROLES:
        text += " (continued from the previous page)"
    boxes = [n.bbox for n in head if n.bbox]
    bbox = ((min(b[0] for b in boxes), min(b[1] for b in boxes),
             max(b[2] for b in boxes), max(b[3] for b in boxes)) if boxes else None)
    crumb = Node(Role.P, page=head[0].page, bbox=bbox, text=text,
                 attrs={"context": True, "trail": trail},
                 confidence=min(n.confidence for n in head), source=Source.HEURISTIC)
    return [crumb, *rest]


def _leaves_flow(line: Line, figures: Sequence[BBox], labels: dict[BBox, list[Line]]) -> bool:
    """Whether a line's text moves into a figure. A line inside a chart stays in the flow unless
    it is one of the chart's labels, which the figure keeps (see figure_boxes and _attach_figures)."""
    return any(_inside(line.bbox, f, slack=6)
               and (f not in labels or any(line is l for l in labels[f]))
               for f in figures)


def _attach_figures(nodes: list[Node], figures: list[BBox], page: int,
                    why: dict[BBox, str] | None = None,
                    labels: dict[BBox, list[Line]] | None = None) -> list[Node]:
    """Place each figure in reading order: at its caption if it has one, else before the
    first block below it in the same column. The caption becomes the figure's child. A chart's
    labels (see figure_boxes) are kept on the figure as attrs["labels"], in reading order."""
    for fig in figures:
        attrs: dict = {"needs": "alt"}
        if why and fig in why:
            attrs["why"] = [f"figure: {why[fig]}"]
        if labels and labels.get(fig):
            attrs["labels"] = [l.text.replace(SOFT_HYPHEN, "") for l in labels[fig]]
        node = Node(Role.FIGURE, page=page, bbox=fig, confidence=CONF_FIGURE_NO_ALT,
                    attrs=attrs)
        cap = _caption_for(fig, nodes, table=False)
        if cap is not None:
            at = nodes.index(cap)
            node.children.append(nodes.pop(at))
        else:
            at = next((i for i, n in enumerate(nodes) if n.bbox and n.bbox[1] >= fig[1]
                       and min(n.bbox[2], fig[2]) > max(n.bbox[0], fig[0])), len(nodes))
        nodes.insert(at, node)
    return nodes


def _attach_tables(nodes: list[Node], tables: list[TableData],
                   fields: dict[tuple[int, int, int], list[Node]] | None = None) -> list[Node]:
    """Place each table at its caption ("Table 3. ..."), else in reading order by position:
    after the last block above it in its column, else before the first block below it."""
    for ti, t in enumerate(tables):
        node = table_node(t, {(i, j): f for (k, i, j), f in (fields or {}).items() if k == ti})
        cap = _caption_for(t.bbox, nodes, table=True)
        if cap is not None:
            at = nodes.index(cap)
            node.children.insert(0, nodes.pop(at))
        else:
            in_column = [i for i, n in enumerate(nodes) if n.bbox
                         and min(n.bbox[2], t.bbox[2]) > max(n.bbox[0], t.bbox[0])]
            above = [i for i in in_column if nodes[i].bbox[3] <= t.bbox[1] + 1]
            below = [i for i in in_column if nodes[i].bbox[1] >= t.bbox[1]]
            # A block above that reaches well left of the table spans the columns (a page
            # heading): a table at the top of a later column follows the columns left of it, so
            # it goes before the first block below it instead. Only when every block between
            # lies wholly left of the table: a wide title over a narrow table is not a column.
            span = 0.25 * (t.bbox[2] - t.bbox[0])
            if above and below and below[0] > above[-1] + 1 \
                    and nodes[above[-1]].bbox[0] < t.bbox[0] - span \
                    and all(n.bbox is None or n.bbox[2] <= t.bbox[0] + 1
                            for n in nodes[above[-1] + 1:below[0]]):
                above = []
            at = above[-1] + 1 if above else below[0] if below else len(nodes)
        nodes.insert(at, node)
    return nodes


def table_node(t: TableData, fields: dict[tuple[int, int], list[Node]] | None = None) -> Node:
    """Table → TABLE/TR/TH/TD nodes. The leading rows (t.header_rows) are header rows (TH),
    a guess hence the confidence. A None cell is merged into the cell on its left (colspan).
    The table's attrs record how it was found: ruled lines or text alignment, its size and
    its header rows. `fields` are form controls by (row, column), placed in those cells."""
    columns = max((len(r) for r in t.rows), default=0)
    why = t.why or f"{t.method} table"
    table = Node(Role.TABLE, page=t.page, bbox=t.bbox,
                 confidence=CONF_TABLE if t.method == "ruled" else CONF_ALIGNED_TABLE,
                 source=Source.HEURISTIC,
                 attrs={"method": t.method, "rows": len(t.rows), "columns": columns,
                        "header_rows": t.header_rows, "why": [why]})
    for i, row in enumerate(t.rows):
        header = i < t.header_rows
        tr = Node(Role.TR, page=t.page, text=f"row {i}")
        for j, cell in enumerate(row):
            if cell is None and tr.children:
                prev = tr.children[-1]
                prev.attrs["colspan"] = prev.attrs.get("colspan", 1) + 1
                continue
            where = f"{'header' if header else 'data'} cell, row {i + 1}, column {j + 1}"
            td = Node(Role.TH if header else Role.TD, page=t.page,
                      text=(cell or "").translate(PUA_BULLETS), confidence=CONF_TABLE,
                      attrs={"why": [f"{t.method} table, {where}"]})
            td.children = (fields or {}).pop((i, j), [])
            tr.children.append(td)
        table.children.append(tr)
    # A control whose cell is not a cell of the rows (a merged one) goes in its row's first cell.
    for (i, _), left in (fields or {}).items():
        if i < len(table.children) and table.children[i].children:
            table.children[i].children[0].children.extend(left)
    return table


def _overlap(a: BBox, b: BBox) -> float:
    return _area((max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])))


def _caption_for(fig: BBox, nodes: list[Node], table: bool) -> Node | None:
    best, best_dist = None, CAPTION_DISTANCE
    for n in nodes:
        if n.role != Role.CAPTION or not n.bbox:
            continue
        if bool(TABLE_CAPTION.match(n.text or "")) != table:
            continue
        if min(n.bbox[2], fig[2]) <= max(n.bbox[0], fig[0]):
            continue  # no horizontal overlap
        dist = max(n.bbox[1] - fig[3], fig[1] - n.bbox[3], 0)
        if dist < best_dist:
            best, best_dist = n, dist
    return best


BULLETS = "•◦▪▫●○■□‣⁃➢✓◆❖➔⇨-–—*·"


def _group_lists(nodes: list[Node]) -> list[Node]:
    """Wrap runs of list items in a list node; strip each item's marker into attrs. Then nest
    the items that are indented under the item above them (see _nest_items)."""
    out: list[Node] = []
    scope: tuple[Marker, float, float] | None = None  # the open chain: inner label, x, size
    for node in nodes:
        if node.role != Role.LI:
            out.append(node)
            scope = None
            continue
        contents = bool(node.attrs.get("contents"))  # contents entries have no marker
        ordered = False
        if not contents and not node.attrs.get("index"):
            marker = LIST_MARKER.match(node.text)
            chain = LEGAL_CHAIN.match(node.text)
            if "marker" in node.attrs:
                ordered = True  # a worksheet line number, already off the text (see worksheet_rows)
            elif chain is not None and (m := marker_of(node.text)) is not None and m.inner:
                x, size = node.attrs.get("x", 0.0), node.attrs.get("size", 10.0)
                head = Node(Role.LI, page=node.page, bbox=node.bbox, text="",
                            confidence=node.confidence, source=node.source,
                            attrs={**node.attrs, "marker": chain[1]})
                node.attrs = {**node.attrs, "marker": m.inner.text, "x": x + (NEST_INDENT + 0.01) * size}
                node.text = node.text[chain.end():]
                scope = (m.inner, x, size)
                ordered = True
                _add_item(out, head, ordered, contents)
            elif marker is None:
                scope = None
            else:
                scope = _shift_into_chain(node, scope)
                node.attrs["marker"] = marker[1]
                node.text = node.text[marker.end():]
                ordered = marker[1] not in BULLETS
        _add_item(out, node, ordered, contents)
    for lst in out:
        if lst.role == Role.LIST:
            lst.children = _nest_items(lst.children, lst.attrs["ordered"], lst.attrs["contents"])
    return out


def _add_item(out: list[Node], node: Node, ordered: bool, contents: bool) -> None:
    """Append a list item to the list that ends `out`, or open a list for it."""
    if not (out and out[-1].role == Role.LIST and out[-1].page == node.page
            and out[-1].attrs["ordered"] == ordered
            and bool(out[-1].attrs.get("contents")) == contents):
        out.append(Node(Role.LIST, page=node.page, bbox=node.bbox,
                        confidence=node.confidence,
                        attrs={"ordered": ordered, "contents": contents}))
    out[-1].children.append(node)


def _shift_into_chain(node: Node, scope: tuple[Marker, float, float] | None
                      ) -> tuple[Marker, float, float] | None:
    """After a chained label ("(a)(1)"), the next label at its indent that continues the inner
    level ("(2)") is a sub-item of the same outer item: move its x to the inner item's, so that
    _nest_items nests it there. Returns the chain still open, or None."""
    if scope is None:
        return None
    inner, x, size = scope
    m = marker_of(node.text)
    here = node.attrs.get("x", 0.0)
    if m is not None and abs(here - x) <= ALIGN_TOL * size and _follows(inner, m):
        node.attrs["x"] = x + (NEST_INDENT + 0.01) * size
        return m, x, size
    return scope if here > x + ALIGN_TOL * size else None


def _nest_items(items: list[Node], ordered: bool, contents: bool) -> list[Node]:
    """Nest each item under the item above it when it is indented past that item's text (a
    lettered sub-item under "8.", a sub-entry under an index heading). Only the items of one
    column nest: a new column (the next item starts higher up) starts again at the top."""
    top: list[Node] = []
    stack: list[Node] = []  # the open items, outermost first
    for item in items:
        x = item.attrs.get("x", 0.0)
        size = item.attrs.get("size", 10.0)
        if stack and item.bbox and stack[-1].bbox and item.bbox[1] < stack[-1].bbox[1] - size:
            stack = []  # a new column
        while stack and x < stack[-1].attrs.get("x", 0.0) + NEST_INDENT * size:
            stack.pop()
        if not stack:
            top.append(item)
        else:
            parent = stack[-1]
            subs = [c for c in parent.children if c.role == Role.LIST]
            if not subs:
                sub = Node(Role.LIST, page=parent.page, bbox=item.bbox,
                           confidence=parent.confidence,
                           attrs={"ordered": ordered, "contents": contents})
                parent.children.append(sub)
            else:
                sub = subs[-1]
            sub.children.append(item)
        stack.append(item)
    return top
