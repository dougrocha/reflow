"""Text extraction: characters → lines with font size, weight, style and position.

Uses pypdfium2 (about 6x faster than pdfplumber on samples/p17.pdf). Always run it on
the normalized copy from `reflow.ingest.load.normalize`, never the original.

Coordinates follow the model: PDF points, top-left origin, relative to the crop box.
"""

from __future__ import annotations

import ctypes
import hashlib
import math
import re
import struct
import unicodedata
from collections import Counter
from collections.abc import Callable, Collection, Iterator, Sequence
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path
from statistics import median
from typing import Literal, NamedTuple

import pikepdf
import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c

from reflow.extract.forms import Widget
from reflow.extract.ocrwords import GradedWord, PageWords, bind_words, unreadable_layer
from reflow.extract.scan import PageScan
from reflow.ingest.ocr_trust import read_sidecar
from reflow.pdfobjects import (displayed, displayed_angle, iter_objects, iter_placed, to_top_left,
                                    walk_objects)
from reflow.leaders import REPLACEMENT, normalize_text
from reflow.model import BBox

# Characters further apart than this many font sizes start a new segment, so text
# side by side in columns or table cells isn't glued into one line.
SEGMENT_GAP = 1.5
# Characters on each side of a gap that are sampled for the run's letter spacing.
TRACK_WINDOW = 4
# A gap, in font sizes, between two runs on one line that is a word space (see _run_break_is_space).
RUN_SPACE = 0.15
# On a line whose runs break inside words SPLIT_RUNS times or more, the gap that is a word space
# (see _settle_gap_spaces).
SPLIT_RUNS = 2
SPLIT_RUN_SPACE = 0.25
# A gap, in font sizes, between two right-to-left letters of one run that is a word space (see
# _logical_rtl_runs). Letters of a word are at most 0.02 apart; word gaps start at 0.14.
RTL_WORD_GAP = 0.1
# The widest stretch, in font sizes, with no glyph ink between two letters that a space pdfium
# placed back inside the word may span and still not be a word gap (see _ink_gap). Ink to ink,
# letters of a word are under 0.2 apart and a word space is 0.5 or more.
PHANTOM_SPACE_INK = 0.25
# A character overlapping the current line vertically by less than this fraction of
# its height starts a new line, even when pdfium didn't insert a line break.
MIN_LINE_OVERLAP = 0.3
# An OCR layer lists a scanned table's cells in the order it read them, so the text can jump
# back across the page, and it spells the cell rules as runs of underscores. A jump back of
# more than OCR_BACKSTEP font sizes starts another line, and so does a run of at least
# OCR_RULE_RUN underscores: both mark the end of a cell. Only a jump back onto the line's start
# (or to another baseline) counts, and only a gap of OCR_CELL_GAP font sizes after the rule, so
# OCR ordering noise and a form blank in a sentence ("Name: ____ on file") stay one line.
OCR_BACKSTEP = 3.0
OCR_RULE_RUN = 3
OCR_CELL_GAP = 1.0
# Drawing operations closer than this many points belong to the same figure. Only shapes that
# touch (or nearly do) are one drawing: a side tab 4 pt from a banner is a separate shape, not
# part of its box (directory pages put the county tab next to the category banners).
MERGE_GAP = 1.0
# A path no thicker than this (points) in one direction is a rule, not a shape.
RULE_THICKNESS = 1.5
# Images no larger than this (points) on both sides are icons: status marks, checkboxes,
# bullets. They get a content key so the layout step can match them to a legend.
ICON_MAX_SIDE = 16.0
# Glyphs drawn smaller than this (points, after the text matrix) are invisible: no viewer
# shows them. Generators leave such hidden copies behind (p17 repeats its publication numbers
# at 0.01 pt in white). Dropped only where the page has visible text, see _visible_chars.
INVISIBLE_SIZE = 0.5
# Glyphs that mark a note when they are set small and raised (see _ends_marker).
FOOTNOTE_MARKS = frozenset("0123456789*†‡")
SUP_SYMBOLS = frozenset("§¶")
# A superscript is set at most this share of the line's size and sits above the others'
# baseline by more than SUP_RAISE of that size.
SUP_SIZE = 0.8
SUP_RAISE = 0.2

SOFT_HYPHEN = "­"
ITALIC_FLAG = 1 << 6  # PDF font descriptor flag
FAKE_BOLD_MODES = (2, 6)  # text render modes: fill+stroke, fill+stroke+clip
# Glyphs leaning right by this many degrees (after removing rotation) are drawn italic.
FAKE_ITALIC_MIN = 5.0
FAKE_ITALIC_MAX = 35.0
BOLD_NAME = re.compile(r"bold|black|heavy|semibold|demi|-medi|\.b$|,b$", re.I)
ITALIC_NAME = re.compile(r"italic|oblique|-ital|-it$", re.I)
# Font families (the name after the subset prefix, spaces and hyphens removed) whose letters
# are pictures: check boxes, bullets, arrows. A run in one is never emphasis.
SYMBOL_FONTS = ("wingdings", "webdings", "zapfdingbats", "symbol")


class StyleRun(NamedTuple):
    """A maximal run of one style: offsets into Line.text. `symbol` is set for a run drawn in
    a symbol font (Wingdings, ZapfDingbats, Symbol): a check box or bullet, never emphasis."""
    start: int
    end: int
    bold: bool
    italic: bool
    symbol: bool = False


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
    turn: int = 0  # rotated text's reading direction: 1 upward, -1 downward, 2 upside down
    angle: float = 0.0  # the baseline's direction in [0, 2π), counter-clockwise (rotated text)
    ink: float = 1.0  # how dark the glyphs look on white: 1 black, 0 white (see _ink)
    ocr: bool = False  # invisible text layer, including OCR already present in the input PDF
    # Runs of small, raised characters inside `text` (start, end offsets): the footnote
    # markers set as superscripts in body text. See _raised_runs.
    sup: tuple[tuple[int, int], ...] = ()
    # Words holding an "f" drawn as wide as a fi or fl ligature but extracted as a bare "f":
    # the glyph's other letter is missing from the text layer (see _dropped_ligature_words).
    ligature_words: tuple[str, ...] = ()
    # The line's style runs, when its characters differ in style (bold/italic as `bold` and
    # `italic` collapse them to one boolean each). Empty when every character has one style.
    runs: tuple[StyleRun, ...] = ()
    # The graded words of an OCR line (extract.ocrwords, #83): None when it is ungraded (no
    # current grades for its page, or they did not match its text); a tuple, even empty, when
    # every word OCR kept on it was graded.
    grades: tuple[GradedWord, ...] | None = None
    # The stroke weight of an OCR line on a scanned page over the page's median
    # (scan.stroke_ratios, #93): about 2 for bold type; None when it was not measured.
    stroke: float | None = None

    def cut(self, start: int, end: int, *, strip: bool = False) -> Line:
        """The part of the line in text[start:end], its runs and `sup` clipped and rebased.
        With `strip`, the offsets move in past the spaces at either end, so the cut keeps
        every offset field in step (a `.strip()` on the text would not)."""
        text = self.text
        start, end = max(start, 0), min(end, len(text))
        if strip:
            while start < end and text[start].isspace():
                start += 1
            while end > start and text[end - 1].isspace():
                end -= 1
        end = max(end, start)
        runs = tuple(r._replace(start=max(r.start, start) - start, end=min(r.end, end) - start)
                     for r in self.runs if r.start < end and r.end > start)
        sup = tuple((max(a, start) - start, min(b, end) - start)
                    for a, b in self.sup if a < end and b > start)
        return replace(self, text=text[start:end], runs=runs, sup=sup,
                       grades=_kept_grades(self.grades, text[start:end]))

    def joined(self, other: Line, sep: str = " ") -> Line:
        """This line followed by `other` on one row: the text joined by `sep`, the boxes
        united, `other`'s runs and `sup` shifted by the length of this text and `sep`. The
        result takes `other`'s size, style and font, as a list marker takes the style of its
        text."""
        at = len(self.text) + len(sep)
        runs = _merge_runs(
            [*(self.runs or _whole(self)), *(r._replace(start=r.start + at, end=r.end + at)
                                             for r in (other.runs or _whole(other)))], at)
        if len(runs) == 1 and not runs[0].symbol:
            runs = ()                       # one style throughout: the line's booleans say it
        return replace(
            other, page=self.page, text=self.text + sep + other.text,
            bbox=(min(self.x0, other.x0), min(self.top, other.top),
                  max(self.x1, other.x1), max(self.bottom, other.bottom)),
            unicode_errors=self.unicode_errors + other.unicode_errors, ocr=self.ocr or other.ocr,
            sup=(*self.sup, *((a + at, b + at) for a, b in other.sup)), runs=tuple(runs),
            grades=_joined_grades(self, other), stroke=None)

    def retext(self, new: str) -> Line:
        """The line with other text. Its runs and `sup` are kept only when the new text is as
        long as the old; otherwise they are dropped, and `bold` and `italic` stay as they
        were (a cosmetic loss, never a wrong mark)."""
        if len(new) == len(self.text):
            return replace(self, text=new, grades=_kept_grades(self.grades, new))
        return replace(self, text=new, runs=(), sup=(), grades=_kept_grades(self.grades, new))

    def edge_style(self, edge: Literal["head", "tail"]) -> tuple[bool, bool]:
        """(bold, italic) of the first or last non-space character; (bold, italic) of the whole
        line when it has one style, or when the text was edited after the runs were recorded."""
        if not self.runs or self.runs[-1].end != len(self.text):
            return self.bold, self.italic
        text = self.text
        at = len(text) - len(text.lstrip()) if edge == "head" else len(text.rstrip()) - 1
        if not 0 <= at < len(text):
            return self.bold, self.italic
        run = next(r for r in self.runs if r.start <= at < r.end)
        return run.bold, run.italic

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


