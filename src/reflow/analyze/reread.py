"""Under `--assist local`, the lines OCR was unsure of, read again by the transcriber of
analyze.assist, through its reader, checks and cache.

A segment is the words of one Tesseract line that one node holds (text_evidence._owners), so a
table row is read cell by cell. It is read again when OCR doubted one of its words, or left out
a word on its row: a word OCR could not read, or writing over the print ("ap ted" under "HB 40").
Its crop is its row, with the left-out words of its own line but those of an unread crop, which
analyze.assist reads, and nothing else of the page.

A reading replaces the segment's words in the node only when it passes analyze.assist.check and
agrees with what OCR read with confidence: every such word's letters and digits, in order. So no
number OCR read with confidence is lost or changed, and a decimal point it dropped can come
back ("13614" is "136.14"). The node is then AI-drafted, and its fact lists each crop it was
read from, what OCR read there and what the model read.

On a tracked-change page, a struck word OCR could not read is a point between its brackets
("a [] statutory"). Its own crop is read, and a reading of one word goes between the brackets,
struck ("a [or] statutory"). The strike reads as a bar through a letter ("θr"), so a barred
letter is read as its own.
"""

from __future__ import annotations

import io
import re
import statistics
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

import pypdfium2 as pdfium  # type: ignore[import-untyped]
from PIL import Image

from reflow import geometry
from reflow.analyze import ask
from reflow.analyze.assist import SCALE, Problem, Read, Transcriber, read
from reflow.analyze.text_evidence import _find, _owners, _printed, _reading
from reflow.analyze.vision import ProviderUnavailable
from reflow.extract.ocrwords import GradedWord, PageWords
from reflow.ingest.ocr_trust import Grade
from reflow.model import BBox, Document, Mark, Node, Role, is_model_text, mark_ai_draft, mark_order

if TYPE_CHECKING:
    from reflow.extract.pages import PageContent
    from reflow.run import Run

PAD = 2.0   # points around a crop: Tesseract's boxes are tight to the ink
# A digit between two small letters is a letter misread ("w1th"), however sure OCR was.
MISREAD = re.compile(r"[a-z][0-9][a-z]")
# Marks of a tracked change: a reading never replaces words that carry one.
TRACKED = frozenset({"ins", "del", "del-unread", "fix"})
# Markdown emphasis around words, which the prompt's Markdown may add to a line ("_HB 40_" on a
# filled blank); a lone mark is the print's own ("Atwood*").
EMPHASIS = re.compile(r"(?<!\S)(\*\*|__|\*|_)(?=\S)(.+?)(?<=\S)\1(?!\w)")
# A Markdown table's rule: a line read as a table is the model's layout, not the line.
TABLE_RULE = re.compile(r"^\s*\|?\s*:?-{3,}", re.MULTILINE)
# A struck letter as a model reads it, barred by the strike, and the letter under the bar.
BARRED = str.maketrans("θΘøØ∅ŧƀđħɨłƶɇ", "oOoOotbdhilze")


@dataclass(frozen=True)
class Segment:
    node: Node
    start: int                 # node.text[start:end] is OCR's reading of it
    end: int
    boxes: tuple[BBox, ...]    # what the crop shows: the row, then left-out words of its line
    sure: tuple[str, ...]      # what OCR read with confidence, in order
    struck: bool = False       # a struck word left out: a point between its brackets
    table: Node | None = None  # a cell's table, which shows the cell's label (render.html)


def _squeeze(text: str) -> str:
    return "".join(c for c in text.casefold() if c.isalnum())


def agrees(reading: str, sure: Sequence[str]) -> bool:
    """Whether `reading` holds the letters and digits of every word of `sure`, in order, case
    and spacing apart ("HOWTO" is in "HOW TO"); a word with digits as all the digits of a word
    of the reading, there: "13614" is "136.14", never "9136140"."""
    tokens = reading.split()
    starts, hay = [], ""
    for token in tokens:
        starts.append(len(hay))
        hay += _squeeze(token)
    at = 0
    for word in sure:
        if digits := _digits(word):
            k = next((k for k, t in enumerate(tokens) if starts[k] >= at
                      and _digits(t) == digits and _squeeze(word) in _squeeze(t)), None)
            if k is None:
                return False
            at = starts[k] + len(_squeeze(tokens[k]))
        else:
            at = hay.find(_squeeze(word), at)
            if at < 0:
                return False
            at += len(_squeeze(word))
    return True


