"""A chart's printed labels as its draft description, each one checked against the words printed
inside the figure.

A vision model's prose about a chart goes wrong about one time in three, and finding its numbers
inside the picture does not prove them: a real number is put beside the wrong label
(docs/alt-text-heldout.md). So no prose of a model is kept for one. The model copies the labels
(`LABEL_SCHEMA`), this module finds each in the words of the figure's own box (`read_words`: the
PDF's text layer, and Tesseract's reading of the same picture), and `draft` writes the sentences.
They state no value, no title and no type of chart.

A label is held to these rules, and one that fails is left out, never corrected:

  any      its words are printed next to each other, in its order, and none is cut by the box
  labels   a legend's entries or a pie's parts: two or more, all found, none holding a value
  axis     a horizontal one alone on its line in the lower half; a vertical one printed upright

A chart with no labels left has no draft. The model is asked for a title and a table's columns,
but neither is used: it gives an axis's unit or a legend's entry as a title, and too few tables
were measured. The question is the measured one, so it must not change without a new measurement."""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from concurrent.futures import Executor
from dataclasses import dataclass, field, replace
from pathlib import Path

import pypdfium2 as pdfium  # type: ignore[import-untyped]
import pypdfium2.raw as pdfium_c  # type: ignore[import-untyped]
from PIL import ImageChops, ImageOps

from reflow.ingest import witness
from reflow.model import BBox, Node, PageInfo
from reflow.pdfobjects import INVISIBLE, to_top_left
from reflow.text_quality import squash

CHARTS = ["bar chart", "stacked bar chart", "line chart", "pie chart", "area chart",
          "scatter plot", "combined bar and line chart"]
TYPES = [*CHARTS, "table", "diagram", "map", "other"]

LABELS_VERSION = 1   # part of the cache key: bump with any change to the prompt or the schema

LABEL_PROMPT = """You copy the printed labels of one chart or table from a PDF. Return JSON:
- type: what the image is.
- title: the title printed inside the image, at its top. Not a caption you only know from \
elsewhere, not a sentence, not a heading of one column.
- x_axis: the words naming the horizontal axis (such as "Year"), not its tick labels.
- y_axis: the words naming the vertical axis (such as "Number of cases"), not its tick labels.
- legend: each entry of the legend, in the order printed.
- columns: for a table, the column headings, left to right, each as printed.
Copy every word exactly as printed, complete, in the image's own language. Give an empty string \
or an empty list for anything that is not printed in the image. Never give data values, and \
never guess."""

_TEXT = {"type": "string"}
_TEXTS = {"type": "array", "items": _TEXT}
LABEL_SCHEMA = {
    "type": "object",
    "properties": {"type": {"type": "string", "enum": TYPES}, "title": _TEXT, "x_axis": _TEXT,
                   "y_axis": _TEXT, "legend": _TEXTS, "columns": _TEXTS},
    "required": ["type", "title", "x_axis", "y_axis", "legend", "columns"],
    "additionalProperties": False,
}

MAX_AXIS_WORDS = 8
MAX_LABELS = 12
WORD_GAP = 1.2          # of a line's height: a wider gap is between two labels, not two words
LINE_STEP = 2.0         # of a line's height: a wrapped label's next line starts within this
# The only characters a copy may add, lose or change: any other is part of what a label says
# ("<65", "±5", "mg/L", "₹crore"). A point, comma, colon or dash counts at a digit, a dash
# where it ends a word ("HER2-"), and the JOINS inside one ("C:N", "P(A|B)"). A
# footnote mark counts too: "PaLM 2-S*" names another model than "PaLM 2-S".
PLAIN = frozenset("\"'`\u2018\u2019\u201c\u201d()[]{};|_!?\u2026\u2022\u00b7.,:-")
JOINS = frozenset(".,:;|!?")
DASHES = str.maketrans({c: "-" for c in "\u2010\u2011\u2012\u2013\u2014\u2212"} | {"\u223c": "~"})
# printed alone, these are a legend's line or a point's mark as OCR reads it, unless at a number
MARKS = frozenset("-+~\u00b1\u2213\u2248\u00d7@\u00a9\u00ae\u00a2\u00b0")
LINES = frozenset("=\u2014")      # and these always
UNPAINTED = frozenset({INVISIBLE, 7})   # text render modes that draw nothing: hidden, clip only
RING = 3                # pixels around a word's box where its paper is looked for
HUE = 90                # of one channel, 0 to 255: two words' inks this far apart are two labels
INK = 16                # grey levels: a word that changes its page by no more does not show
EDGE = 0.5              # points: a word this close to the box's edge may be cut by it
# a value, not a name: money, a percentage, a thousands group or a decimal
VALUE = re.compile(r"[$€£]\s?\d|\d\s?%|\d,\d{3}|\d\.\d")


