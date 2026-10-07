"""Text extraction: characters → lines with font size, weight, style and position.

Uses pypdfium2 (about 6x faster than pdfplumber on samples/p17.pdf). Always run it on
the normalized copy from `reflow.ingest.normalize`, never the original.

Coordinates follow the model: PDF points, top-left origin, relative to the crop box.
"""

from __future__ import annotations

import ctypes
import hashlib
import math
import re
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c

from reflow.extract.objects import iter_objects, to_top_left, walk_objects
from reflow.model import BBox

# Characters further apart than this many font sizes start a new segment, so text
# side by side in columns or table cells isn't glued into one line.
SEGMENT_GAP = 1.5
# A character overlapping the current line vertically by less than this fraction of
# its height starts a new line, even when pdfium didn't insert a line break.
MIN_LINE_OVERLAP = 0.3
# Drawing operations closer than this many points belong to the same figure. Only shapes that
# touch (or nearly do) are one drawing: a side tab 4 pt from a banner is a separate shape, not
# part of its box (directory pages put the county tab next to the category banners).
MERGE_GAP = 1.0
# A path no thicker than this (points) in one direction is a rule, not a shape.
RULE_THICKNESS = 1.5
# Images no larger than this (points) on both sides are icons: status marks, checkboxes,
# bullets. They get a content key so the layout step can match them to a legend.
ICON_MAX_SIDE = 16.0

SOFT_HYPHEN = "­"
ITALIC_FLAG = 1 << 6  # PDF font descriptor flag
FAKE_BOLD_MODES = (2, 6)  # text render modes: fill+stroke, fill+stroke+clip
BOLD_NAME = re.compile(r"bold|black|heavy|semibold|demi|-medi|\.b$|,b$", re.I)
ITALIC_NAME = re.compile(r"italic|oblique|-ital|-it$", re.I)


@dataclass
class Line:
    page: int
    bbox: BBox
    text: str
    size: float  # most common font size, points
    bold: bool
    italic: bool
    font: str
    unicode_errors: int = 0  # chars pdfium couldn't map to Unicode (SRC-TXT-002)
    rotated: bool = False  # vertical/rotated text, e.g. the arXiv stamp in the margin

    @property
    def x0(self) -> float: return self.bbox[0]
    @property
    def top(self) -> float: return self.bbox[1]
    @property
    def x1(self) -> float: return self.bbox[2]
    @property
    def bottom(self) -> float: return self.bbox[3]
    @property
    def height(self) -> float: return self.bbox[3] - self.bbox[1]


@dataclass
class _Char:
    ch: str
    x0: float
    top: float
    x1: float
    bottom: float
    size: float
    bold: bool
    italic: bool
    font: str
    space_before: bool
    unicode_error: bool
    rotated: bool


class _FontCache:
    """FPDFText_GetFontInfo is a per-char FFI call that copies a string; cache by name."""

    def __init__(self) -> None:
        self.buf = ctypes.create_string_buffer(256)
        self.flags = ctypes.c_int()
        self.styles: dict[tuple[str, int], tuple[bool, bool]] = {}

    def lookup(self, textpage, i: int) -> tuple[str, bool, bool]:
        pdfium_c.FPDFText_GetFontInfo(textpage, i, self.buf, len(self.buf),
                                      ctypes.byref(self.flags))
        name = self.buf.value.decode("utf-8", "replace")
        weight = pdfium_c.FPDFText_GetFontWeight(textpage, i)
        key = (name, weight)
        if key not in self.styles:
            bold = weight >= 600 or bool(BOLD_NAME.search(name))
            italic = bool(self.flags.value & ITALIC_FLAG) or bool(ITALIC_NAME.search(name))
            self.styles[key] = (bold, italic)
        bold, italic = self.styles[key]
        if not bold:
            # "Fake bold": a regular font drawn with fill + stroke (text render modes 2
            # and 6), common in generated directories and reports.
            obj = pdfium_c.FPDFText_GetTextObject(textpage, i)
            bold = bool(obj) and pdfium_c.FPDFTextObj_GetTextRenderMode(obj) in FAKE_BOLD_MODES
        return name, bold, italic


def _chars(page: pdfium.PdfPage) -> Iterator[_Char | None]:
    """Yield characters in pdfium's order; None marks a line break."""
    left, _, _, top_edge = page.get_cropbox()
    fonts = _FontCache()
    matrix = pdfium_c.FS_MATRIX()
    textpage = page.get_textpage()
    try:
        space = False
        for i in range(textpage.count_chars()):
            ch = chr(pdfium_c.FPDFText_GetUnicode(textpage, i))
            if ch in "\r\n":
                yield None
                space = False
                continue
            if ch.isspace() or ch == "\x00":
                space = True
                continue
            if pdfium_c.FPDFText_IsHyphen(textpage, i):
                # pdfium reports a line-end hyphen as \x02. Keep it as a soft hyphen so
                # the layout step can rejoin the word ("learn-" + "ing").
                ch = SOFT_HYPHEN
            x0, y0, x1, y1 = textpage.get_charbox(i, loose=True)
            font, bold, italic = fonts.lookup(textpage, i)
            angle = _char_angle(textpage, i, matrix)
            yield _Char(
                ch=ch, x0=x0 - left, top=top_edge - y1, x1=x1 - left, bottom=top_edge - y0,
                size=_font_size(textpage, i, matrix),
                bold=bold, italic=italic, font=font, space_before=space,
                unicode_error=bool(pdfium_c.FPDFText_HasUnicodeMapError(textpage, i)),
                rotated=min(angle, 2 * math.pi - angle) > 0.05,
            )
            space = False
    finally:
        textpage.close()