def _digits(word: str) -> str:
    return "".join(c for c in word if c.isdigit())


def _doubtful(word: GradedWord) -> bool:
    return (word.grade is Grade.DOUBT and not word.unconfirmed) or bool(MISREAD.search(word.text))


def _sure(word: GradedWord) -> bool:
    return word.grade is Grade.READ and not MISREAD.search(word.text)


def _offsets(node: Node, words: list[GradedWord]) -> list[int]:
    """Where each of the node's printed words starts in its text, in order: -1 when it is
    not there (lost to an edit), -2 when it is its printed marker's ("¢", "(2)")."""
    text, marker = node.text or "", str(node.attrs.get("marker") or "")
    cursor, out = 0, []
    for word in words:
        at = _find(text, _printed(word), cursor)
        if at >= 0:
            cursor = at + len(_printed(word))
        elif _find(marker, _printed(word), 0) >= 0:
            at = -2
        out.append(at)
    return out


def segments(doc: Document, words: dict[int, PageWords]) -> list[tuple[int, Segment]]:
    """The segments to read again, with their pages, in page order."""
    crops: dict[int, list[BBox]] = {}
    for node in doc.root.walk():
        if node.role == Role.FIGURE and node.page and node.bbox and (
                node.attrs.get("unread") or node.attrs.get("kind") == "signature"):
            crops.setdefault(node.page, []).append(node.bbox)
    parent = {id(c): p for p in doc.root.walk() for c in p.children}

    def ancestors(node: Node) -> list[Node]:
        out = []
        while (node := parent.get(id(node))) is not None:   # type: ignore[assignment]
            out.append(node)
        return out

    # A caption renders with no label of its own: it is left as OCR read it. So is a figure's
    # text, but the labels it lists (render.html).
    by_page: dict[int, list[Node]] = {}
    for n in doc.root.walk():
        if (n.page in words and n.bbox and n.text and n.attrs.get("ocr") == "graded"
                and not is_model_text(n) and n.role != Role.CAPTION
                and (n.attrs.get("figure_label")
                     or all(a.role != Role.FIGURE for a in ancestors(n)))):
            by_page.setdefault(n.page, []).append(n)
    out: list[tuple[int, Segment]] = []
    for number, page in sorted(words.items()):
        if page.status == "misaligned":
            continue
        nodes = by_page.get(number, [])
        left_out = [w for w in page.omitted if not w.struck]
        # A line is doubtful as a whole: "LI N E 24a" is sure of itself in a line that is not.
        doubtful = ({w.ocr_line for w in page.words if w.layer_text and _doubtful(w)}
                    | {w.ocr_line for w in left_out})
        read_whole = {id(w) for w in left_out
                      if any(geometry.centre_in(w.bbox, c) for c in crops.get(number, ()))}
        owners = _owners(nodes, page)
        for node in nodes:
            owned = owners.get(id(node), [])
            table = (next((a for a in ancestors(node) if a.role == Role.TABLE), None)
                     if node.role in (Role.TD, Role.TH) else None)
            printed = [w for w in owned if w.layer_text and w.grade is not Grade.UNREAD]
            at = _offsets(node, printed)
            rows: dict[int, list[int]] = {}
            for i, w in enumerate(printed):
                if at[i] != -2:
                    rows.setdefault(w.ocr_line, []).append(i)
            for line, members in rows.items():
                if segment := _segment(node, line, [printed[i] for i in members],
                                       [at[i] for i in members], left_out, read_whole,
                                       line in doubtful, table):
                    out.append((number, segment))
            if page.tracked:
                out += [(number, s) for s in _struck(node, owned, table)]
    return out