def _kept_grades(grades: tuple[GradedWord, ...] | None, text: str
                 ) -> tuple[GradedWord, ...] | None:
    """The graded words that a cut or rewritten line still prints (a word follows its text,
    since the box of a cut line is not narrowed)."""
    if grades is None:
        return None
    return tuple(w for w in grades if not w.layer_text or w.layer_text in text)


def _joined_grades(a: Line, b: Line) -> tuple[GradedWord, ...] | None:
    """The grades of two lines set on one row: ungraded when an OCR part is ungraded."""
    parts = [line.grades for line in (a, b) if line.ocr]
    if any(g is None for g in parts) or not parts:
        return None
    return tuple(w for g in parts for w in g)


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
    run: int | None  # the text object (one show operator) this character belongs to
    angle: float = 0.0  # the baseline's direction in [0, 2π), counter-clockwise from the x axis
    ink: float = 1.0  # the glyphs' darkness on white (see _ink)
    invisible: bool = False  # render mode 3, usually an OCR text layer
    index: int = -1  # the textpage index of the character pdfium gave
    # pdfium put this letter at the same origin as the letter before it in its run: it spread
    # the run's width evenly over its letters, so the box is a share, not where the glyph is.
    spread: bool = False
    gap_space: bool = False  # space_before inferred from the gap between runs (_run_break_is_space)
    # The gap before this letter holds the ink of a glyph pdfium gave no character (see
    # phantom_space in _chars): its width says nothing about a word space.
    inked_gap: bool = False


def program_style(data: bytes) -> tuple[int | None, bool]:
    """(weight class, italic) from an embedded TrueType program's OS/2 and head tables.

    Generators often embed a subset of the real Arial Bold or Arial Italic under the same
    name and a regular-looking descriptor, so the font program is the only place the drawn
    weight and slant are recorded. CFF and Type 1 programs carry no such tables: (None, False).
    """
    if data[:4] not in (b"\x00\x01\x00\x00", b"true"):
        return None, False
    try:
        count = struct.unpack_from(">H", data, 4)[0]
        tables = {}
        for k in range(count):
            tag, _, offset, _ = struct.unpack_from(">4sIII", data, 12 + 16 * k)
            tables[tag] = offset
        weight, italic = None, False
        if b"OS/2" in tables:
            os2 = tables[b"OS/2"]
            weight = struct.unpack_from(">H", data, os2 + 4)[0]
            italic = bool(struct.unpack_from(">H", data, os2 + 62)[0] & 1)  # fsSelection
        if b"head" in tables:
            italic = italic or bool(struct.unpack_from(">H", data, tables[b"head"] + 44)[0] & 2)
        return weight, italic
    except struct.error:  # truncated or damaged program: no evidence either way
        return None, False


def drawn_lean(matrix) -> float:
    """How far the glyphs lean right, in degrees, after removing any rotation. The text
    matrix maps the glyph's up direction to (c, d); upright text gives 0 and a sheared
    (fake italic) matrix gives a positive angle, while text set in an italic face keeps an
    upright matrix and is judged by its font program or name instead."""
    n = math.hypot(matrix.a, matrix.b)
    if n == 0:
        return 0.0
    along = (matrix.c * matrix.a + matrix.d * matrix.b) / n
    across = (matrix.a * matrix.d - matrix.b * matrix.c) / n
    return math.degrees(math.atan2(along, across))


class _FontCache:
    """Style per font object. FPDFText_GetFontInfo and FPDFText_GetFontWeight are per-char
    FFI calls, and the base name is shared by different font objects ("Arial" can be a
    regular subset and a bold one), so the cache is keyed by the font handle."""

    def __init__(self) -> None:
        self.buf = ctypes.create_string_buffer(256)
        self.flags = ctypes.c_int()
        self.styles: dict[object, tuple[str, bool, bool]] = {}

    def _static_style(self, name: str, font, flags: int) -> tuple[bool, bool]:
        """(bold, italic) from the font itself, not from any one character's drawing."""
        program = _font_program(font)
        weight, italic = program_style(program) if program else (None, False)
        if weight is None:
            weight = pdfium_c.FPDFFont_GetWeight(font) if font else 0
        bold = weight >= 600 or bool(BOLD_NAME.search(name))
        if not italic:
            # The descriptor's italic flag is trusted only with a sane ItalicAngle: generators
            # set flag 64 on upright text with angles like -120, which is not a slant.
            angle = ctypes.c_int()
            if font and pdfium_c.FPDFFont_GetItalicAngle(font, ctypes.byref(angle)):
                italic = bool(flags & ITALIC_FLAG) and -30 <= angle.value <= -3
            else:
                italic = bool(flags & ITALIC_FLAG)  # no font handle: nothing better to go on
        return bold, italic or bool(ITALIC_NAME.search(name))

    def lookup(self, textpage, i: int, matrix, obj=None) -> tuple[str, bool, bool]:
        """(name, bold, italic) for the character at index i, whose text object is `obj`
        (looked up when not given). Everything here belongs to the text object, not to the
        character: `_chars` calls it once per object."""
        pdfium_c.FPDFText_GetFontInfo(textpage, i, self.buf, len(self.buf),
                                      ctypes.byref(self.flags))
        if obj is None:
            obj = pdfium_c.FPDFText_GetTextObject(textpage, i)
        font = pdfium_c.FPDFTextObj_GetFont(obj) if obj else None
        key = ctypes.cast(font, ctypes.c_void_p).value if font else self.buf.value
        if key not in self.styles:
            name = self.buf.value.decode("utf-8", "replace")
            bold, italic = self._static_style(name, font, self.flags.value)
            self.styles[key] = (name, bold, italic)
        name, bold, italic = self.styles[key]
        if not bold:
            # "Fake bold": a regular font drawn with fill + stroke (text render modes 2
            # and 6), common in generated directories and reports.
            bold = bool(obj) and pdfium_c.FPDFTextObj_GetTextRenderMode(obj) in FAKE_BOLD_MODES
        if not italic and pdfium_c.FPDFText_GetMatrix(textpage, i, ctypes.byref(matrix)):
            # Fake italic: a regular face drawn with a sheared text matrix.
            italic = FAKE_ITALIC_MIN <= drawn_lean(matrix) <= FAKE_ITALIC_MAX
        return name, bold, italic


def _font_program(font) -> bytes | None:
    """The embedded font file, or None when the font is not embedded."""
    if not pdfium_c.FPDFFont_GetIsEmbedded(font):
        return None
    size = ctypes.c_ulong()
    if not pdfium_c.FPDFFont_GetFontData(font, None, 0, ctypes.byref(size)) or not size.value:
        return None
    buf = (ctypes.c_ubyte * size.value)()
    pdfium_c.FPDFFont_GetFontData(font, buf, size.value, ctypes.byref(size))
    return bytes(buf)


def join_surrogates(high: int, low: int) -> int | None:
    """The code point of a UTF-16 surrogate pair, or None if the two don't form one."""
    if 0xD800 <= high <= 0xDBFF and 0xDC00 <= low <= 0xDFFF:
        return 0x10000 + ((high - 0xD800) << 10) + (low - 0xDC00)
    return None


# The letters of each Unicode ligature code point (U+FB00-FB06). The long-s-t ligatures
# are written as "st", as the text reads.
LIGATURE_CODEPOINTS = {
    "ﬀ": "ff", "ﬁ": "fi", "ﬂ": "fl", "ﬃ": "ffi", "ﬄ": "ffl",
    "ﬅ": "st", "ﬆ": "st",
}
# Glyph names (PostScript and Adobe Glyph List style) of the ligatures a font may draw.
LIGATURE_GLYPHS = {
    "ff": "ff", "f_f": "ff", "fi": "fi", "f_i": "fi", "fl": "fl", "f_l": "fl",
    "ffi": "ffi", "f_f_i": "ffi", "ffl": "ffl", "f_f_l": "ffl", "st": "st", "s_t": "st",
}


def ligature_letters(glyph: str) -> str | None:
    """The letters a ligature glyph draws ("f_i.liga" → "fi"), or None for any other glyph."""
    return LIGATURE_GLYPHS.get(glyph.split(".", 1)[0])


def _same_box(a: BBox, b: BBox) -> bool:
    return all(abs(x - y) < 0.05 for x, y in zip(a, b))


# Unicode blocks of Arabic letters and of their presentation forms (U+FB50-FDFF, U+FE70-FEFF).
ARABIC_BLOCKS = ((0x0600, 0x06FF), (0xFB50, 0xFDFF), (0xFE70, 0xFEFF))
_LAM, _ALEF = "ل", "ا"


def _normalize_presentation(ch: str) -> str:
    """NFKC for Arabic presentation forms only, so a lam-alef ligature (U+FEFB) reads as the
    logical "لا". Every other character is returned as it is."""
    code = ord(ch)
    if 0xFB50 <= code <= 0xFDFF or 0xFE70 <= code <= 0xFEFF:
        return unicodedata.normalize("NFKC", ch)
    return ch


