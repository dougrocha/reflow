"""How far each word OCR read can be trusted, graded inside OCRmyPDF before the text layer exists (#83).

Tesseract scores every word it reads (hOCR's `x_wconf`, 0-100), and OCRmyPDF throws that away
once the text layer is drawn. This module keeps it. Loaded as an OCRmyPDF plugin
(`--plugin <this file>`), it takes over the engine's `generate_hocr`: it lets Tesseract read the
page, grades each word (`grade_words`), writes the grades with their boxes to
`<--reflow-evidence>/<page>.json`, and with `--reflow-drop on` removes the words it cannot read
from the hOCR (`clean_hocr`), so they never enter the text layer. A dropped word keeps its box in
the evidence, so the conversion can report it on its page.

  READ    the reading is confident: text, headings and the Contents
  DOUBT   printed as read, marked doubtful, never navigation
  UNREAD  not printed; its box is a review item

`ingest.ocr.ocr_pages` checks the evidence and keeps it beside the working copy as the sidecar
`ocr-words.json` (`write_sidecar`), tied to that PDF by its hash and to this policy by
POLICY_VERSION; `extract.ocrwords` binds the grades to the text layer's lines.

Stdlib and Pillow only, and no `reflow` import: the system Python that runs /usr/bin/ocrmypdf
has Pillow and no numpy, and loads this file by path. The venv imports it as an ordinary module.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import statistics
import tempfile
from collections.abc import Sequence
from dataclasses import asdict, dataclass, replace
from enum import StrEnum
from html.parser import HTMLParser
from pathlib import Path
from typing import Literal

from PIL import Image, ImageChops

# Bump when the grading changes what a sidecar means: an older sidecar then reads as stale.
POLICY_VERSION = 1
SIDECAR_NAME = "ocr-words.json"

# The grading policy (grade_words), set from the grade report over fixtures captured through
# OCRmyPDF itself (tests/ocr/test_grade_report.py).
READ_CONF = 80        # a word at or above this confidence is read, whatever its colour
UNREAD_CONF = 40      # below this nothing is printed
SHAPE_CONF = 60       # below this a token that is neither all letters nor all digits is unread
PEN_UNREAD = 0.5      # a doubtful word whose dark pixels are this chromatic is pen: unread
SCRIPT_HEIGHT = 1.5   # a doubtful word this many times the page's read height is script: unread
STRAY_CHARS = 3       # a read word this short...
STRAY_LINE = 0.6      # ...in a line whose words are this share unread is a stray of the script

# Pen colour (pen_share): a pixel darker than DARK is ink; one whose RGB channels spread by at
# least CHROMA is chromatic. The same values as the page scan's (extract.scan), which imports
# pen_share from here.
DARK = 180
CHROMA = 40

Mode = Literal["redo", "force"]


class Grade(StrEnum):
    READ = "read"
    DOUBT = "doubt"
    UNREAD = "unread"


@dataclass(frozen=True)
class RawWord:
    """One word of Tesseract's hOCR."""
    box: tuple[int, int, int, int]   # OCR image pixels, top-left origin
    text: str
    conf: int                        # x_wconf, 0..100
    line: int                        # index of its ocr_line in the page, in hOCR order
    id: str = ""                     # the hOCR element id, which clean_hocr removes by


@dataclass(frozen=True)
class Word:
    box: tuple[int, int, int, int]   # OCR image pixels
    text: str                        # Tesseract's reading
    conf: int                        # x_wconf 0..100
    grade: Grade
    pen: float | None                # chromatic share of the word's dark pixels; None on a grey image
    tall: float                      # box height / page median READ height
    struck: bool = False             # filled by #86
    underlined: bool = False         # filled by #86
    layer_text: str = ""             # what clean_hocr wrote: the text, or "" (dropped)
    line: int = 0                    # its hOCR line, for the stray-letters rule

    def to_dict(self) -> dict:
        d = asdict(self)
        d["box"], d["grade"] = list(self.box), self.grade.value
        return d

    @classmethod
    def from_dict(cls, d: dict) -> Word:
        return cls(box=tuple(int(v) for v in d["box"]), text=str(d["text"]), conf=int(d["conf"]),
                   grade=Grade(d["grade"]), pen=None if d.get("pen") is None else float(d["pen"]),
                   tall=float(d["tall"]), struck=bool(d.get("struck", False)),
                   underlined=bool(d.get("underlined", False)),
                   layer_text=str(d.get("layer_text", "")), line=int(d.get("line", 0)))