def _segment(node: Node, line: int, words: list[GradedWord], at: list[int],
             left_out: list[GradedWord], read_whole: set[int], doubtful: bool,
             table: Node | None) -> Segment | None:
    # Its row runs across its words, from their median top to their median bottom: a box OCR
    # drew through the next line ("or" 13 points tall on a 4-point line) is not the line.
    text = node.text or ""

    def tracked(a: int, w: GradedWord) -> bool:
        return any(m.kind in TRACKED and m.start < a + len(_printed(w)) and m.end > a
                   for m in node.marks)
    # A word at either end that carries a tracked change stays as OCR read it.
    while words and tracked(at[0], words[0]):
        words, at = words[1:], at[1:]
    while words and tracked(at[-1], words[-1]):
        words, at = words[:-1], at[:-1]
    if not words or min(at) < 0:
        return None
    row = (min(w.bbox[0] for w in words), statistics.median(w.bbox[1] for w in words),
           max(w.bbox[2] for w in words), statistics.median(w.bbox[3] for w in words))
    gaps = [w for w in left_out if geometry.intersects(w.bbox, row)]
    if not (doubtful or gaps):
        return None
    # The crop shows the words OCR left out of this line in the node's width: before, between
    # and after the words it kept ("Atwood* 1914-1918"), not another cell's.
    shown = [w for w in left_out if w.ocr_line == line and id(w) not in read_whole
             and w.bbox[1] < row[3] and w.bbox[3] > row[1]
             and node.bbox is not None and node.bbox[0] <= (w.bbox[0] + w.bbox[2]) / 2 <= node.bbox[2]]
    start, end = min(at), max(a + len(_printed(w)) for a, w in zip(at, words, strict=True))
    rest = text[start:end]
    for a, w in sorted(zip(at, words, strict=True), key=lambda p: -p[0]):
        rest = rest[:a - start] + rest[a - start + len(_printed(w)):]
    if rest.strip() or any(m.kind in TRACKED and m.start < end and m.end > start
                           and (m.start != m.end or start < m.start < end) for m in node.marks):
        return None   # the span holds more than this line's words, or a tracked change
    return Segment(node, start, end,
                   (row, *(w.bbox for w in shown)),
                   tuple(w.text for w in words if _sure(w)), table=table)


def _struck(node: Node, owned: list[GradedWord], table: Node | None) -> list[Segment]:
    """The struck words left out between their kept brackets, each paired with its point in
    the node (text_evidence._tracked_marks puts it right after the "["), in reading order."""
    text = node.text or ""
    words = [w for w in _reading(owned) if w.struck and w.grade is Grade.UNREAD
             and w.layer_text.startswith("[")]
    points = [m.start for m in node.marks
              if m.kind == "del-unread" and m.start > 0 and text[m.start - 1] == "["]
    if not words or len(words) != len(points):
        return []
    return [Segment(node, p, p, (w.bbox,), (), struck=True, table=table)
            for w, p in zip(words, points, strict=True)]


def _crop(image: Image.Image, boxes: Sequence[BBox], width: float, height: float) -> bytes:
    """The boxes, padded, on white: the row and its left-out words, and no other ink."""
    def scaled(b: BBox) -> tuple[int, int, int, int]:
        return (round(max(b[0] - PAD, 0) * SCALE), round(max(b[1] - PAD, 0) * SCALE),
                round(min(b[2] + PAD, width) * SCALE), round(min(b[3] + PAD, height) * SCALE))
    pieces = [scaled(b) for b in boxes]
    whole = (min(b[0] for b in pieces), min(b[1] for b in pieces),
             max(b[2] for b in pieces), max(b[3] for b in pieces))
    out = Image.new(image.mode, (int(whole[2] - whole[0]), int(whole[3] - whole[1])), "white")
    for s in pieces:
        out.paste(image.crop(s), (int(s[0] - whole[0]), int(s[1] - whole[1])))
    buf = io.BytesIO()
    out.save(buf, "PNG")
    return buf.getvalue()


def crops(found: list[tuple[int, Segment]], working: Path) -> list[bytes]:
    """Each segment's crop, rendered at assist.SCALE. Caller holds the pdfium lock."""
    out: list[bytes] = []
    pdf = pdfium.PdfDocument(working)
    try:
        for number in dict.fromkeys(page for page, _ in found):
            p = pdf[number - 1]
            try:
                image, size = p.render(scale=SCALE).to_pil(), (p.get_width(), p.get_height())
            finally:
                p.close()
            out += [_crop(image, s.boxes, *size) for page, s in found if page == number]
    finally:
        pdf.close()
    return out