@dataclass(frozen=True)
class Printed:
    """A word printed in a figure, and its box in page points. One not `sure` shows in part, or
    lies on another: something is printed there, but it proves no label."""
    text: str
    box: BBox
    sure: bool = True
    colour: tuple[int, int, int] | None = field(default=None, compare=False)   # of its ink

    @property
    def upright(self) -> bool:
        """Set along the page's height, as a vertical axis's name is."""
        return len(_key(self.text)) >= 3 and _high(self.box) > 1.3 * _wide(self.box)


@dataclass(frozen=True)
class Labels:
    """The model's copy of a figure's labels, as it gave them."""
    type: str
    x_axis: str
    y_axis: str
    legend: tuple[str, ...]


def parse_labels(data: dict) -> Labels:
    """A model's JSON answer as Labels; a field of the wrong shape is empty."""
    def text(name: str) -> str:
        value = data.get(name)
        return squash(value) if isinstance(value, str) else ""

    def texts(name: str) -> tuple[str, ...]:
        value = data.get(name)
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            return ()
        return tuple(s for v in value if (s := squash(v)))
    return Labels(text("type"), text("x_axis"), text("y_axis"), texts("legend"))


def _wide(b: BBox) -> float:
    return b[2] - b[0]


def _high(b: BBox) -> float:
    return b[3] - b[1]


def _key(text: str) -> str:
    """A word as two readers of it agree: no case, no punctuation around or inside it."""
    return "".join(c for c in text.casefold() if c.isalnum() or c in "%#&$+\u20ac\u00a3\u00a5\u2030")


def _after(a: Printed, b: Printed) -> bool:
    """Whether `b` can be the word after `a` in one label: next to it on its line, under it on
    the next, or, for a label printed upright, above or below it in its column."""
    if a.upright or b.upright:
        size = min(_wide(a.box), _wide(b.box))
        gap = max(a.box[1], b.box[1]) - min(a.box[3], b.box[3])
        return abs(a.box[0] + a.box[2] - b.box[0] - b.box[2]) < size and gap < WORD_GAP * size
    size = max(1.0, min(_high(a.box), _high(b.box)))
    drop = (b.box[1] + b.box[3] - a.box[1] - a.box[3]) / 2
    if abs(drop) < 0.5 * size:
        return -0.3 * size <= b.box[0] - a.box[2] < WORD_GAP * size
    return 0 < drop < LINE_STEP * max(_high(a.box), _high(b.box)) and b.box[0] <= a.box[2]


def find(label: str, words: Sequence[Printed]) -> list[list[Printed]]:
    """Every place where `label` is printed: its words next to each other, in order."""
    keys = [k for part in label.split() if (k := _key(part))]
    read = [(k, w) for w in words if w.sure and (k := _key(w.text))]
    if not keys:
        return []
    runs: list[tuple[int, list[Printed]]] = []
    open_: list[tuple[int, list[Printed]]] = [(0, [])]     # words of the label read, their run
    while open_:
        longer: list[tuple[int, list[Printed]]] = []
        for at, run in open_:
            for k, w in read:
                # OCR joins words ("30,2023"): one printed word may be several of the label's
                n = next((n for n in range(1, 4) if "".join(keys[at:at + n]) == k
                          and at + n <= len(keys)), 0)
                if n and not any(w is r for r in run) and (not run or _after(run[-1], w)):
                    (runs if at + n == len(keys) else longer).append((at + n, [*run, w]))
        open_ = longer[:200]
    # a label set in two lines is one block: its second line reaches under its first
    return [run for _, run in runs if _block(run)
            and not _skips(run, words) and _as_printed(label, run, words)]