@lru_cache(maxsize=4096)
def _is_arabic(text: str) -> bool:
    """Whether every character of `text` is an Arabic letter (digits and marks are not)."""
    return bool(text) and all(
        ch.isalpha() and any(lo <= ord(ch) <= hi for lo, hi in ARABIC_BLOCKS) for ch in text)


def _char_box(c: _Char) -> BBox:
    return (c.x0, c.top, c.x1, c.bottom)


def _logical_joined_arabic(chars: list[_Char | None]) -> None:
    """Put Arabic letters that share one glyph box into logical order, in place.

    A joined or ligated Arabic glyph (lam-alef, or a letter with its neighbour in one glyph)
    is one box. The font's ToUnicode gives its letters in logical order, but pdfium reports
    them reversed, the order they are drawn left to right: alef before lam for the lam-alef
    ligature. Each group of such letters is reversed back to the ToUnicode order. A group that
    pdfium already reports as lam then alef is the lam-alef presentation form (U+FEFB), which
    pdfium expands in logical order, so it is left alone. Letters in separate boxes are not
    touched, so ordinary Arabic and mixed digits keep pdfium's order.
    """
    i = 0
    while i < len(chars):
        first = chars[i]
        if first is None or not _is_arabic(first.ch):
            i += 1
            continue
        j = i + 1
        while (j < len(chars) and chars[j] is not None and _is_arabic(chars[j].ch)
               and _same_box(_char_box(chars[j]), _char_box(first))):
            j += 1
        group = chars[i:j]
        texts = [c.ch for c in group if c is not None]
        if j - i > 1 and texts != [_LAM, _ALEF]:
            for c, text in zip(group, reversed(texts)):
                if c is not None:
                    c.ch = text
        i = j


# Bidi classes of a run pdfium reverses as right-to-left: RTL letters, their combining marks
# and punctuation. A run with digits or Latin letters mixes directions and is left alone.
_RTL_STRONG = frozenset({"AL", "R"})
_RTL_RUN = _RTL_STRONG | {"NSM", "CS", "ON", "ES", "ET"}
_RTL_ATTACHED = frozenset({"NSM", "CS", "ON"})  # marks and punctuation


def _centre_x(c: _Char) -> float:
    return (c.x0 + c.x1) / 2


def _logical_rtl_runs(chars: list[_Char | None]) -> None:
    """Put the letters of each right-to-left text object into logical order, in place.

    pdfium reverses a text object whose text is right to left, which is right when the PDF
    draws its glyphs from left to right. Some producers (InDesign, Word) draw each connected
    piece of a word left to right but the pieces in logical order, so the reversal scrambles
    the letters ("إذا" comes out "اذإ"). On one line, right-to-left text reads from right to
    left, so a run that pdfium does not report right to left is sorted by its glyphs' centres.
    A combining mark follows the letter it sits on. A run already in order is not touched.
    Word spaces are then where pdfium put them, or a gap of RTL_WORD_GAP font sizes: these
    producers set word gaps with kerning, not a space character.

    pdfium also reports a space before a run of marks or punctuation drawn against the
    right-to-left letter before it (the colon of "تنبيه:", a vowel mark of its own); such a run
    has no space before it."""
    i = 0
    while i < len(chars):
        first = chars[i]
        if first is None or first.run is None:
            i += 1
            continue
        j = i + 1
        while j < len(chars) and chars[j] is not None and chars[j].run == first.run:
            j += 1
        run = chars[i:j]
        classes = [unicodedata.bidirectional(c.ch) for c in run]
        if (sum(k in _RTL_STRONG for k in classes) >= 2 and all(k in _RTL_RUN for k in classes)
                and not first.rotated):
            letters = sorted((c for c, k in zip(run, classes) if k != "NSM"), key=_centre_x,
                             reverse=True)
            marks: dict[int, list[_Char]] = {}  # letter → the marks on it, in pdfium's order
            for c, k in zip(run, classes):
                if k == "NSM":  # on the letter whose centre is nearest
                    base = min(letters, key=lambda b: abs(_centre_x(b) - _centre_x(c)))
                    marks.setdefault(id(base), []).append(c)
            order = [m for c in letters for m in (c, *marks.get(id(c), ()))]
            if any(a is not b for a, b in zip(order, run)):
                spaced = {frozenset((id(a), id(b))) for a, b in zip(run, run[1:]) if b.space_before}
                lead = first.space_before
                for a, b in zip(order, order[1:]):
                    b.space_before = (frozenset((id(a), id(b))) in spaced
                                      or a.x0 - b.x1 > RTL_WORD_GAP * max(a.size, b.size))
                order[0].space_before = lead
                chars[i:j] = order
        elif (i and (prev := chars[i - 1]) is not None and prev.run != first.run
              and unicodedata.bidirectional(prev.ch) in _RTL_STRONG
              and all(k in _RTL_ATTACHED for k in classes)
              and prev.x0 - RTL_WORD_GAP * prev.size <= run[0].x1 and run[-1].x0 <= prev.x1):
            first.space_before = False
        i = j


def _even_share(prev: BBox, box: BBox) -> bool:
    """Whether `box` starts where `prev` ends and is as wide: what pdfium gives the letters of
    a run whose glyphs it could not place one by one (see _Char.spread)."""
    return abs(box[0] - prev[2]) < 0.01 and abs((box[2] - box[0]) - (prev[2] - prev[0])) < 0.01


def _centre_inside(box: BBox, outer: BBox) -> bool:
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    return outer[0] < cx < outer[2] and outer[1] < cy < outer[3]


class _GlyphNames:
    """Glyph names for characters pdfium cannot map to Unicode.

    pdfium reports such a character with its raw code in the font, and a simple font's
    /Encoding /Differences names the glyph for each code. pdfium drops the subset tag from
    a font's name, so the font dictionary is matched by its embedded font program instead.
    A glyph is named only when every matching dictionary on the page agrees on it.
    The PDF is opened on first use, so a document without such characters costs nothing.
    """

    def __init__(self, path: Path) -> None:
        self._path = path
        self._pdf: pikepdf.Pdf | None = None
        self._pages: dict[int, dict[str, list[dict[int, str]]]] = {}

    def close(self) -> None:
        if self._pdf is not None:
            self._pdf.close()
            self._pdf = None

    def _page_fonts(self, number: int) -> dict[str, list[dict[int, str]]]:
        """Program hash → each font dictionary's Differences, for the fonts on one page,
        including the fonts of the form XObjects it draws (a form has its own resources)."""
        if number not in self._pages:
            fonts: dict[str, list[dict[int, str]]] = {}
            try:
                if self._pdf is None:
                    self._pdf = pikepdf.open(self._path)
                _collect_fonts(self._pdf.pages[number - 1].obj.get("/Resources", {}), fonts, 0)
            except (pikepdf.PdfError, AttributeError, IndexError, KeyError, TypeError, ValueError):
                fonts = {}  # a PDF pikepdf can't read gives no glyph names
            self._pages[number] = fonts
        return self._pages[number]

    def letters(self, number: int, obj, code: int) -> str | None:
        """The ligature letters the text object's glyph at `code` draws, or None."""
        font = pdfium_c.FPDFTextObj_GetFont(obj) if obj else None
        if not font or not 0 <= code <= 255:
            return None
        program = _font_program(font)
        if program:
            key = hashlib.sha1(program).hexdigest()
        else:  # not embedded: the base name is the font
            buf = ctypes.create_string_buffer(256)
            pdfium_c.FPDFFont_GetBaseFontName(font, buf, len(buf))
            key = _name_key(buf.value.decode("latin-1"))
        names = {d.get(code) for d in self._page_fonts(number).get(key, [])}
        glyph = names.pop() if len(names) == 1 else None
        return ligature_letters(glyph) if glyph else None


def _name_key(base_font: str) -> str:
    """Key for a font with no embedded program: its base name, without any subset tag."""
    return "name:" + base_font.split("+", 1)[-1]


MAX_FORM_DEPTH = 8  # nesting of form XObjects followed when collecting fonts


def _collect_fonts(resources, fonts: dict[str, list[dict[int, str]]], depth: int) -> None:
    """Add the fonts in a resources dictionary, and in the forms it draws, to `fonts`."""
    for font in resources.get("/Font", {}).values():
        key = _program_hash(font) or _name_key(str(font.get("/BaseFont", ""))[1:])
        fonts.setdefault(key, []).append(_differences(font.get("/Encoding")))
    if depth >= MAX_FORM_DEPTH:
        return
    for xobject in resources.get("/XObject", {}).values():
        if xobject.get("/Subtype") == "/Form" and "/Resources" in xobject:
            _collect_fonts(xobject["/Resources"], fonts, depth + 1)


def _program_hash(font) -> str | None:
    """SHA-1 of a font dictionary's embedded program, as pdfium's _font_program gives it."""
    desc = font.get("/FontDescriptor")
    if desc is None:
        return None
    for key in ("/FontFile", "/FontFile2", "/FontFile3"):
        if key in desc:
            return hashlib.sha1(desc[key].read_bytes()).hexdigest()
    return None


def _differences(encoding) -> dict[int, str]:
    """Code → glyph name from an /Encoding dictionary's /Differences array."""
    names: dict[int, str] = {}
    if not isinstance(encoding, pikepdf.Dictionary) or "/Differences" not in encoding:
        return names
    code = 0
    for item in encoding["/Differences"]:
        if isinstance(item, pikepdf.Name):
            names[code] = str(item)[1:]
            code += 1
        else:
            code = int(item)
    return names


