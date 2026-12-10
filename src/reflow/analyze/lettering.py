"""Read the lettering drawn as shapes (analyze.figures.lettering: a logo's wordmark set as
outlines, with no text behind it) and make its reading the figure's alt.

A lettering figure is a hypothesis of the figure pass: small filled shapes in rows, the shape of
words. OCR of the region at READ_SCALE settles it. When it reads at least one confident word
(READ_CONF, LETTERS letters or more), the figure keeps the confident words, in OCR's order, as
its alt: a suggestion a reviewer checks ("suggested-alt"), never a model's draft. When it reads
none (a row of filled boxes, an emblem without words), or OCR is off or unavailable, the figure
is removed: what reflow did before it looked for lettering at all."""

from __future__ import annotations

from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pypdfium2 as pdfium

from reflow.ingest import witness
from reflow.ingest.ocr_trust import _a_word
from reflow.model import Document, Node, Role, Source

READ_SCALE = 4.0    # px per point: a licensee line set 4 pt high is 16 px
PAD = 8             # white px around a crop: Tesseract misses ink touching the edge
READ_CONF = 80.0    # a word under this is the emblem's ink read as letters ("VV", "@")
LETTERS = 3         # one word this long makes the region lettering
LETTERING_CONF = 0.6
WHY = "lettering read by OCR: "
MARKS = "®™©℠"


def _keep(words: Sequence[witness.WitnessWord]) -> list[str]:
    """The confident words, in order. A lone character is a word only when it is a letter
    inside the reading ("of the" reads "a" too): at either end it is a bar of the emblem beside
    the words ("I"), and a lone digit or symbol is the emblem's ink. A registered or trade mark
    is not read aloud ("Association®" is "Association")."""
    texts = [w.text.strip(MARKS) for w in words if w.conf >= READ_CONF]
    kept = [t for t in texts if t and _a_word(t) and (len(t) > 1 or t.isalpha())]
    while kept and len(kept[0]) == 1:
        kept.pop(0)
    while kept and len(kept[-1]) == 1:
        kept.pop()
    return kept


def _letters(word: str) -> int:
    return sum(c.isalpha() for c in word)


def _read(image, langs: tuple[str, ...]) -> list[str]:
    from PIL import Image

    padded = Image.new("L", (image.width + 2 * PAD, image.height + 2 * PAD), 255)
    padded.paste(image, (PAD, PAD))
    return _keep(witness.read_image(padded, langs, scale=READ_SCALE))


def _remove(root: Node, gone: set[int]) -> None:
    for node in root.walk():
        if any(id(c) in gone for c in node.children):
            node.children = [c for c in node.children if id(c) not in gone]


def read_lettering(doc: Document, working: Path, *, lock, enabled: bool, jobs: int = 1
                   ) -> dict[str, int]:
    """Give each lettering figure its reading as alt, or remove it (see the module). `lock` is
    the pdfium lock, held while the pages render and released while Tesseract reads. Returns
    the counts read and removed."""
    figures = [n for n in doc.root.walk()
               if n.role == Role.FIGURE and n.attrs.get("lettering") and n.bbox and n.page]
    if not figures:
        return {"read": 0, "removed": 0}
    langs = witness.languages(str(doc.meta.get("lang") or ""))
    crops: dict[int, object] = {}
    if enabled and langs is not None and witness.available():
        with lock:
            pdf = pdfium.PdfDocument(working)
            try:
                for number in sorted({n.page for n in figures if n.page}):
                    page = pdf[number - 1]
                    try:
                        bitmap = page.render(scale=READ_SCALE)
                        try:
                            image = bitmap.to_pil().convert("L")
                        finally:
                            bitmap.close()
                    finally:
                        page.close()
                    for n in figures:
                        if n.page == number and n.bbox:
                            crops[id(n)] = image.crop(
                                tuple(max(0, round(v * READ_SCALE)) for v in n.bbox))
            finally:
                pdf.close()

    def read(node: Node) -> list[str]:
        image = crops.get(id(node))
        if image is None or langs is None:
            return []
        try:
            return _read(image, langs)
        except Exception:  # noqa: BLE001 - an unread region is no lettering, never fatal
            return []

    with ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
        readings = list(pool.map(read, figures))
    gone: set[int] = set()
    for node, words in zip(figures, readings, strict=True):
        if not any(_letters(w) >= LETTERS for w in words):
            gone.add(id(node))
            continue
        alt = " ".join(words)
        node.attrs.pop("needs", None)
        node.attrs["alt"], node.attrs["warn"] = alt, "suggested-alt"
        node.attrs.setdefault("why", []).append(f"{WHY}{alt}")
        node.source, node.confidence = Source.OCR, LETTERING_CONF
    _remove(doc.root, gone)
    return {"read": len(figures) - len(gone), "removed": len(gone)}