def _clean(text: str, struck: bool) -> str:
    """The reading as one line, without Markdown emphasis; a struck word without the brackets
    or strike a model may add."""
    text = " ".join(text.split())
    return text.strip("[]~*_ ").translate(BARRED) if struck else EMPHASIS.sub(r"\2", text)


def apply(found: list[tuple[int, Segment]], images: list[bytes], provider: Transcriber,
          cache_path: Path) -> dict[str, int]:
    """Read each segment; put each reading that passes in place of OCR's, and label its node.
    A reading that is OCR's own changes nothing ("unchanged")."""
    stats = {"drafted": 0, "cached": 0, "unchanged": 0, "rejected": 0, "failed": 0}
    passed: dict[int, list[tuple[Segment, str]]] = {}
    unavailable = False
    with ask.Store(cache_path).saving() as store:
        for (_, segment), image in zip(found, images, strict=True):
            def fits(raw: str, segment: Segment = segment) -> bool:
                text = _clean(raw, segment.struck)
                return (len(text.split()) == 1 if segment.struck
                        else agrees(text, segment.sure) and not TABLE_RULE.search(raw))
            try:
                outcome = read(image, provider, store, True, call=not unavailable, agrees=fits)
            except ProviderUnavailable:
                unavailable, outcome = True, Read(None)
            if outcome.result is None:
                failed = not outcome.problems or set(outcome.problems) == {Problem.FAILED}
                stats["failed" if failed else "rejected"] += 1
                continue
            text = _clean(outcome.result.text, segment.struck)
            if text == (segment.node.text or "")[segment.start:segment.end]:
                stats["unchanged"] += 1
                continue
            stats["cached" if outcome.cached else "drafted"] += 1
            passed.setdefault(id(segment.node), []).append((segment, text))
        store.save(force=True)
    for readings in passed.values():
        _place(readings, provider)
    return stats


def _place(readings: list[tuple[Segment, str]], provider: Transcriber) -> None:
    """Put a node's readings in place of OCR's, the last first so that the offsets of the others
    hold (a line before a struck point at its start), and label the node AI-drafted with each
    crop and both readings."""
    node = readings[0][0].node
    done: list[tuple[BBox, str, str]] = []   # each line's crop, OCR's reading and the model's
    for segment, text in sorted(readings, key=lambda r: (-r[0].start, -r[0].end)):
        old = node.text or ""
        done.insert(0, (segment.boxes[0], old[segment.start:segment.end], text))
        node.marks = [m for m in node.marks if not (
            (m.kind == "doubt" and segment.start <= m.start and m.end <= segment.end)
            or (segment.struck and m.kind == "del-unread" and m.start == segment.start))]
        node.set_text(old[:segment.start] + text + old[segment.end:],
                      [(segment.start, segment.end, len(text))])
        if segment.struck:
            node.marks = sorted([*node.marks, Mark(segment.start, segment.start + len(text),
                                                   "del", text)], key=mark_order)
            node.facts = [f for f in node.facts if not (
                f.code == "struck-word-unread"
                and f.data.get("box") == geometry.rounded(segment.boxes[0]))]
    if not any(m.kind == "doubt" for m in node.marks):
        node.facts = [f for f in node.facts if f.code != "ocr-doubtful"]
    mark_ai_draft(node, "AI-drafted, not reviewed: lines OCR was unsure of, read again",
                  model=provider.cache_id,
                  region_boxes=[v for box, _, _ in done for v in geometry.rounded(box)],
                  ocr=[was for _, was, _ in done], read=[text for _, _, text in done])
    if (table := readings[0][0].table) is not None:
        mark_ai_draft(table, "AI-drafted, not reviewed: cells OCR was unsure of, read again")


def transcribe(run: Run, provider: Transcriber, pages: Sequence[PageContent] | None) -> None:
    """Read again the lines OCR doubted, after analyze.assist read the unread crops. `pages`
    are the engine's, whose OCR word grades say which lines those are."""
    from reflow.analyze.text_evidence import ocr_evidence
    from reflow.names import ASSIST_CACHE

    with run.step("assist_lines"):
        found = segments(run.doc, ocr_evidence(run, pages).words)
        with run.workers.pdfium:
            images = crops(found, run.working)
        run.doc.meta["ai_assist"]["lines"] = apply(found, images, provider,
                                                   run.stage / ASSIST_CACHE)