class _Run(NamedTuple):
    """What a text object (one show operator) gives all of its characters: font, style, the
    baseline's angle as displayed, the rendered size and the ink."""
    font: str
    bold: bool
    italic: bool
    angle: float
    rotated: bool
    size: float
    ink: float
    invisible: bool


ZAPF = {"3": "\u2713", "4": "\u2714", "7": "\u2717", "8": "\u2718", "l": "\u25cf",
        "n": "\u25a0", "o": "\u274f", "q": "\u2751", "u": "\u25c6"}
# Check boxes and marks drawn from a symbol font's letters: the text layer says "P" or "o", the page shows a
# box. Keyed by font family (the name after the subset prefix, spaces and hyphens removed).
SYMBOL_BOXES = {
    "wingdings2": {"P": "\u2611", "R": "\u2612", "T": "\u2612", "Q": "\u2610", "S": "\u2610"},
    "wingdings": {"o": "\u2610", "q": "\u2610", "x": "\u2612", "\u00fe": "\u2611", "\u00fd": "\u2612",
                  "\u00a8": "\u2610", "\u00fb": "\u2612", "\u00fc": "\u2611"},
    # Dingbats with the letter of their code in the text layer: the checkup checklist's age
    # columns are rows of "l", which the page shows as "●".
    "zapfdingbats": ZAPF,
    "zapfdingbatsitc": ZAPF,
}


@lru_cache(maxsize=None)
def _symbol_boxes(font: str) -> dict[str, str]:
    family = re.sub(r"[^a-z0-9]", "", font.rpartition("+")[2].lower())
    return SYMBOL_BOXES.get(family, {})


def _symbol_box(font: str, ch: str) -> str | None:
    return _symbol_boxes(font).get(ch)


def _chars(page: pdfium.PdfPage, glyphs: _GlyphNames | None = None,
           number: int = 0) -> Iterator[_Char | None]:
    """Yield characters in pdfium's order; None marks a line break. `glyphs` names the
    ligature glyphs of characters pdfium cannot map (see _GlyphNames).

    Font, style, angle, size and ink are read once per text object, not once per character:
    a page of body text is a few hundred objects and some 5,000 characters, and each read is
    a call into pdfium. Characters pdfium generated itself have no object and are read one by
    one. Boxes go through one FS_RECTF for the whole page."""
    left, bottom, right, top_edge = page.get_cropbox()
    rotation = page.get_rotation()
    width, height = right - left, top_edge - bottom
    fonts = _FontCache()
    matrix = pdfium_c.FS_MATRIX()
    rect = pdfium_c.FS_RECTF()
    runs: dict[int, _Run] = {}  # text object address → what its characters share
    page_textpage = page.get_textpage()
    textpage = page_textpage.raw  # the handle: no wrapper property lookup on every call
    get_unicode = pdfium_c.FPDFText_GetUnicode
    get_text_object = pdfium_c.FPDFText_GetTextObject
    has_map_error = pdfium_c.FPDFText_HasUnicodeMapError
    is_hyphen = pdfium_c.FPDFText_IsHyphen
    get_box = pdfium_c.FPDFText_GetLooseCharBox
    get_origin = pdfium_c.FPDFText_GetCharOrigin
    addressof = ctypes.addressof
    ox, oy, px, py = (ctypes.c_double() for _ in range(4))

    upright = rotation % 360 == 0  # displayed() returns the box as it is

    def _same_origin(a: int, b: int) -> bool:
        if not (get_origin(textpage, a, ctypes.byref(px), ctypes.byref(py))
                and get_origin(textpage, b, ctypes.byref(ox), ctypes.byref(oy))):
            return False
        return abs(ox.value - px.value) < 0.01 and abs(oy.value - py.value) < 0.01

    def box_of(i: int) -> BBox:
        if not get_box(textpage, i, rect):
            raise pdfium.PdfiumError("Failed to get charbox.")
        box = (rect.left - left, top_edge - rect.top, rect.right - left, top_edge - rect.bottom)
        return box if upright else displayed(box, width, height, rotation)

    def read_run(i: int, obj) -> _Run:
        font, bold, italic = fonts.lookup(textpage, i, matrix, obj)
        angle = displayed_angle(_char_angle(textpage, i, matrix), rotation)
        return _Run(font, bold, italic, angle, min(angle, 2 * math.pi - angle) > 0.05,
                    _font_size(textpage, i, matrix), _ink(obj) if obj else 1.0,
                    bool(obj) and pdfium_c.FPDFTextObj_GetTextRenderMode(obj) == 3)

    inks: list[tuple[int, BBox]] | None = None  # (address, box) of each drawn text object

    def ink_boxes() -> list[tuple[int, BBox]]:
        nonlocal inks
        if inks is None:
            inks = []
            for obj, (x0, y0, x1, y1) in iter_objects(page, {pdfium_c.FPDF_PAGEOBJ_TEXT}):
                if x1 - x0 > 0 and pdfium_c.FPDFTextObj_GetTextRenderMode(obj.raw) != 3:
                    inks.append((addressof(obj.raw.contents), displayed(
                        (x0 - left, top_edge - y1, x1 - left, top_edge - y0), width, height,
                        rotation)))
        return inks

    def textless(address: int) -> bool:
        """Whether the text object at `address` gave pdfium no characters of its own."""
        obj = ctypes.cast(address, pdfium_c.FPDF_PAGEOBJECT)
        return pdfium_c.FPDFTextObj_GetText(obj, textpage, None, 0) <= 2  # the UTF-16 terminator

    def phantom_space(at: int, box: BBox, run: int | None) -> bool:
        """Whether the space pdfium generated at index `at`, before the letter in `box` (of the
        text object `run`), is not a word gap. A run with an /ActualText replacement ("TREA"
        … "T" read as "treat") hands its text to the first of its objects and spreads it over
        that object's width, so a glyph the run draws later, after a jump of the text position,
        has no character of its own. pdfium then sees a gap after the spread letters and
        generates a space, which it places back at the run's start. When such a textless glyph
        is drawn in the gap and no stretch of the gap without ink is a word space wide, the
        space is not one ("Treat ment")."""
        if (not upright or prev_box is None or not prev_ch.isalpha()
                or get_text_object(textpage, at) or not get_box(textpage, at, rect)):
            return False
        if rect.left - left >= prev_box[2] - 0.5:
            return False  # placed after the letter before it, where a word gap would be
        others = [(a, ink) for a, ink in ink_boxes() if a not in (prev_run, run)]
        gap = _ink_gap(prev_box, box, others)
        if gap is None or gap[0] >= PHANTOM_SPACE_INK * max(prev_size, 1.0):
            return False
        return any(textless(a) for a in gap[1])

    try:
        space = False
        space_at = -1  # the pdfium index of the space that set `space`
        prev_size = 0.0  # the size of the last character written
        count = page_textpage.count_chars()
        pair_low = False  # the previous char was a high surrogate joined with this one
        prev_ch, prev_box = "", None  # the last character written, and its box
        prev_i, prev_run = -1, None  # the pdfium index and run of that character
        lig_box = None  # the box of the ligature glyph the last character was drawn in
        for i in range(count):
            if pair_low:
                pair_low = False
                continue
            code = get_unicode(textpage, i)
            # pdfium gives characters outside the BMP as two UTF-16 surrogates, one per
            # index. Join a pair into its real character; drop a lone half, which can't be
            # written as UTF-8.
            if 0xD800 <= code <= 0xDBFF and i + 1 < count:
                joined = join_surrogates(code, get_unicode(textpage, i + 1))
                if joined is not None:
                    code, pair_low = joined, True
            if 0xD800 <= code <= 0xDFFF:
                continue
            ch = chr(code)
            if ch in "\r\n":
                yield None
                space = False
                prev_ch, prev_box, lig_box = "", None, None
                continue
            obj = get_text_object(textpage, i)
            unicode_error = bool(has_map_error(textpage, i))
            # The letters of a ligature: a Unicode ligature code point, or a glyph with no
            # mapping whose font program names a ligature. Checked before the spaces: such a
            # glyph comes out of pdfium as a control character (U+001F reads as a space).
            letters = LIGATURE_CODEPOINTS.get(ch)
            if letters is None and unicode_error and glyphs is not None:
                letters = glyphs.letters(number, obj, code)
            if letters is None and (ch.isspace() or ch == "\x00"):
                # pdfium reports the gap a ligature glyph leaves after its advance as a
                # space drawn over that glyph. Inside a ligature it is not a word gap.
                if lig_box is not None and _centre_inside(box_of(i), lig_box):
                    continue
                space, space_at = True, i
                continue
            if is_hyphen(textpage, i):
                # pdfium reports a line-end hyphen as \x02. Keep it as a soft hyphen so
                # the layout step can rejoin the word ("learn-" + "ing").
                ch = SOFT_HYPHEN
            box = box_of(i)
            # pdfium draws an "fi" pair as two characters in one box (the ligature glyph's
            # advance); the second letter continues the first's glyph.
            continues = (letters is None and prev_ch == "f" and ch in "fil"
                         and prev_box is not None and _same_box(box, prev_box))
            run = addressof(obj.contents) if obj else None  # the object's address
            info = runs.get(run) if run is not None else None
            if info is None:
                info = read_run(i, obj)
                if run is not None:
                    runs[run] = info
            if letters is None and (box_glyph := _symbol_box(info.font, ch)):
                ch = box_glyph
            inked_gap = (space and letters is None and ch.isalpha() and not info.rotated
                         and not info.invisible and phantom_space(space_at, box, run))
            if inked_gap:
                space = False
            spread = (run is not None and run == prev_run and prev_box is not None
                      and ch.isalpha() and prev_ch.isalpha()
                      and _even_share(prev_box, box) and _same_origin(prev_i, i))
            for piece in (letters if letters is not None else ch):
                yield _Char(
                    ch=piece, x0=box[0], top=box[1], x1=box[2], bottom=box[3],
                    size=info.size, bold=info.bold, italic=info.italic, font=info.font,
                    space_before=space, unicode_error=unicode_error and letters is None,
                    rotated=info.rotated, run=run, angle=info.angle, ink=info.ink,
                    invisible=info.invisible, spread=spread, inked_gap=inked_gap, index=i,
                )
                inked_gap = False
                space = False
                prev_ch = piece
            prev_box, prev_i, prev_run, prev_size = box, i, run, info.size
            lig_box = box if letters is not None or continues else None
    finally:
        page_textpage.close()