@dataclass(frozen=True)
class PageGrade:
    page: int                        # 1-based page of the input PDF, from OCRmyPDF's file name
    mode: Mode
    image_px: tuple[int, int]        # the OCR image's size, which the boxes are in
    words: tuple[Word, ...]
    tracked: bool = False            # #86: this page's own struck/underline gate

    def to_dict(self) -> dict:
        return {"page": self.page, "mode": self.mode, "image_px": list(self.image_px),
                "words": [w.to_dict() for w in self.words], "tracked": self.tracked}

    @classmethod
    def from_dict(cls, d: dict) -> PageGrade:
        mode = d["mode"]
        if mode not in ("redo", "force"):
            raise ValueError(f"unknown OCR mode {mode!r}")
        width, height = (int(v) for v in d["image_px"])
        return cls(int(d["page"]), mode, (width, height),
                   tuple(Word.from_dict(w) for w in d["words"]), bool(d.get("tracked", False)))


@dataclass(frozen=True)
class SidecarRead:
    status: Literal["ok", "absent", "corrupt", "stale"]   # stale: PDF hash or POLICY_VERSION differs
    pages: dict[int, PageGrade]                           # empty unless status == "ok"


# -- hOCR ---------------------------------------------------------------------------------------

_BBOX = re.compile(r"bbox (\d+) (\d+) (\d+) (\d+)")
_CONF = re.compile(r"x_wconf (\d+)")
_LINE_CLASSES = {"ocr_line", "ocr_header", "ocr_caption", "ocr_textfloat"}