def _signed(text: str) -> str:
    """What a label says: all its characters but spaces and the PLAIN ones that change nothing."""
    text = " ".join(text.casefold().translate(DASHES).split())
    out = ""
    for m in re.finditer(r"\S", text):
        c, before, rest = m.group(), text[:m.start()], text[m.end():]
        if c in PLAIN:
            number = rest.lstrip()[:1].isdigit()
            if c == "-":
                ends = before[-1:].isalnum() and not rest[:1].strip()
                number = number or ends or before.rstrip()[-1:].isdigit()
            inside = c in JOINS and before[-1:].strip() and rest[:1].strip()
            if not inside and (c not in ".,:-" or not number):
                continue
        out += c
    return out


def _as_printed(label: str, run: list[Printed], words: Sequence[Printed]) -> bool:
    """Whether the label says what is printed at its run, with the symbols that stand alone
    beside the run's words."""
    own = {id(w) for w in run}
    beside: dict[int, list[Printed]] = {}      # by the place in the run they stand before
    for w in words:
        if id(w) in own or any(c.isalnum() for c in w.text) or set(w.text) <= LINES:
            continue
        mark = set(w.text.translate(DASHES)) <= MARKS
        if not mark and not _signed(w.text):
            if w.text == "|" and any(_level(a, b) and _level(w, b) and a.box[0] < w.box[0] < b.box[0]
                                     for a, b in zip(run, run[1:], strict=False)):
                return False             # "P(A | B)", or the rule between two columns
            continue
        for n, b in enumerate(run):
            key = _key(b.text)
            if b.upright:        # which way it reads is not known: the label must hold the symbol
                gap = max(w.box[1], b.box[1]) - min(w.box[3], b.box[3])
                if b.box[0] < (w.box[0] + w.box[2]) / 2 < b.box[2] and gap < WORD_GAP * _wide(b.box) \
                        and not (w.sure and (mark or _signed(w.text) in _signed(label))):
                    return False
            elif _level(w, b):
                gap = WORD_GAP * _high(b.box)
                left = w.box[0] <= b.box[0] < w.box[2] + gap and (not mark or key[:1].isdigit())
                right = b.box[0] <= w.box[0] < b.box[2] + gap and (not mark or key[-1:].isdigit())
                if left or right:
                    beside.setdefault(n if left else n + 1, []).append(w)
                    break
    said: list[Printed] = []
    for n in range(len(run) + 1):
        said += [*sorted(beside.get(n, []), key=lambda w: w.box[0]), *run[n:n + 1]]
    return all(w.sure for w in said) and _signed(label) == _signed(" ".join(w.text for w in said))


def _level(a: Printed, b: Printed) -> bool:
    """Whether the two stand on one line."""
    return abs(a.box[1] + a.box[3] - b.box[1] - b.box[3]) < _high(b.box)


def _skips(run: list[Printed], words: Sequence[Printed]) -> bool:
    """Whether a word is printed between two of the run's ("Capacity in MW" is not "Capacity MW"),
    on their line or where the label wraps."""
    own = {id(w) for w in run}
    for w in words:
        if id(w) in own or w.upright or not _key(w.text):
            continue
        for a, b in zip(run, run[1:], strict=False):
            if a.upright or b.upright:
                continue
            gap = WORD_GAP * _high(b.box)
            if _level(a, b):
                if _level(w, b) and a.box[0] < w.box[0] < b.box[0]:
                    return True
            elif (_level(w, a) and a.box[0] < w.box[0] and w.box[0] - a.box[2] < gap
                  or _level(w, b) and w.box[0] < b.box[0] and b.box[0] - w.box[2] < gap
                  or a.box[3] <= (w.box[1] + w.box[3]) / 2 <= b.box[1]
                  and min(a.box[2], w.box[2]) > max(a.box[0], w.box[0])):
                return True
    return False


def _block(run: list[Printed]) -> bool:
    inks = [w.colour for w in run if w.colour]
    if any(max(abs(x - y) for x, y in zip(a, b, strict=True)) > HUE for a in inks for b in inks):
        return False                    # two labels told apart by colour, as legends are
    lines: list[list[Printed]] = []
    for w in run:
        if lines and abs(w.box[1] - lines[-1][-1].box[1]) < 0.5 * max(1.0, _high(w.box)):
            lines[-1].append(w)
        else:
            lines.append([w])
    if any(w.upright for w in run):
        return True
    boxes = [_union(line) for line in lines]
    return all(min(a[2], b[2]) - max(a[0], b[0]) > 0 for a, b in zip(boxes, boxes[1:], strict=False))