def _char_angle(textpage, i: int, matrix) -> float:
    """Rotation of a character's baseline in [0, 2π). pdfium's FPDFText_GetCharAngle
    folds shear into the angle, so oblique text drawn with a skewed matrix (fake italic)
    reads as rotated; take the angle of the matrix's x axis instead."""
    if pdfium_c.FPDFText_GetMatrix(textpage, i, ctypes.byref(matrix)):
        return math.atan2(matrix.b, matrix.a) % (2 * math.pi)
    return pdfium_c.FPDFText_GetCharAngle(textpage, i) % (2 * math.pi)


def _font_size(textpage, i: int, matrix) -> float:
    """Font size as rendered. pdfium's FPDFText_GetFontSize ignores the text matrix, so
    PDFs that set `1 Tf` and scale with `Tm` (common in generated reports) all read as
    size 1. Scale by the matrix: size × sqrt(|det|)."""
    size = pdfium_c.FPDFText_GetFontSize(textpage, i)
    if pdfium_c.FPDFText_GetMatrix(textpage, i, ctypes.byref(matrix)):
        size *= abs(matrix.a * matrix.d - matrix.b * matrix.c) ** 0.5
    return round(size, 1)


def _starts_new_line(cur: list[_Char], c: _Char) -> bool:
    prev = cur[-1]
    if c.x0 - prev.x1 > SEGMENT_GAP * max(c.size, prev.size, 1.0):
        return True
    top = min(ch.top for ch in cur)
    bottom = max(ch.bottom for ch in cur)
    overlap = min(bottom, c.bottom) - max(top, c.top)
    return overlap < MIN_LINE_OVERLAP * max(c.bottom - c.top, 0.1)


def _make_line(page: int, chars: list[_Char]) -> Line:
    text = "".join((" " if c.space_before and i else "") + c.ch for i, c in enumerate(chars))
    weights = Counter()
    for c in chars:
        weights[c.size] += 1
    # Nearly all bold, so a run-in bold lead-in ("Note. The rest...") is not a bold line.
    bold = sum(c.bold for c in chars) / len(chars) >= 0.9
    italic = sum(c.italic for c in chars) / len(chars) >= 0.6
    return Line(
        page=page,
        bbox=(round(min(c.x0 for c in chars), 2), round(min(c.top for c in chars), 2),
              round(max(c.x1 for c in chars), 2), round(max(c.bottom for c in chars), 2)),
        text=text,
        size=weights.most_common(1)[0][0],
        bold=bold,
        italic=italic,
        font=Counter(c.font for c in chars).most_common(1)[0][0],
        unicode_errors=sum(c.unicode_error for c in chars),
        rotated=chars[0].rotated,
    )


def page_lines(page: pdfium.PdfPage, number: int) -> list[Line]:
    lines: list[Line] = []
    cur: list[_Char] = []
    broke = False  # pdfium inserted a line break since the last char

    def flush() -> None:
        nonlocal cur
        if cur:
            lines.append(_make_line(number, cur))
            cur = []

    for c in _chars(page):
        if c is None:
            broke = True
            continue
        if cur and c.rotated != cur[0].rotated:
            flush()
        elif cur and c.rotated:
            pass  # rotated runs stay one line; our row geometry doesn't apply to them
        elif cur and _starts_new_line(cur, c):
            flush()
        elif cur and broke and c.x0 < cur[-1].x1 - 0.5:
            flush()  # a real break: the text went back left
        elif cur and broke:
            c.space_before = True  # pdfium broke the line mid-row (e.g. after a superscript)
        broke = False
        cur.append(c)
    flush()
    return lines


@dataclass
class Drawing:
    """A cluster of vector drawing operations (chart, diagram, table rules)."""
    bbox: BBox
    paths: int
    rules: int  # paths that are thin horizontal or vertical strokes (table/underline rules)
    fills: int = 0  # paths with a fill
    strokes: int = 0  # paths drawn with a stroke (outlines, rules, arrows, axes)
    outlines: int = 0  # stroked paths that are not rules: box outlines, arrows, curves

    @property
    def only_rules(self) -> bool:
        return self.rules == self.paths

    @property
    def fill_only(self) -> bool:
        """Solid shapes with no outlines: banners, backdrops, bars. Rules (thin lines, such
        as the underlines of directory headings) don't count as outlines; diagrams and charts
        have outlines, arrows and curves."""
        return self.outlines == 0 and self.fills > 0