def _ink_gap(a: BBox, b: BBox, inks: Sequence[tuple[int, BBox]]
             ) -> tuple[float, list[int]] | None:
    """The widest stretch between the letters in boxes `a` and `b` (left to right) that no glyph
    ink on their line covers, and the text objects drawn between them: of `inks`, (address, box)
    pairs, those whose middle is within the letters' height. None when none is drawn there."""
    top, bottom = min(a[1], b[1]), max(a[3], b[3])
    lo, hi = a[2], b[0]
    covers = sorted((x0, x1, k) for k, (x0, t, x1, btm) in inks
                    if top <= (t + btm) / 2 <= bottom and x1 > lo and x0 < hi)
    between = [k for x0, x1, k in covers if lo < (x0 + x1) / 2 < hi]
    if not between:
        return None
    widest, at = 0.0, lo
    for x0, x1, _ in covers:
        widest = max(widest, x0 - at)
        at = max(at, x1)
    return max(widest, hi - at), between


def _ink(obj) -> float:
    """How dark a text object's glyphs look on a white page: the fill colour's lightness scaled by
    its opacity. Black is 1, white 0, and a transparent watermark (black at 15% opacity) is 0.15.
    A text object with no fill colour of its own is black."""
    r, g, b, a = (ctypes.c_uint() for _ in range(4))
    if not pdfium_c.FPDFPageObj_GetFillColor(obj, r, g, b, a):
        return 1.0
    lightness = (0.2126 * r.value + 0.7152 * g.value + 0.0722 * b.value) / 255
    return round(a.value / 255 * (1 - lightness), 3)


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


def _tracking(chars: list[_Char | None], i: int) -> float:
    """The run's own letter spacing (tracking, the PDF Tc operator) near chars[i]: the median
    gap between neighbouring characters of the same text object on the same line, leaving out
    the gap being judged. Tracking is set per show operator, so gaps between separate text
    objects (a row of separately placed tick labels) never count. Untracked text is near zero."""
    here = chars[i]
    prev = chars[i - 1] if i else None
    if here is None or prev is None or prev.run is None or prev.run != here.run:
        return 0.0  # the gap being judged crosses text objects: no run to take spacing from
    gaps = []
    for k in range(max(1, i - TRACK_WINDOW), min(len(chars), i + TRACK_WINDOW + 1)):
        a, b = chars[k - 1], chars[k]
        if k == i or a is None or b is None or a.rotated or b.rotated:
            continue
        if a.run != here.run or b.run != here.run:
            continue
        if min(a.bottom, b.bottom) - max(a.top, b.top) <= 0:
            continue  # not on the same line
        gap = b.x0 - a.x1
        if gap >= -0.5 * max(a.size, b.size, 1.0):
            gaps.append(gap)
    return max(median(gaps), 0.0) if gaps else 0.0


def _run_break_is_space(prev: _Char, c: _Char) -> bool:
    """Whether two characters on one line, drawn by different text objects (runs), are
    separated by a word space. A run starts at its own position, so a space the author typed
    can fall between two runs of differing style (a bold or tracked label), and the gap is then
    the space alone. Within one run the gap is set by the font and tracking, and the gap
    between runs has no tracking, so a gap of RUN_SPACE font sizes or more is a space.
    Invisible OCR runs have approximate boxes that can leave such gaps inside a word;
    preserve their text layer's spacing instead. A smaller, vertically shifted run is a
    superscript or subscript attached to its neighbour, not another word. Infer word spaces
    only between letters, numbers or combining marks, not punctuation, leaders or operators."""
    if prev.run is None or c.run is None or prev.run == c.run or prev.rotated or c.rotated:
        return False
    if prev.invisible or c.invisible:
        return False
    size = max(c.size, prev.size, 1.0)
    if min(c.size, prev.size) <= 0.8 * size and abs(c.bottom - prev.bottom) > 0.15 * size:
        return False
    if any(unicodedata.category(ch)[0] not in "LMN" for ch in (prev.ch[-1], c.ch[0])):
        return False
    return c.x0 - prev.x1 > RUN_SPACE * size


def _settle_gap_spaces(line: list[_Char]) -> None:
    """Withdraw the word spaces _run_break_is_space inferred (_Char.gap_space) on a line set glyph
    by glyph, where pdfium, which places the glyphs by their advances, saw none:
    some run's boxes are even shares of its width (_Char.spread), or runs break inside words at
    least SPLIT_RUNS times (one letter touching the next, from another text object). The gaps
    between runs there carry the letter spacing and the error of the boxes, so only a gap of
    SPLIT_RUN_SPACE font sizes is a space ("POL ICY HOL DER" and "Infor mation" are one word)."""
    def gap(a: _Char, b: _Char) -> float:
        return (b.x0 - a.x1) / max(a.size, b.size, 1.0)

    pairs = list(zip(line, line[1:]))
    if not any(b.gap_space for _, b in pairs):
        return
    spread = any(c.spread for c in line)
    splits = sum(1 for a, b in pairs
                 if a.run != b.run and not b.space_before and a.ch[-1:].isalnum()
                 and b.ch[:1].isalnum() and gap(a, b) <= RUN_SPACE)
    if not spread and splits < SPLIT_RUNS:
        return
    for a, b in pairs:
        if b.gap_space and gap(a, b) <= SPLIT_RUN_SPACE:
            b.space_before = b.gap_space = False


def _ocr_cell_break(cur: list[_Char], c: _Char) -> bool:
    """Whether OCR text `c` begins another cell, not the line `cur`: the text went back
    left by several font sizes, or the line has just drawn a rule of underscores and `c` is
    not part of it. Scanned tables are the only place both happen."""
    prev = cur[-1]
    if c.rotated or prev.rotated:
        return False
    size = max(c.size, prev.size, 1.0)
    if (c.x0 < prev.x1 - OCR_BACKSTEP * size
            and sum(ch.ch.isalnum() for ch in cur) >= OCR_RULE_RUN):
        # Back to the line's start, or onto another baseline: a new cell. A jump back that
        # lands inside the line on the same baseline is OCR ordering noise.
        shifted = abs((c.top + c.bottom) - (prev.top + prev.bottom)) > 0.6 * size
        if shifted or c.x0 <= min(ch.x0 for ch in cur) + size:
            return True  # a stray mark ahead of the text is not a cell
    if (c.ch.strip("_") and prev.ch == "_" and len(cur) >= OCR_RULE_RUN
            and c.x0 - prev.x1 > OCR_CELL_GAP * size):
        return all(ch.ch == "_" for ch in cur[-OCR_RULE_RUN:])
    return False


def _starts_new_line(cur: list[_Char], c: _Char, tracking: float | Callable[[], float] = 0.0,
                     extent: tuple[float, float] | None = None) -> bool:
    """Whether `c` starts a new line after the characters `cur`. `tracking` is the run's
    letter spacing, or a function that reads it (only a gap wider than untracked text allows
    needs it). `extent` is the (top, bottom) of `cur`, when the caller keeps it as it goes."""
    prev = cur[-1]
    if prev.invisible and c.invisible and _ocr_cell_break(cur, c):
        return True
    if (c.run != prev.run and c.run is not None and prev.run is not None
            and c.size >= 2.5 * prev.size and c.x0 < prev.x0 - c.size):
        return True
    # Tracking widens every gap by Tc, and a word gap by about twice that, so the limit
    # grows with the run's spacing instead of staying at a fixed fraction of the font size.
    limit = SEGMENT_GAP * max(c.size, prev.size, 1.0)
    gap = c.x0 - prev.x1
    if gap > limit:  # tracking is never negative: a gap within `limit` is within any limit
        if callable(tracking):
            tracking = tracking()
        if gap > limit + 2 * tracking:
            return True
    if extent is None:
        extent = (min(ch.top for ch in cur), max(ch.bottom for ch in cur))
    top, bottom = extent
    overlap = min(bottom, c.bottom) - max(top, c.top)
    return overlap < MIN_LINE_OVERLAP * max(c.bottom - c.top, 0.1)


MATH_BEFORE_SUP = "=+-\u2212\u00d7\u00f7*/^)]}"  # a raised letter right after these is an exponent