def _union(run: Sequence[Printed]) -> BBox:
    return (min(w.box[0] for w in run), min(w.box[1] for w in run),
            max(w.box[2] for w in run), max(w.box[3] for w in run))


def _whole(run: Sequence[Printed], box: BBox) -> bool:
    """Whether no word of the run touches the figure's edge, where the crop may have cut it."""
    b = _union(run)
    return (b[0] > box[0] + EDGE and b[1] > box[1] - EDGE
            and b[2] < box[2] - EDGE and b[3] < box[3] + EDGE)


def _beside(run: Sequence[Printed], words: Sequence[Printed]) -> list[Printed]:
    """The other words printed at the height of one of the run's."""
    own = {id(w) for w in run}
    return [w for w in words if id(w) not in own and not w.upright and _key(w.text)
            and any(r.box[1] < (w.box[1] + w.box[3]) / 2 < r.box[3] for r in run)]


def _labels(entries: Sequence[str], words: Sequence[Printed], box: BBox) -> bool:
    if not 2 <= len(entries) <= MAX_LABELS or len({_signed(e) for e in entries}) < len(entries):
        return False
    return all(any(c.isalpha() for c in e) and not VALUE.search(e)
               and any(_whole(r, box) for r in find(e, words)) for e in entries)


def _axis(name: str, words: Sequence[Printed], box: BBox, upright: bool) -> bool:
    parts = name.split()
    if not parts or len(parts) > MAX_AXIS_WORDS or VALUE.search(name) or _key(parts[0]).isdigit() \
            or sum(any(c.isdigit() for c in w) for w in parts) > 1 \
            or not any(sum(c.isalpha() for c in w) > 1 and not any(c.isdigit() for c in w)
                       for w in parts):
        return False         # no name, a value ("100 kg"), or a row of ticks
    for run in find(name, words):
        if not _whole(run, box):
            continue
        if upright:
            if all(w.upright for w in run if len(_key(w.text)) >= 3) and any(
                    w.upright for w in run):
                return True
        elif (not any(w.upright for w in run) and not _beside(run, words)
              and _union(run)[1] > box[1] + 0.5 * _high(box)):
            return True
    return False


def draft(labels: Labels, sources: Sequence[Sequence[Printed]], box: BBox
          ) -> tuple[str, str] | str:
    """A chart's (alt, description) from the labels that hold, or why there is none. `sources`
    are readings of the figure's words (`read_words`), each checked on its own."""
    if labels.type not in CHARTS:
        return "the model's two answers disagree on what the figure is"

    def held(check: Callable[[Sequence[Printed]], bool]) -> bool:
        return any(check(words) for words in sources if words)

    entries = labels.legend if held(lambda w: _labels(labels.legend, w, box)) else ()
    if not entries:
        return "no labels were found in the figure as the model copied them"
    x = labels.x_axis if held(lambda w: _axis(labels.x_axis, w, box, False)) else ""
    y = labels.y_axis if held(lambda w: _axis(labels.y_axis, w, box, True)) else ""
    said = [f"Vertical axis: {y}."] if y else []
    said += [f"Horizontal axis: {x}."] if x else []
    said += [f"Labels include {'; '.join(entries)}.", VALUES]
    return _short("Chart with labels including ", entries), " ".join(said)


MAX_SENTENCE = 150
VALUES = "The values are not described."


def _short(start: str, names: Sequence[str]) -> str:
    """`start` and as many whole names as fit in an alt."""
    for n in range(len(names), 0, -1):
        if len(text := f"{start}{'; '.join(names[:n])}.") <= MAX_SENTENCE:
            return text
    return f"{start.split(' with ')[0]}."


# --- the words printed in a figure ------------------------------------------------------------

READ_SCALE = 4.0   # px per point, and PAD white px around the crop, as figure_text reads one
PAD = 8
BREAKS = "\ufffe\x00\x02\xad"   # characters pdfium puts where a word is broken


def _render(page, mode: str = "L"):
    bitmap = page.render(scale=READ_SCALE)
    try:
        return bitmap.to_pil().convert(mode)
    finally:
        bitmap.close()