def page_drawings(page: pdfium.PdfPage, max_paths: int = 5000) -> list[Drawing]:
    """Cluster the page's vector drawing operations.

    Boxes within MERGE_GAP points of each other are merged. Pages with more than
    `max_paths` paths are clustered from the first `max_paths` only, to bound the cost.
    """
    clusters: list[list[float]] = []  # [x0, top, x1, bottom, paths, rules, fills, strokes, outlines]
    for k, (obj, box) in enumerate(iter_objects(page, {pdfium_c.FPDF_PAGEOBJ_PATH})):
        if k >= max_paths:
            break
        x0, top, x1, bottom = to_top_left(page, box)
        fill_mode, stroke = ctypes.c_int(), ctypes.c_int()
        pdfium_c.FPDFPath_GetDrawMode(obj.raw, ctypes.byref(fill_mode), ctypes.byref(stroke))
        is_stroke = stroke.value != 0
        # A single straight segment (move + line) is a rule however wide its stroke: the box
        # includes the stroke width, so a 5 pt separator line looks like a 10 pt tall shape.
        straight = is_stroke and pdfium_c.FPDFPath_CountSegments(obj.raw) <= 2
        rule = straight or min(x1 - x0, bottom - top) <= RULE_THICKNESS
        clusters.append([x0, top, x1, bottom, 1, int(rule), int(fill_mode.value != 0),
                         int(is_stroke), int(is_stroke and not rule)])

    merged = True
    while merged:
        merged = False
        out: list[list[float]] = []
        for c in clusters:
            for o in out:
                if (c[0] <= o[2] + MERGE_GAP and o[0] <= c[2] + MERGE_GAP
                        and c[1] <= o[3] + MERGE_GAP and o[1] <= c[3] + MERGE_GAP):
                    o[0], o[1] = min(o[0], c[0]), min(o[1], c[1])
                    o[2], o[3] = max(o[2], c[2]), max(o[3], c[3])
                    o[4] += c[4]
                    o[5] += c[5]
                    o[6] += c[6]
                    o[7] += c[7]
                    o[8] += c[8]
                    merged = True
                    break
            else:
                out.append(c)
        clusters = out
    return [Drawing((round(c[0], 2), round(c[1], 2), round(c[2], 2), round(c[3], 2)),
                    int(c[4]), int(c[5]), int(c[6]), int(c[7]), int(c[8])) for c in clusters]


@dataclass
class Icon:
    """A tiny image. Images with the same `key` show the same picture."""
    bbox: BBox
    key: str

    @property
    def width(self) -> float: return self.bbox[2] - self.bbox[0]


@dataclass
class PageContent:
    number: int
    width: float
    height: float
    lines: list[Line]
    images: list[BBox]  # image objects on the page, top-left coordinates
    drawings: list[Drawing] = field(default_factory=list)
    icons: list[Icon] = field(default_factory=list)  # images ≤ ICON_MAX_SIDE, with keys


def _image_key(obj: pdfium.PdfObject) -> str | None:
    """Hash of the image's raw (still encoded) stream: every use of one XObject gives the
    same bytes, and icons are a few hundred bytes, so this is cheap. Falls back to the
    decoded data for images pdfium can't hand over raw."""
    for get in (pdfium_c.FPDFImageObj_GetImageDataRaw,
                pdfium_c.FPDFImageObj_GetImageDataDecoded):
        n = get(obj.raw, None, 0)
        if n:
            buf = ctypes.create_string_buffer(n)
            get(obj.raw, buf, n)
            return hashlib.blake2b(buf.raw, digest_size=8).hexdigest()
    return None


def page_images(page: pdfium.PdfPage) -> list[BBox]:
    return page_images_and_icons(page)[0]


def page_images_and_icons(page: pdfium.PdfPage) -> tuple[list[BBox], list[Icon]]:
    """Every image's box, and the tiny ones (≤ ICON_MAX_SIDE) as keyed icons."""
    images: list[BBox] = []
    icons: list[Icon] = []
    for obj, box in iter_objects(page, {pdfium_c.FPDF_PAGEOBJ_IMAGE}):
        bbox = to_top_left(page, box)
        images.append(bbox)
        if bbox[2] - bbox[0] <= ICON_MAX_SIDE and bbox[3] - bbox[1] <= ICON_MAX_SIDE:
            key = _image_key(obj)
            if key is not None:
                icons.append(Icon(bbox, key))
    return images, icons


def extract_pages(path: Path) -> Iterator[PageContent]:
    """Yield each page's lines, image boxes, icons and drawings, in page order."""
    doc = pdfium.PdfDocument(path)
    try:
        for i in range(len(doc)):
            page = doc[i]
            try:
                width, height = page.get_size()
                images, icons = page_images_and_icons(page)
                yield PageContent(i + 1, width, height, page_lines(page, i + 1),
                                  images, page_drawings(page), icons)
            finally:
                page.close()
    finally:
        doc.close()