class _HocrReader(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.words: list[RawWord] = []
        self._stack: list[str | None] = []   # per open span: "line", "word" or None
        self._line = -1
        self._word: dict | None = None

    def handle_starttag(self, tag, attrs):
        if tag != "span":
            return
        a = dict(attrs)
        classes = set((a.get("class") or "").split())
        title = a.get("title") or ""
        if classes & _LINE_CLASSES:
            self._line += 1
            self._stack.append("line")
        elif "ocrx_word" in classes and (box := _BBOX.search(title)):
            conf = _CONF.search(title)
            self._word = {"box": tuple(int(v) for v in box.groups()), "id": a.get("id") or "",
                          "conf": int(conf.group(1)) if conf else 0, "text": []}
            self._stack.append("word")
        else:
            self._stack.append(None)

    def handle_endtag(self, tag):
        if tag != "span" or not self._stack:
            return
        if self._stack.pop() == "word" and self._word is not None:
            w = self._word
            text = "".join(w["text"]).strip()
            if text:
                self.words.append(RawWord(w["box"], text, w["conf"], max(self._line, 0), w["id"]))
            self._word = None

    def handle_data(self, data):
        if self._word is not None:
            self._word["text"].append(data)


def parse_hocr(hocr: str) -> list[RawWord]:
    """Every word of the page's hOCR with text, in reading order."""
    reader = _HocrReader()
    reader.feed(hocr)
    reader.close()
    return reader.words


_WORD_SPAN = re.compile(r"<span\b[^>]*\bclass=['\"]ocrx_word['\"][^>]*>.*?</span>", re.S)
_ID = re.compile(r"\bid=['\"]([^'\"]+)['\"]")


_LINE_TAG = re.compile(r"<span\b[^>]*\bclass=['\"](?:%s)['\"][^>]*>"
                       % "|".join(sorted(_LINE_CLASSES)))


def clean_hocr(hocr: str, words: Sequence[Word], ids: Sequence[str]) -> str:
    """The hOCR without its UNREAD words: each word element whose id is graded UNREAD is removed,
    whole, so the text layer never holds it. `ids[i]` is the hOCR id of `words[i]` (RawWord.id).
    OCRmyPDF sizes a line's font from the height of its box, so a line that lost a word has the
    top of its box lowered to the top of the words it keeps (an upright line only; the bottom
    and the baseline, measured from it, stay). Every other element is kept as it was."""
    unread = {i for w, i in zip(words, ids) if w.grade is Grade.UNREAD and i}

    def clean(segment: str) -> str:
        kept: list[int] = []
        dropped = False
        def drop(m: re.Match[str]) -> str:
            nonlocal dropped
            tag = m.group(0)[:m.group(0).index(">")]
            found = _ID.search(tag)
            if found and found.group(1) in unread:
                dropped = True
                return ""
            if box := _BBOX.search(tag):
                kept.append(int(box.group(2)))
            return m.group(0)
        out = _WORD_SPAN.sub(drop, segment)
        line = _LINE_TAG.match(out)
        if not (dropped and kept and line) or "textangle" in line.group(0):
            return out
        box = _BBOX.search(line.group(0))
        if box is None or min(kept) <= int(box.group(2)):
            return out
        x0, _, x1, y1 = box.group(1), box.group(2), box.group(3), box.group(4)
        tag = line.group(0).replace(box.group(0), f"bbox {x0} {min(kept)} {x1} {y1}", 1)
        return tag + out[line.end():]

    cuts = [m.start() for m in _LINE_TAG.finditer(hocr)]
    edges = [0, *cuts, len(hocr)]
    return "".join(clean(hocr[a:b]) for a, b in zip(edges, edges[1:]))


# -- grading ------------------------------------------------------------------------------------

def _core(text: str) -> str:
    """The token without the punctuation and symbols around it ("ATTEST:" → "ATTEST")."""
    start, end = 0, len(text)
    while start < end and not text[start].isalnum():
        start += 1
    while end > start and not text[end - 1].isalnum():
        end -= 1
    return text[start:end]


_JOINERS = re.compile(r"(?<=[^\W\d_])['’-](?=[^\W\d_])")


def _plausible(text: str) -> bool:
    """Letters only or digits only, once the punctuation around it is set aside. An apostrophe
    or a hyphen between letters is part of a word ("owner's", "e-mail")."""
    core = _JOINERS.sub("", _core(text))
    return bool(core) and (core.isalpha() or core.isdigit())


def _height(box: tuple[int, int, int, int]) -> int:
    return max(1, box[3] - box[1])


def grade_words(raw: Sequence[RawWord], image: Image.Image | None) -> list[Word]:
    """The grades of one page's words, in order. The rules run in turn:

      1. conf >= READ_CONF: READ. Colour does not change it: printed colour read confidently
         stays text.
      2. conf < UNREAD_CONF, or conf < SHAPE_CONF and the token is neither letters nor digits
         ("6S512", "|87)88-HY"): UNREAD.
      3. otherwise DOUBT, but UNREAD when the word is pen-coloured (pen >= PEN_UNREAD) or script
         (tall >= SCRIPT_HEIGHT), unless a word of its line that rule 1 read, and that is longer
         than STRAY_CHARS, is coloured or as tall too: then the line is printed in colour or
         large type ("Carmel Area Wastewater District", a map's "CHAMBERLIN AVENUE").
      4. a READ word of at most STRAY_CHARS characters in a line whose words are at least
         STRAY_LINE UNREAD: UNREAD (stray confident letters of handwriting).

    `tall` is the word's height over the page's median READ height (1.0 when nothing is READ).
    No dictionary, no language list and no exception for capitals."""
    pens = pen_shares(image, [w.box for w in raw]) if image is not None else [None] * len(raw)
    read = [_height(w.box) for w in raw if w.conf >= READ_CONF]
    ref = statistics.median(read) if read else None
    talls = [round(_height(w.box) / ref, 3) if ref else 1.0 for w in raw]
    # Per line: whether a confidently read word (not a stray) is coloured, and whether one is tall.
    printed: dict[int, tuple[bool, bool]] = {}
    for w, pen, tall in zip(raw, pens, talls):
        if w.conf >= READ_CONF and len(_core(w.text) or w.text) > STRAY_CHARS:
            coloured, large = printed.get(w.line, (False, False))
            printed[w.line] = (coloured or (pen is not None and pen >= PEN_UNREAD),
                               large or tall >= SCRIPT_HEIGHT)
    words: list[Word] = []
    for w, pen, tall in zip(raw, pens, talls):
        coloured, large = printed.get(w.line, (False, False))
        if w.conf >= READ_CONF:
            grade = Grade.READ
        elif w.conf < UNREAD_CONF or (w.conf < SHAPE_CONF and not _plausible(w.text)):
            grade = Grade.UNREAD
        elif ((pen is not None and pen >= PEN_UNREAD and not coloured)
              or (tall >= SCRIPT_HEIGHT and not large)):
            grade = Grade.UNREAD
        else:
            grade = Grade.DOUBT
        words.append(Word(w.box, w.text, w.conf, grade, None if pen is None else round(pen, 3),
                          tall, line=w.line))
    by_line: dict[int, list[int]] = {}
    for i, w in enumerate(words):
        by_line.setdefault(w.line, []).append(i)
    for members in by_line.values():
        unread = sum(words[i].grade is Grade.UNREAD for i in members)
        if unread < STRAY_LINE * len(members):
            continue
        for i in members:
            if words[i].grade is Grade.READ and len(_core(words[i].text) or words[i].text) <= STRAY_CHARS:
                words[i] = replace(words[i], grade=Grade.UNREAD)
    return [replace(w, layer_text="" if w.grade is Grade.UNREAD else w.text) for w in words]


def _masks(image: Image.Image) -> tuple[Image.Image, Image.Image] | None:
    """(dark, chromatic) masks of the image, 255 where set; None when no pixel is chromatic."""
    rgb = image.convert("RGB")
    r, g, b = rgb.split()
    spread = ImageChops.subtract(ImageChops.lighter(ImageChops.lighter(r, g), b),
                                 ImageChops.darker(ImageChops.darker(r, g), b))
    chroma = spread.point(lambda v: 255 if v >= CHROMA else 0)
    if chroma.getbbox() is None:
        return None
    dark = rgb.convert("L").point(lambda v: 255 if v < DARK else 0)
    return dark, chroma


def _crop(box: Sequence[float], size: tuple[int, int]) -> tuple[int, int, int, int]:
    """The box in whole pixels, clipped to an image of `size`."""
    import math
    return (max(0, min(size[0], math.floor(box[0]))), max(0, min(size[1], math.floor(box[1]))),
            max(0, min(size[0], math.ceil(box[2]))), max(0, min(size[1], math.ceil(box[3]))))


def pen_shares(image: Image.Image, boxes: Sequence[Sequence[float]]) -> list[float | None]:
    """`pen_share` of each box, reading the image's colour once."""
    masks = _masks(image)
    if masks is None:
        return [None] * len(boxes)
    dark, chroma = masks
    out: list[float | None] = []
    for box in boxes:
        crop = _crop(box, dark.size)
        d = dark.crop(crop)
        total = d.histogram()[255]
        if not total:
            out.append(0.0)
            continue
        both = ImageChops.multiply(d, chroma.crop(crop)).histogram()[255]
        out.append(both / total)
    return out


def pen_share(image: Image.Image, box: Sequence[float]) -> float | None:
    """The chromatic share of the dark pixels in `box` (pixels of `image`): blue or purple ink
    against black type. None when the image has no chromatic pixel at all (a grey scan says
    nothing); 0.0 when the box holds no dark pixel."""
    return pen_shares(image, [box])[0]


# -- the sidecar --------------------------------------------------------------------------------

def sidecar_path(working: Path) -> Path:
    """Where the word grades of a working copy live: beside it."""
    return working.with_name(SIDECAR_NAME)


def file_hash(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _write_json(path: Path, value) -> None:
    """Write atomically: a temp file beside `path`, then a rename."""
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(value, f, ensure_ascii=False, separators=(",", ":"))
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def write_sidecar(working: Path, grades: Sequence[PageGrade]) -> None:
    """Keep `grades` beside the working copy, with the hash of the PDF they belong to."""
    _write_json(sidecar_path(working), {
        "pdf_sha256": file_hash(working), "policy": POLICY_VERSION,
        "pages": [g.to_dict() for g in sorted(grades, key=lambda g: g.page)]})


def read_sidecar(working: Path) -> SidecarRead:
    """The grades kept beside `working`. Never raises on bad input: no file is "absent", one that
    does not parse is "corrupt", and one written for another PDF or another POLICY_VERSION is
    "stale"; in each case there are no pages."""
    path = sidecar_path(working)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return SidecarRead("absent", {})
    except (OSError, ValueError):
        return SidecarRead("corrupt", {})
    try:
        if data["policy"] != POLICY_VERSION or data["pdf_sha256"] != file_hash(working):
            return SidecarRead("stale", {})
        pages = [PageGrade.from_dict(p) for p in data["pages"]]
    except OSError:
        return SidecarRead("absent", {})
    except (KeyError, TypeError, ValueError):
        return SidecarRead("corrupt", {})
    return SidecarRead("ok", {g.page: g for g in pages})


def read_evidence(path: Path) -> PageGrade:
    """One page's evidence file as the plugin wrote it; raises on anything malformed."""
    return PageGrade.from_dict(json.loads(path.read_text(encoding="utf-8")))


# -- the OCRmyPDF plugin ------------------------------------------------------------------------

_PAGE_FILE = re.compile(r"^(\d+)_")


def page_of(output_hocr: str | os.PathLike) -> int:
    """The 1-based page OCRmyPDF is reading, from the name it gives the page's files
    ("000003_ocr_hocr.hocr")."""
    m = _PAGE_FILE.match(Path(output_hocr).name)
    if m is None:
        raise ValueError(f"no page number in {Path(output_hocr).name!r}")
    return int(m.group(1))


def grade_page(input_file: Path, output_hocr: Path, mode: Mode, evidence: Path | None,
               drop: bool) -> PageGrade:
    """Grade the hOCR Tesseract wrote for the page image `input_file`, write the evidence file
    and, with `drop`, rewrite the hOCR without its UNREAD words."""
    hocr = output_hocr.read_text(encoding="utf-8")
    raw = parse_hocr(hocr)
    with Image.open(input_file) as image:
        image.load()
        size = image.size
        words = grade_words(raw, image)
    grade = PageGrade(page_of(output_hocr), mode, size, tuple(words))
    if evidence is not None:
        _write_json(Path(evidence) / f"{grade.page}.json", grade.to_dict())
    if drop:
        output_hocr.write_text(clean_hocr(hocr, words, [w.id for w in raw]), encoding="utf-8")
    return grade


def _option(options, name: str):
    value = getattr(options, name, None)
    if value is None:
        value = (getattr(options, "extra_attrs", None) or {}).get(name)
    return value


def _mode(options) -> Mode:
    return "redo" if getattr(options, "redo_ocr", False) else "force"


if importlib.util.find_spec("ocrmypdf") is not None:   # loaded by OCRmyPDF, not by the venv
    from ocrmypdf import hookimpl
    from ocrmypdf.builtin_plugins.tesseract_ocr import TesseractOcrEngine

    @hookimpl
    def add_options(parser):
        group = parser.add_argument_group("reflow", "Word grades for reflow")
        group.add_argument("--reflow-evidence", metavar="DIR", default=None,
                           help="write each page's word grades to DIR/<page>.json")
        group.add_argument("--reflow-drop", choices=("off", "on"), default="off",
                           help="leave unreadable words out of the text layer")

    class GradingEngine(TesseractOcrEngine):
        @staticmethod
        def generate_hocr(input_file, output_hocr, output_text, options):
            TesseractOcrEngine.generate_hocr(input_file, output_hocr, output_text, options)
            evidence = _option(options, "reflow_evidence")
            grade_page(Path(input_file), Path(output_hocr), _mode(options),
                       Path(evidence) if evidence else None,
                       _option(options, "reflow_drop") == "on")

    @hookimpl
    def get_ocr_engine(options):
        return GradingEngine()