def _coloured(words: list[Printed], rgb, at: tuple[int, int] = (0, 0)) -> list[Printed]:
    """The words, each with the colour of its ink in `rgb`, the page rendered at READ_SCALE (or the
    part of it from pixel `at`): the pixels of its box farthest from its paper, the commonest colour of a ring just outside it."""
    out = []
    for w in words:
        x0, y0, x1, y1 = (round(v * READ_SCALE) - at[i % 2] for i, v in enumerate(w.box))
        x0, y0 = min(max(0, x0), rgb.width - 1), min(max(0, y0), rgb.height - 1)
        x1, y1 = min(x1, rgb.width), min(y1, rgb.height)      # past the edge, Pillow pads black
        crop = rgb.crop((x0, y0, max(x0 + 1, x1), max(y0 + 1, y1)))
        counts = crop.getcolors(crop.width * crop.height)
        ring = [rgb.getpixel((min(max(0, x), rgb.width - 1), min(max(0, y), rgb.height - 1)))
                for x in range(x0 - RING, x1 + RING + 1, 2) for y in (y0 - RING, y1 + RING)]
        ring += [rgb.getpixel((min(max(0, x), rgb.width - 1), min(max(0, y), rgb.height - 1)))
                 for y in range(y0 - RING, y1 + RING + 1, 2) for x in (x0 - RING, x1 + RING)]
        paper = max(set(ring), key=ring.count)
        far = [(max(abs(c - p) for c, p in zip(px, paper, strict=True)), n, px) for n, px in counts]
        most = max(d for d, _, _ in far)
        ink = [(n, px) for d, n, px in far if d >= 0.7 * most] if most > INK else []
        total = sum(n for n, _ in ink)
        colour = tuple(round(sum(n * px[i] for n, px in ink) / total) for i in range(3)) if ink else None
        out.append(replace(w, colour=colour))
    return out


def _text_ink(page, textpage, grey):
    """What the page's text alone adds to `grey`, its render: hidden, clipped, covered or clear
    text adds nothing, whatever is drawn behind it. It switches the page's text off, and a
    `textpage` opened after that would read none."""
    for i in range(textpage.count_chars()):
        if obj := pdfium_c.FPDFText_GetTextObject(textpage.raw, i):
            pdfium_c.FPDFPageObj_SetIsActive(obj, False)
    return ImageChops.difference(grey, _render(page))


def _apart(words: list[Printed]) -> list[Printed]:
    """The words, not sure of two different ones set on the same spot (a label covered and
    set again): the ink there may be either's."""
    order = sorted(range(len(words)), key=lambda i: words[i].box[0])
    unsure: set[int] = set()
    for n, i in enumerate(order):
        a = words[i]
        for j in order[n + 1:]:
            b = words[j]
            if b.box[0] >= a.box[2]:
                break
            wide = min(a.box[2], b.box[2]) - b.box[0]
            high = min(a.box[3], b.box[3]) - max(a.box[1], b.box[1])
            least = min(_wide(a.box) * _high(a.box), _wide(b.box) * _high(b.box))
            if high > 0 and wide * high > 0.3 * least and a.text != b.text:
                unsure |= {i, j}
    return [replace(w, sure=False) if i in unsure else w for i, w in enumerate(words)]