def _raised_runs(chars: list[_Char], starts: list[int], size: float) -> tuple[tuple[int, int], ...]:
    """Offsets in the line text of runs of footnote-marker glyphs set small and raised: at most
    SUP_SIZE of the line's size, with their bottom above the baseline of the line's other glyphs
    by more than SUP_RAISE of that size. A line made only of small glyphs has no baseline to
    compare with, so it has none."""
    normal = [c.bottom for c in chars if c.size > SUP_SIZE * size]
    if not normal:
        return ()
    baseline = median(normal)
    runs: list[tuple[int, int]] = []
    for i, c in enumerate(chars):
        if (c.size <= SUP_SIZE * size and c.bottom < baseline - SUP_RAISE * size
                and (c.ch in FOOTNOTE_MARKS or c.ch in SUP_SYMBOLS or c.ch.isalpha())):
            end = starts[i] + len(c.ch)
            if runs and runs[-1][1] == starts[i] and not c.space_before:
                runs[-1] = (runs[-1][0], end)
            else:
                runs.append((starts[i], end))
    return tuple(r for r in runs if not _glued_letters(chars, starts, r))


def _glued_letters(chars: list[_Char], starts: list[int], run: tuple[int, int]) -> bool:
    """Whether a raised run of letters is not a note marker: an ordinal suffix (1st, 2nd, 3rd,
    4th) or a letter set against a digit or a math sign (an exponent: 10n, x=2a)."""
    first = next(i for i, st in enumerate(starts) if st == run[0])
    if not chars[first].ch.isalpha():
        return False
    if first == 0 or chars[first].space_before:
        return False
    prev = chars[first - 1].ch
    return prev.isdigit() or prev in MATH_BEFORE_SUP


@lru_cache(maxsize=None)
def _symbol_font(font: str) -> bool:
    family = re.sub(r"[^a-z0-9]", "", font.rpartition("+")[2].lower())
    return family.startswith(SYMBOL_FONTS)


def _style_runs(chars: list[_Char], starts: list[int], end: int) -> tuple[StyleRun, ...]:
    """The maximal runs of one (bold, italic, symbol-font) style in a line's text. A space takes
    the style of the character before it. A line of one style has no runs, unless that style
    is a symbol font's."""
    runs: list[StyleRun] = []
    for c, start in zip(chars, starts):
        style = (c.bold, c.italic, _symbol_font(c.font))
        if runs and style == runs[-1][2:]:
            continue
        if runs:
            runs[-1] = runs[-1]._replace(end=start)
        runs.append(StyleRun(start if runs else 0, end, *style))
    return tuple(runs) if len(runs) > 1 or runs[0].symbol else ()


def _whole(line: Line) -> tuple[StyleRun, ...]:
    """The line's one style as a single run, for a line that has no runs of its own."""
    return (StyleRun(0, len(line.text), line.bold, line.italic),) if line.text else ()


def _merge_runs(runs: list[StyleRun], at: int) -> list[StyleRun]:
    """Runs in order, the first part's last run reaching to `at` (the separator takes the style
    before it), neighbours of one style merged."""
    out: list[StyleRun] = []
    for i, run in enumerate(runs):
        if i and runs[i - 1].end < run.start == at:
            out[-1] = out[-1]._replace(end=at)
        if out and out[-1][2:] == run[2:]:
            out[-1] = out[-1]._replace(end=run.end)
        else:
            out.append(run)
    if out and out[0].start:
        out[0] = out[0]._replace(start=0)
    return out


LEGACY_FONT = re.compile(r"navajo", re.IGNORECASE)


def _unicode_errors(text: str, chars: list[_Char]) -> int:
    """How many characters of a line cannot be trusted. pdfium flags the glyphs it could not
    map (`unicode_error`), but it also hands back a bare U+FFFD for a lost vowel sign or mark
    without flagging it, so a U+FFFD that is not part of a dot leader counts too. Every
    character set in a legacy-encoded font (one named for Navajo: its letters sit on digits and
    brackets) counts: its text layer is wrong by construction."""
    flagged = sum(c.unicode_error for c in chars if c.ch != REPLACEMENT)
    lost = max(sum(c.unicode_error for c in chars if c.ch == REPLACEMENT),
               normalize_text(text)[2])
    legacy = sum(1 for c in chars if LEGACY_FONT.search(c.font) and not c.ch.isspace())
    return flagged + lost + legacy


def _make_line(page: int, chars: list[_Char]) -> Line:
    parts, starts, at = [], [], 0
    for i, c in enumerate(chars):
        lead = " " if c.space_before and i else ""
        starts.append(at + len(lead))
        parts.append(lead + c.ch)
        at += len(lead) + len(c.ch)
    text = "".join(parts)
    weights = Counter()
    for c in chars:
        weights[c.size] += 1
    # Nearly all bold, so a run-in bold lead-in ("Note. The rest...") is not a bold line.
    bold = sum(c.bold for c in chars) / len(chars) >= 0.9
    italic = sum(c.italic for c in chars) / len(chars) >= 0.6
    return Line(
        runs=_style_runs(chars, starts, len(text)),
        page=page,
        bbox=(round(min(c.x0 for c in chars), 2), round(min(c.top for c in chars), 2),
              round(max(c.x1 for c in chars), 2), round(max(c.bottom for c in chars), 2)),
        text=text,
        size=weights.most_common(1)[0][0],
        sup=_raised_runs(chars, starts, weights.most_common(1)[0][0]),
        bold=bold,
        italic=italic,
        font=Counter(c.font for c in chars).most_common(1)[0][0],
        unicode_errors=_unicode_errors(text, chars),
        rotated=chars[0].rotated,
        turn=_turn(chars[0].angle) if chars[0].rotated else 0,
        angle=chars[0].angle,
        ink=round(median(c.ink for c in chars), 3),
        ocr=any(c.invisible for c in chars),
    )


def _turn(angle: float) -> int:
    """Reading direction of rotated text from its baseline angle: 1 upward (about 90°), -1
    downward (about 270°), 2 upside down (about 180°), 0 for any other angle."""
    if math.pi / 4 < angle < 3 * math.pi / 4:
        return 1
    if 5 * math.pi / 4 < angle < 7 * math.pi / 4:
        return -1
    if 3 * math.pi / 4 <= angle <= 5 * math.pi / 4:
        return 2
    return 0


def _starts_rotated_line(cur: list[_Char], c: _Char) -> bool:
    """Whether a rotated character starts a new row of rotated text. Rotated text runs along its
    baseline, so rows are side by side: a character starts a row when it lies outside the
    row's columns, or when it sits beyond the row's end along the baseline (another run)."""
    lo, hi = min(ch.x0 for ch in cur), max(ch.x1 for ch in cur)
    if min(hi, c.x1) - max(lo, c.x0) < MIN_LINE_OVERLAP * max(c.x1 - c.x0, 0.1):
        return True
    prev = cur[-1]
    dx, dy = math.cos(c.angle), -math.sin(c.angle)  # reading direction in top-left coordinates
    pcx, pcy = (prev.x0 + prev.x1) / 2, (prev.top + prev.bottom) / 2
    ccx, ccy = (c.x0 + c.x1) / 2, (c.top + c.bottom) / 2
    extent = lambda ch: abs(dx) * (ch.x1 - ch.x0) + abs(dy) * (ch.bottom - ch.top)  # noqa: E731
    gap = (ccx - pcx) * dx + (ccy - pcy) * dy - (extent(prev) + extent(c)) / 2
    return gap > SEGMENT_GAP * max(c.size, prev.size, 1.0)


def _ends_marker(prev: _Char, c: _Char) -> bool:
    """Whether `c` starts the text that a footnote marker `prev` precedes: a digit or symbol set
    small and raised, right before a letter set larger ("4Deeper": the 6 pt "4" of a note sits
    above the 8 pt line). Only the space between them is at stake; the marker stays where it is."""
    return (prev.ch in FOOTNOTE_MARKS and c.ch.isalpha() and not prev.rotated and not c.rotated
            and prev.size <= 0.8 * c.size and prev.bottom < c.bottom - 0.15 * c.size)


def _visible_chars(chars: list[_Char | None]) -> list[_Char | None]:
    """Drop the glyphs no reader can see: tiny ones (see INVISIBLE_SIZE). Invisible text is
    removed only when the page also has visible text, so a page whose only text is tiny stays
    as it is. Text in render mode 3 (invisible, as in a scan's OCR layer) is never dropped:
    on a scanned page the OCR layer is the only text there is."""
    if not any(c is not None and c.size >= INVISIBLE_SIZE for c in chars):
        return chars
    return [c for c in chars if c is None or c.size >= INVISIBLE_SIZE]


# An "f" at least this much wider than the same font's usual "f" is a ligature glyph (fi, fl)
# whose text mapping kept only the "f". Measured: 5.0pt against 3.6pt at 9pt.
WIDE_F = 1.25
# Samples of the usual width needed before a wider "f" counts as evidence.
WIDE_F_MIN_USUAL = 4


def _wide_f(chars: list[_Char | None]) -> set[int]:
    """ids of the "f" characters drawn wider than their font's usual "f" at that size."""
    widths: dict[tuple[str, float], Counter] = {}
    for c in chars:
        if c is not None and c.ch == "f" and not c.rotated:
            widths.setdefault((c.font, round(c.size, 1)), Counter())[round(c.x1 - c.x0, 1)] += 1
    usual = {}
    for key, seen in widths.items():
        width, count = seen.most_common(1)[0]
        if count >= WIDE_F_MIN_USUAL and count >= 0.5 * sum(seen.values()):
            usual[key] = width
    return {id(c) for c in chars
            if c is not None and c.ch == "f" and (c.font, round(c.size, 1)) in usual
            and c.x1 - c.x0 >= WIDE_F * usual[(c.font, round(c.size, 1))]}


