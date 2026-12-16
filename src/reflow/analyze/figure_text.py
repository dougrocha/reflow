"""Read the words printed inside figures that no text layer holds, on BORN_DIGITAL pages, before
the figure crops (pipeline.finish). Two kinds of figure are read, each region rendered at
READ_SCALE and read by Tesseract:

  lettering    a wordmark drawn as shapes (analyze.figures.lettering), a hypothesis of the figure
               pass. Its confident words (READ_CONF) become its alt, a suggestion a reviewer
               checks ("suggested-alt"). When OCR reads no confident word of LETTERS letters, or
               OCR is off or unavailable, the figure is removed: what reflow did before it
               looked for lettering at all.
  text image   a figure still waiting for its alt (its caption aside, which it keeps) whose
               reading is text the page lacks:
               TEXT_WORDS confident words or more that the page's transcript does not already
               hold (live text set over or beside a picture is read back from its render), at
               least TEXT_SHARE of the words it read, and more than half of its confident words
               (a photo or a diagram reads a few labels among noise). TEXT_MANY new words are
               text whatever else the picture holds (a notice in several scripts, a screenshot).
  mark         a figure waiting for its alt that is not a text image, whose confident words (at
               most MARK_WORDS) cover MARK_COVER of its area or more: a logo, a seal, a badge, a
               picture that is mostly words, is named by them as lettering is. Any other keeps
               waiting for its alt.
A figure under BIG_AREA of the page is read at READ_SCALE, a larger one at TEXT_SCALE. Its lines are listed under
               it as labels, as on a scanned page (placement.attach_figures, "ocr-in-picture"),
               so its words reach the transcript. It still needs its alt: what the picture is
               remains a reviewer's or a model's to say."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Sequence
from concurrent.futures import Executor
from dataclasses import dataclass
from pathlib import Path

import pypdfium2 as pdfium

from reflow import geometry
from reflow.analyze.constants import CONF_PARAGRAPH
from reflow.ingest import witness
from reflow.ingest.ocr_trust import _a_word
from reflow.ingest.text_trust import _tokens
from reflow.model import BBox, Document, Node, PageKind, Role, Source

READ_SCALE = 4.0    # px per point: a licensee line set 4 pt high is 16 px
TEXT_SCALE = 3.0    # an image of text is set at reading size: 216 dpi, and a third the pixels
PAD = 8             # white px around a crop: Tesseract misses ink touching the edge
READ_CONF = 80.0    # a word under this is noise read as letters (an emblem's "VV", "@")
LETTERS = 3         # one word this long makes the region lettering
LETTERING_CONF = 0.6
TEXT_WORDS = 20
TEXT_SHARE = 0.75
TEXT_MANY = 90
MARK_COVER = 0.15
BIG_AREA = 0.05     # of the page
MARK_WORDS = 20
LINE_OVERLAP = 0.5      # words share a line when their heights overlap by this much
WHY = "words read by OCR: "
MARKS = "®™©℠"


@dataclass(frozen=True)
class Job:
    node: Node
    scale: float
    lettering: bool


def _letters(word: str) -> int:
    return sum(c.isalpha() for c in word)


def _confident(words: Sequence[witness.WitnessWord]) -> list[witness.WitnessWord]:
    """The confident words of a text image, in order: any with a letter or a digit ("1-800",
    "864-4884" are a phone number's)."""
    return [w for w in words if w.conf >= READ_CONF and any(c.isalnum() for c in w.text)]


def _keep(words: Sequence[witness.WitnessWord]) -> list[witness.WitnessWord]:
    """The confident words of a name, in order: words of print (`_a_word`). A lone character is
    a word only when it is a letter inside the reading ("of the" reads "a" too): at either end
    it is a bar of an emblem beside the words ("I"), and a lone digit or symbol is an emblem's
    ink. A registered or trade mark is not read aloud ("Association®" is "Association")."""
    kept = []
    for w in words:
        text = w.text.strip(MARKS)
        if w.conf >= READ_CONF and text and _a_word(text) and (len(text) > 1 or text.isalpha()):
            kept.append(witness.WitnessWord(text, w.box, w.conf))
    while kept and len(kept[0].text) == 1:
        kept.pop(0)
    while kept and len(kept[-1].text) == 1:
        kept.pop()
    return kept


def _lines(words: Sequence[witness.WitnessWord]) -> list[tuple[str, BBox]]:
    """Tesseract's words, in its reading order, as lines: a word starts a new line when it does
    not share the height of the line so far or lies left of its last word."""
    lines: list[list[witness.WitnessWord]] = []
    for w in words:
        if lines:
            last = lines[-1][-1]
            shared = min(w.box[3], last.box[3]) - max(w.box[1], last.box[1])
            height = min(w.box[3] - w.box[1], last.box[3] - last.box[1])
            if shared >= LINE_OVERLAP * height and w.box[0] >= last.box[0]:
                lines[-1].append(w)
                continue
        lines.append([w])
    out = []
    for line in lines:
        box = geometry.union(w.box for w in line)
        if box is not None:
            out.append((" ".join(w.text for w in line), box))
    return out


def _padded(image):
    from PIL import Image

    padded = Image.new("L", (image.width + 2 * PAD, image.height + 2 * PAD), 255)
    padded.paste(image, (PAD, PAD))
    return padded


def _placed(job: Job, words: Sequence[witness.WitnessWord]) -> tuple[witness.WitnessWord, ...]:
    """The words back in page points: the crop's padding, then its place on the page."""
    x, y = job.node.bbox[0], job.node.bbox[1]   # type: ignore[index]
    pad = PAD / job.scale
    return tuple(witness.WitnessWord(w.text, (round(w.box[0] - pad + x, 2),
                                              round(w.box[1] - pad + y, 2),
                                              round(w.box[2] - pad + x, 2),
                                              round(w.box[3] - pad + y, 2)), w.conf)
                 for w in words)


def _jobs(doc: Document) -> list[Job]:
    born = {p.number: p.width * p.height for p in doc.pages if p.kind is PageKind.BORN_DIGITAL}
    jobs = []
    for n in doc.root.walk():
        if n.role != Role.FIGURE or not n.bbox or n.page is None:
            continue
        if n.attrs.get("lettering"):
            jobs.append(Job(n, READ_SCALE, True))
        elif (n.page in born and n.attrs.get("needs") == "alt"
              and all(c.role == Role.CAPTION for c in n.children)):
            big = geometry.area(n.bbox) >= BIG_AREA * born[n.page]
            jobs.append(Job(n, TEXT_SCALE if big else READ_SCALE, False))
    return jobs


def _crops(working: Path, jobs: list[Job], lock) -> dict[int, object]:
    """Each job's region, rendered at its scale, by id of its node. Holds `lock` (pdfium's)."""
    crops: dict[int, object] = {}
    with lock:
        pdf = pdfium.PdfDocument(working)
        try:
            for number in sorted({j.node.page for j in jobs if j.node.page}):
                page = pdf[number - 1]
                try:
                    for scale in sorted({j.scale for j in jobs if j.node.page == number}):
                        bitmap = page.render(scale=scale)
                        try:
                            image = bitmap.to_pil().convert("L")
                        finally:
                            bitmap.close()
                        for j in jobs:
                            if j.node.page == number and j.scale == scale and j.node.bbox:
                                crops[id(j.node)] = image.crop(
                                    tuple(max(0, round(v * scale)) for v in j.node.bbox))
                finally:
                    page.close()
        finally:
            pdf.close()
    return crops


def _remove(root: Node, gone: set[int]) -> None:
    for node in root.walk():
        if any(id(c) in gone for c in node.children):
            node.children = [c for c in node.children if id(c) not in gone]


def _name(node: Node, words: list[witness.WitnessWord]) -> bool:
    """Give a lettering figure its reading as alt; False when it reads no word."""
    if not any(_letters(w.text) >= LETTERS for w in words):
        return False
    alt = " ".join(w.text for w in words)
    node.attrs.pop("needs", None)
    node.attrs["alt"], node.attrs["warn"] = alt, "suggested-alt"
    node.attrs.setdefault("why", []).append(f"{WHY}{alt}")
    node.source, node.confidence = Source.OCR, LETTERING_CONF
    return True


def _new(words: Sequence[witness.WitnessWord], said: Counter[str]) -> int:
    """How many of `words` the page's transcript lacks: each token it holds covers one."""
    pool, new = Counter(said), 0
    for w in words:
        tokens = _tokens(w.text)
        if tokens and all(pool[t] > 0 for t in tokens):
            pool.subtract(tokens)
        else:
            new += 1
    return new


def _covers(node: Node, words: Sequence[witness.WitnessWord]) -> bool:
    """Whether the words cover MARK_COVER of the figure: a picture that is mostly words."""
    return (node.bbox is not None
            and sum(geometry.area(w.box) for w in words) >= MARK_COVER * geometry.area(node.bbox))


def _transcribe(node: Node, read: Sequence[witness.WitnessWord],
                words: list[witness.WitnessWord], said: Counter[str]) -> bool:
    """List a text image's lines under it; False when its reading is not text the page lacks."""
    new = _new(words, said)
    noisy = len(words) < TEXT_SHARE * len(read) and new < TEXT_MANY
    if new < TEXT_WORDS or 2 * new <= len(words) or noisy:
        return False
    lines = _lines(words)
    node.children += [Node(Role.P, page=node.page, bbox=box, text=text,
                          attrs={"figure_label": True}, confidence=CONF_PARAGRAPH,
                          source=Source.OCR) for text, box in lines]
    node.fact("ocr-in-picture", Source.OCR,
              f"{len(lines)} lines read inside the picture are listed under it")
    return True


def read_figures(doc: Document, working: Path, *, lock, enabled: bool, executor: Executor | None = None,
                 reader: Callable[[witness.Read], tuple[witness.WitnessWord, ...]] | None = None
                 ) -> dict[str, int]:
    """Read the lettering figures and the text images (see the module). `lock` is the pdfium
    lock, held while the pages render and released while Tesseract reads the crops on
    `executor` (the run's pool), each through `reader` when given (the stage cache's). Returns the counts:
    lettering named and removed, text images transcribed."""
    todo = _jobs(doc)
    stats = {"named": 0, "removed": 0, "transcribed": 0}
    if not todo:
        return stats
    langs = witness.languages(str(doc.meta.get("lang") or ""))
    readable = enabled and langs is not None and witness.available()
    crops = _crops(working, todo, lock) if readable else {}

    cropped = [job for job in todo if id(job.node) in crops]
    got = witness.read_images([witness.Read(_padded(crops.pop(id(job.node))), langs or (), job.scale)
                               for job in cropped], executor=executor, reader=reader)
    read = {id(job.node): _placed(job, words) for job, words in zip(cropped, got, strict=True)
            if not isinstance(words, Exception)}   # an unread region keeps what it had, never fatal
    readings = [read.get(id(job.node), ()) for job in todo]
    said: dict[int, Counter[str]] = {}
    for n in doc.root.walk():
        if n.page is not None and n.role not in (Role.FIGURE, Role.TR) and n.text:
            said.setdefault(n.page, Counter()).update(_tokens(n.text))
    gone: set[int] = set()
    for job, read_words in zip(todo, readings, strict=True):
        words = _keep(read_words)
        if not job.lettering:
            page = said.get(job.node.page or 0, Counter())
            if _transcribe(job.node, read_words, _confident(read_words), page):
                stats["transcribed"] += 1
            elif len(words) <= MARK_WORDS and _covers(job.node, words) and _name(job.node, words):
                stats["named"] += 1
        elif _name(job.node, words):
            stats["named"] += 1
        else:
            gone.add(id(job.node))
    _remove(doc.root, gone)
    stats["removed"] = len(gone)
    return stats