def _layer(page, textpage, box: BBox, ink) -> list[Printed]:
    """The text layer's words whose middle lies in `box`, in page points, that show in `ink`
    (`_text_ink`). No words when the page's crop box is not the box pdfium renders (it reaches past the media box): its words
    would be placed beside the picture's."""
    if any(abs(a - b) > 0.01 for a, b in zip(page.get_cropbox(), page.get_bbox(), strict=True)):
        return []
    words: list[Printed] = []
    text, at = "", None
    shown: list[bool] = []       # whether each character of `text` left ink

    def shows(b: BBox) -> bool:
        x0, y0, x1, y1 = (round(v * READ_SCALE) for v in b)
        x0, y0 = min(max(0, x0), ink.width - 1), min(max(0, y0), ink.height - 1)
        return ink.crop((x0, y0, max(x0 + 1, x1), max(y0 + 1, y1))).getextrema()[1] > INK

    def flush() -> None:
        nonlocal text, at
        if text and at is not None:
            x, y = (at[0] + at[2]) / 2, (at[1] + at[3]) / 2
            edge = 1 if _key(text) else 0    # a sign outside the picture is not the label's
            if box[0] - edge <= x <= box[2] + edge and box[1] - edge <= y <= box[3] + edge \
                    and any(shown):
                words.append(Printed(text, at, all(shown)))
        text, at = "", None
        shown.clear()

    for i in range(textpage.count_chars()):
        ch = chr(pdfium_c.FPDFText_GetUnicode(textpage.raw, i))
        obj = pdfium_c.FPDFText_GetTextObject(textpage.raw, i)
        hidden = obj and pdfium_c.FPDFTextObj_GetTextRenderMode(obj) in UNPAINTED
        if ch.isspace() or ch in BREAKS or hidden:   # an OCR layer is not what is printed
            flush()
            continue
        b = to_top_left(page, textpage.get_charbox(i, loose=True))
        if at is not None:
            high = max(1.0, _high(at))
            if b[0] - at[2] > 0.3 * high or abs(b[1] - at[1]) > 0.6 * high:
                flush()
        text += ch
        # its tight box: the loose one reaches into the next character's ink
        shown.append(shows(to_top_left(page, textpage.get_charbox(i))))
        at = b if at is None else (min(at[0], b[0]), min(at[1], b[1]),
                                   max(at[2], b[2]), max(at[3], b[3]))
    flush()
    return _apart(words)


def on_page(box: BBox, page: PageInfo) -> BBox | None:
    """The part of a figure's box on its page: what its crop shows, and whose edge may cut a label.
    None when it lies off the page."""
    x0, y0 = max(0.0, box[0]), max(0.0, box[1])
    x1, y1 = min(page.width, box[2]), min(page.height, box[3])
    return (x0, y0, x1, y1) if x0 < x1 and y0 < y1 else None


def read_words(working: Path, figures: Sequence[tuple[Node, BBox]], langs: tuple[str, ...] | None, *, lock,
               executor: Executor | None = None,
               reader: Callable[[witness.Read], tuple[witness.WitnessWord, ...]] | None = None
               ) -> dict[str, list[list[Printed]]]:
    """Each figure's printed words by its id, read twice: the text layer's, and Tesseract's of
    its picture as scattered words (none without `langs`, and none for a picture it could not
    read). The boxes are `on_page`. `lock` is pdfium's, released while Tesseract reads on `executor`."""
    placed = [(n, box, n.page) for n, box in figures if n.page]
    out: dict[str, list[list[Printed]]] = {}
    reads: list[witness.Read] = []
    pictures: list = []          # each read's figure in colour, and the pixel it starts at
    with lock:
        pdf = pdfium.PdfDocument(working)
        try:
            for number in sorted({page for _, _, page in placed}):
                page = pdf[number - 1]
                textpage = page.get_textpage()
                try:
                    rgb = _render(page, "RGB")
                    grey = rgb.convert("L")
                    ink = _text_ink(page, textpage, grey)
                    for n, box, at in placed:
                        if at != number:
                            continue
                        out[n.id] = [_coloured(_layer(page, textpage, box, ink), rgb)]
                        if langs is not None:
                            pixels = [max(0, round(v * READ_SCALE)) for v in box]
                            crop = grey.crop(pixels)
                            pictures.append((rgb.crop(pixels), (pixels[0], pixels[1])))
                            reads.append(witness.Read(ImageOps.expand(crop, PAD, 255), langs,
                                                      READ_SCALE, sparse=True))
                finally:
                    textpage.close()
                    page.close()
        finally:
            pdf.close()
    if reads:
        got = witness.read_images(reads, executor=executor, reader=reader)
        in_order = sorted(placed, key=lambda p: p[2])   # as the pages were read
        for (n, box, _), words, (picture, at) in zip(in_order, got, pictures, strict=True):
            if isinstance(words, Exception):
                continue
            dx, dy = box[0] - PAD / READ_SCALE, box[1] - PAD / READ_SCALE
            out[n.id].append(_coloured([Printed(w.text, (w.box[0] + dx, w.box[1] + dy,
                                                         w.box[2] + dx, w.box[3] + dy))
                                        for w in words], picture, at))
    return out