def _dropped_ligature_words(line: list[_Char], wide: set[int]) -> tuple[str, ...]:
    """The lowercase words of `line` with a wide "f" not followed by the "i" or "f" an
    intact ligature would show. An "l" shows an intact fl only in the "f"'s own box: pdfium
    reads the glyph as two characters in one box, while a lost "i" leaves the next letter
    in a box of its own ("flled" for "filled")."""
    found: list[str] = []
    word: list[_Char] = []

    def intact(i: int) -> bool:
        nxt = word[i + 1] if i + 1 < len(word) else None
        return nxt is not None and (nxt.ch in "if" or (
            nxt.ch == "l" and abs(nxt.x0 - word[i].x0) < 0.5 and abs(nxt.x1 - word[i].x1) < 0.5))

    def end() -> None:
        text = "".join(c.ch for c in word)
        if (any(id(c) in wide for c in word) and text.isalpha() and text.islower()
                and text not in found
                and not any(id(c) in wide and intact(i) for i, c in enumerate(word))):
            found.append(text)
        word.clear()

    for c in line:
        if c.space_before:
            end()
        word.append(c)
    end()
    return tuple(found)


def page_lines(page: pdfium.PdfPage, number: int, glyphs: _GlyphNames | None = None,
               omit: Collection[int] = frozenset()) -> list[Line]:
    """The page's lines. `omit`: the textpage indices of the characters of the words of the
    page's own OCR layer that its grades leave out (unreadable_layer): they are not read, as
    reflow's own OCR never writes such a word into its layer (#147)."""
    lines: list[Line] = []
    cur: list[_Char] = []
    top = bottom = 0.0  # the vertical extent of `cur`, kept as characters join it
    broke = False  # pdfium inserted a line break since the last char

    def flush() -> None:
        nonlocal cur
        if cur:
            _settle_gap_spaces(cur)
            line = _make_line(number, cur)
            if wide:
                line.ligature_words = _dropped_ligature_words(cur, wide)
            lines.append(line)
            cur = []

    chars = _visible_chars(list(_chars(page, glyphs, number)))
    if omit:
        chars = [c for c in chars if c is None or c.index not in omit]
    _logical_joined_arabic(chars)
    _logical_rtl_runs(chars)
    for c in chars:
        if c is not None:
            c.ch = _normalize_presentation(c.ch)  # after the reorder: NFKC of U+FEFB is "لا"
    wide = _wide_f(chars)
    for i, c in enumerate(chars):
        if c is None:
            broke = True
            continue
        if cur and c.rotated != cur[0].rotated:
            flush()
        elif cur and c.rotated:
            if _starts_rotated_line(cur, c):
                flush()  # rotated text: a row is a column of its own, see _starts_rotated_line
        elif cur and _starts_new_line(cur, c, lambda i=i: _tracking(chars, i), (top, bottom)):
            flush()
        elif cur and broke and c.x0 < cur[-1].x1 - 0.5:
            flush()  # a real break: the text went back left
        elif cur and broke:
            c.space_before = True  # pdfium broke the line mid-row (e.g. after a superscript)
        if cur and _ends_marker(cur[-1], c):
            c.space_before = True
        if cur and not c.space_before and not c.inked_gap and _run_break_is_space(cur[-1], c):
            c.space_before = c.gap_space = True  # a word space between two runs of differing style
        broke = False
        if cur:
            top, bottom = min(top, c.top), max(bottom, c.bottom)
        else:
            top, bottom = c.top, c.bottom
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
    # Chart evidence (see chart_marks): (kind, count) pairs such as ("bars", 6). Plain data.
    marks: tuple[tuple[str, int], ...] = ()

    @property
    def only_rules(self) -> bool:
        return self.rules == self.paths

    @property
    def fill_only(self) -> bool:
        """Solid shapes with no outlines: banners, backdrops, bars. Rules (thin lines, such
        as the underlines of directory headings) don't count as outlines; diagrams and charts
        have outlines, arrows and curves."""
        return self.outlines == 0 and self.fills > 0


class Fill(NamedTuple):
    """A path filled with a colour, as painted. Plain data, so it pickles. A later `order` is
    drawn on top, so where two fills overlap the reader sees the one with the higher order."""
    bbox: BBox  # top-left, crop-box coordinates, like every box
    rgb: tuple[int, int, int]
    shape: Literal["box", "mark"]  # "box": at most FILL_BOX_SEGMENTS segments; "mark": a drawn symbol
    order: int  # the path's place in the page's paint order
    # The outline of a straight-edged fill (a triangle, say), in order; () for a curved one,
    # whose box stands for it.
    points: tuple[tuple[float, float], ...] = ()

    def holds(self, x: float, y: float) -> bool:
        """Whether the fill paints the point: inside its box and, when it has an outline,
        inside that (even-odd)."""
        x0, y0, x1, y1 = self.bbox
        if not (x0 <= x <= x1 and y0 <= y <= y1):
            return False
        inside = False
        for (ax, ay), (bx, by) in zip(self.points, self.points[1:] + self.points[:1]):
            if (ay > y) != (by > y) and x < ax + (y - ay) * (bx - ax) / (by - ay):
                inside = not inside
        return inside or not self.points


# The fills a page keeps (see page_drawings_and_fills): visible (alpha above 0), not white (some
# channel below FILL_WHITE), FILL_MIN_WIDTH to FILL_MAX_WIDTH points wide, at most MAX_FILLS.
FILL_WHITE = 250
FILL_MIN_WIDTH = 4.0
FILL_MAX_WIDTH = 300.0
MAX_FILLS = 400
FILL_BOX_SEGMENTS = 5  # a rectangle, or a dot of four curves: move and four segments


class SubPath(NamedTuple):
    """One subpath of a path object, in top-left page points. Plain data, so it pickles."""
    kind: str  # line, rect, polyline, curve or point (see _kind)
    box: BBox
    fill: bool
    nline: int
    ncurve: int
    vertices: tuple[tuple[float, float], ...] = ()  # filled rects, polylines, curves: grid points
    points: tuple[tuple[float, float], ...] = ()  # a filled straight-edged subpath's points, in order


# A cluster needs this many paths before it is checked for chart marks: the smallest mark
# (four bars, four dots) takes four.
MARK_MIN_PATHS = 4
MARK_GRID = 0.5  # points: sizes and vertices closer than this are one value
TICK_MAX = 12.0  # a straight stroke this short (points) is an axis tick
DOT_MAX = 15.0  # a curve this small, and nearly square, is a dot
MAX_BARS_PER_ROW = 3  # one category's series side by side (grouped bars); more is a table row
TILE_GAP = 1.0  # points: cells this close end to end tile a row


def _grid(v: float) -> float:
    return round(v / MARK_GRID) * MARK_GRID


def _kind(pts: list[tuple[float, float]], nline: int, ncurve: int) -> str:
    """Classify one subpath by its segments (pts are its points, the first being its move)."""
    if ncurve:
        return "curve"
    grid = [(_grid(x), _grid(y)) for x, y in pts]
    if len(set(grid)) <= 1:
        return "point"
    if nline == 1 and len(set(grid)) == 2:
        return "line"
    xs = {p[0] for p in grid}
    ys = {p[1] for p in grid}
    if nline >= 3 and len(xs) <= 2 and len(ys) <= 2:
        return "rect"
    if nline == 1 and len(set(grid)) <= 2:
        return "line"
    return "polyline"


def _subpaths(obj: pdfium.PdfObject, matrix: pdfium.PdfMatrix,
              to_top: Callable[[float, float], tuple[float, float]]) -> list[SubPath]:
    """The subpaths of one path object, with its points mapped to the page by `matrix`."""
    fill_mode, stroke = ctypes.c_int(), ctypes.c_int()
    pdfium_c.FPDFPath_GetDrawMode(obj.raw, ctypes.byref(fill_mode), ctypes.byref(stroke))
    fill = fill_mode.value != 0
    groups: list[list[tuple[int, float, float]]] = []
    for i in range(pdfium_c.FPDFPath_CountSegments(obj.raw)):
        seg = pdfium_c.FPDFPath_GetPathSegment(obj.raw, i)
        x, y = ctypes.c_float(), ctypes.c_float()
        pdfium_c.FPDFPathSegment_GetPoint(seg, ctypes.byref(x), ctypes.byref(y))
        typ = pdfium_c.FPDFPathSegment_GetType(seg)
        if typ == pdfium_c.FPDF_SEGMENT_MOVETO or not groups:
            groups.append([])
        groups[-1].append((typ, *to_top(*matrix.on_point(x.value, y.value))))
    subs = []
    for g in groups:
        nline = sum(1 for t, _, _ in g if t == pdfium_c.FPDF_SEGMENT_LINETO)
        ncurve = sum(1 for t, _, _ in g if t == pdfium_c.FPDF_SEGMENT_BEZIERTO)
        pts = [(x, y) for _, x, y in g]
        kind = _kind(pts, nline, ncurve)
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        vertices = ()
        if fill and kind in ("curve", "polyline", "rect"):
            vertices = tuple({(_grid(x), _grid(y)) for x, y in pts})
        points = tuple(pts) if fill and not ncurve else ()
        subs.append(SubPath(kind, (min(xs), min(ys), max(xs), max(ys)), fill, nline, ncurve, vertices,
                            points))
    return subs


def _bars(rects: Sequence[SubPath], same: int, vary: int) -> int:
    """Filled rectangles sharing one size (box index `same`: 3 = height, 2 = width), at least
    three distinct lengths along the other, and in rows of at most MAX_BARS_PER_ROW along the
    stacking axis (a row is one category, or one category's series side by side). Table cells
    are not bars: cells tile a row (they touch end to end), and a table row holds more cells than
    a chart has series. A zebra band has one length; thin rules are no bars."""
    groups: dict[float, list[SubPath]] = {}
    for s in rects:
        size = s.box[same] - s.box[same - 2]
        if size > RULE_THICKNESS:
            groups.setdefault(_grid(size), []).append(s)
    if not groups:
        return 0
    members = max(groups.values(), key=len)
    lengths = {_grid(s.box[vary] - s.box[vary - 2]) for s in members}
    rows: dict[float, list[SubPath]] = {}
    for s in members:
        rows.setdefault(_grid(s.box[same - 2]), []).append(s)
    if len(members) < 4 or len(lengths) < 3 or len(members) > MAX_BARS_PER_ROW * len(rows):
        return 0
    for row in rows.values():
        row.sort(key=lambda s: s.box[vary - 2])
        if any(b.box[vary - 2] - a.box[vary] <= TILE_GAP for a, b in zip(row, row[1:])):
            return 0
    return len(members)


def chart_marks(subs: Sequence[SubPath]) -> tuple[tuple[str, int], ...]:
    """The chart marks in one drawing cluster, as (kind, count) pairs (EVIDENCE.md section 3):
    bars: >= 4 filled rectangles sharing a height or width, with >= 3 lengths along the other;
    dots: >= 4 small, nearly square curves of one size;
    wedges: >= 3 filled subpaths sharing a vertex, >= 2 of them curves (a pie's wedges share
    its centre);
    ticks: >= 10 straight strokes of at most TICK_MAX points.
    A banner or backdrop has none of these: its rectangles are few, and its lines are words."""
    marks: list[tuple[str, int]] = []
    rects = [s for s in subs if s.kind == "rect" and s.fill]
    bars = max(_bars(rects, 3, 2), _bars(rects, 2, 3))
    if bars:
        marks.append(("bars", bars))
    dots = Counter((_grid(s.box[2] - s.box[0]), _grid(s.box[3] - s.box[1])) for s in subs
                   if s.kind == "curve" and abs((s.box[2] - s.box[0]) - (s.box[3] - s.box[1])) <= 1.0
                   and s.box[2] - s.box[0] <= DOT_MAX)
    if dots and dots.most_common(1)[0][1] >= 4:
        marks.append(("dots", dots.most_common(1)[0][1]))
    sharing: dict[tuple[float, float], list[SubPath]] = {}
    for s in subs:
        for p in s.vertices:
            sharing.setdefault(p, []).append(s)
    wedges = max((len(m) for m in sharing.values()
                  if len(m) >= 3 and sum(1 for s in m if s.kind == "curve") >= 2), default=0)
    if wedges:
        marks.append(("wedges", wedges))
    ticks = sum(1 for s in subs if s.kind == "line"
                and max(s.box[2] - s.box[0], s.box[3] - s.box[1]) <= TICK_MAX)
    if ticks >= 10:
        marks.append(("ticks", ticks))
    return tuple(marks)


def _fills(subs: Sequence[SubPath], rgb: tuple[int, int, int], order: int) -> list[Fill]:
    """The areas one filled path paints, one per subpath, so a path of several rectangles gives
    each its own box. A subpath inside another is a hole (an outline ring, the counter of a
    letter): the path paints only the band between them, which no box describes, so it gives
    none (a star's black outline ring would otherwise hide the star it outlines)."""
    areas = [s for s in subs if s.kind not in ("point", "line")]
    if any(a is not b and b.box[0] <= a.box[0] and b.box[1] <= a.box[1]
           and a.box[2] <= b.box[2] and a.box[3] <= b.box[3] for a in areas for b in areas):
        return []
    return [Fill(tuple(round(v, 2) for v in s.box), rgb,
                 "box" if 1 + s.nline + s.ncurve <= FILL_BOX_SEGMENTS else "mark", order,
                 tuple((round(x, 2), round(y, 2)) for x, y in s.points))
            for s in areas if FILL_MIN_WIDTH <= s.box[2] - s.box[0] <= FILL_MAX_WIDTH]


def page_drawings(page: pdfium.PdfPage, max_paths: int = 5000) -> list[Drawing]:
    return page_drawings_and_fills(page, max_paths)[0]


def page_drawings_and_fills(page: pdfium.PdfPage, max_paths: int = 5000
                            ) -> tuple[list[Drawing], list[Fill]]:
    """Cluster the page's vector drawing operations, and keep its coloured fills in paint order.

    Boxes within MERGE_GAP points of each other are merged. Pages with more than
    `max_paths` paths are clustered from the first `max_paths` only, to bound the cost.
    """
    # [x0, top, x1, bottom, paths, rules, fills, strokes, outlines, members]: members are the
    # (path object, matrix to the page) pairs whose subpaths give the cluster's chart marks.
    clusters: list[list] = []
    fills: list[Fill] = []
    left, bottom_edge, right, top_edge = page.get_cropbox()
    rotation = page.get_rotation()

    def to_top(x: float, y: float) -> tuple[float, float]:
        return displayed((x - left, top_edge - y, x - left, top_edge - y),
                         right - left, top_edge - bottom_edge, rotation)[:2]

    for k, (obj, box, matrix) in enumerate(iter_placed(page, {pdfium_c.FPDF_PAGEOBJ_PATH})):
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
        if fill_mode.value and len(fills) < MAX_FILLS:
            r, g, b, a = (ctypes.c_uint() for _ in range(4))
            pdfium_c.FPDFPageObj_GetFillColor(obj.raw, r, g, b, a)
            rgb = (r.value, g.value, b.value)
            if a.value and min(rgb) < FILL_WHITE:
                fills += _fills(_subpaths(obj, matrix, to_top), rgb, k)[:MAX_FILLS - len(fills)]
        clusters.append([x0, top, x1, bottom, 1, int(rule), int(fill_mode.value != 0),
                         int(is_stroke), int(is_stroke and not rule), [(obj, matrix)]])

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
                    o[9].extend(c[9])
                    merged = True
                    break
            else:
                out.append(c)
        clusters = out
    drawings = []
    for c in clusters:
        marks: tuple[tuple[str, int], ...] = ()
        if c[4] >= MARK_MIN_PATHS and c[5] < c[4]:  # enough paths, and not only rules
            marks = chart_marks([s for obj, matrix in c[9] for s in _subpaths(obj, matrix, to_top)])
        drawings.append(Drawing((round(c[0], 2), round(c[1], 2), round(c[2], 2), round(c[3], 2)),
                                int(c[4]), int(c[5]), int(c[6]), int(c[7]), int(c[8]), marks=marks))
    return drawings, fills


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
    widgets: list[Widget] = field(default_factory=list)  # fillable form fields (extract.forms)
    # What one look at the page's pixels found (extract.scan): its image objects' kinds, and its
    # pictures, pen ink and rules. Nothing is rendered for a page with little image.
    scan: PageScan = field(default_factory=PageScan)
    fills: list[Fill] = field(default_factory=list)  # coloured fills in paint order (Fill)
    # The page's OCR word grades bound to its text layer (extract.ocrwords); None when reflow did
    # not OCR the page, or its grades are not current.
    words: PageWords | None = None
    # What pdfplumber read from a page the table finder parsed anyway (pagecontent.PageContent):
    # engine._extract hands it to the conversion's PageReader and clears it.
    plumber: object | None = field(default=None, repr=False, compare=False)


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


def extract_pages(path: Path, first: int = 1, last: int | None = None) -> Iterator[PageContent]:
    """Yield each page's lines, image boxes, icons and drawings, in page order.

    `first` and `last` (1-based, inclusive) select a run of pages; every page is extracted on
    its own, with no state carried from one to the next, so a page's content is the same
    whichever run it is extracted in."""
    from reflow.extract.scan import scan_page

    grades = read_sidecar(path).pages   # the OCR word grades, read once per call
    doc = pdfium.PdfDocument(path)
    glyphs = _GlyphNames(path)
    try:
        stop = len(doc) if last is None else min(last, len(doc))
        for i in range(max(first, 1) - 1, stop):
            page = doc[i]
            try:
                width, height = page.get_size()
                images, icons = page_images_and_icons(page)
                grade = grades.get(i + 1)
                omit = unreadable_layer(grade, page)
                if omit is None:            # a kept layer its grades no longer match: ungraded
                    grade, omit = None, frozenset()
                lines = page_lines(page, i + 1, glyphs, omit)
                words = bind_words(grade, page, lines) if grade is not None else None
                drawings, fills = page_drawings_and_fills(page)
                rulings = [d.bbox for d in drawings if d.only_rules]
                scan = scan_page(page, lines, words, images, rulings)
                for line, stroke in zip(lines, scan.strokes):
                    line.stroke = stroke
                yield PageContent(i + 1, width, height, lines, images, drawings, icons,
                                  scan=scan, fills=fills, words=words)
            finally:
                page.close()
    finally:
        glyphs.close()
        doc.close()
