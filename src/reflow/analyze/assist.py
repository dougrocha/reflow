"""Opt-in transcription after OCR, preserving its baseline and recording every draft.

The provider is injectable: only LocalProvider uses torch. Cache identity includes the
image bytes, model and prompt. A draft's bbox is the crop sent to the model, not an
invented word-level alignment. Markdown is stored as text with its line breaks intact.
"""

from __future__ import annotations

import hashlib
import io
import json
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

import pypdfium2 as pdfium
from PIL import Image, ImageDraw

from reflow.analyze.enrich import ProviderError, first_json_object
from reflow.ingest.ocr import MIN_LETTER_SHARE, _letter_share
from reflow.model import BBox, Document, Fact, Node, PageKind, Role, Source, make_id

if TYPE_CHECKING:
    from reflow.run import Run

TRANSCRIPTION_PROMPT = """Transcribe exactly, in reading order, as Markdown. Include handwriting.
Add nothing. Write [illegible] for unreadable words. Do not guess signatures or names.
Return a JSON object with only these fields:
- text: the exact Markdown transcription, or an empty string if there is no text.
- handwritten: a boolean, true if the image contains handwriting, including signatures.
The handwritten field is metadata, never add editorial labels to the transcription."""
PROMPT_VERSION = 1
SCALE = 2.0


@dataclass(frozen=True)
class Transcription:
    text: str
    handwritten: bool


class Transcriber(Protocol):
    cache_id: str

    def transcribe(self, image: bytes, media_type: str) -> Transcription: ...


def parse_transcription(answer: str) -> Transcription:
    data = first_json_object(answer)
    if not isinstance(data.get("text"), str) or not isinstance(data.get("handwritten"), bool):
        raise ProviderError("transcription needs string text and boolean handwritten")
    return Transcription(data["text"].strip(), data["handwritten"])


def cache_key(image: bytes, provider: Transcriber) -> str:
    digest = hashlib.sha256(image)
    digest.update(f"\0{provider.cache_id}\0{PROMPT_VERSION}\0{TRANSCRIPTION_PROMPT}".encode())
    return digest.hexdigest()


@dataclass(frozen=True)
class Region:
    page: int
    bbox: BBox
    reason: str
    handwritten: bool = False


def _handwritten(facts: list[Fact]) -> bool:
    return any(f.data.get("handwritten") is True for f in facts)


def _unread_ink(image: Image.Image, rects: list[BBox]) -> bool:
    """Ink bands with no OCR box, including signatures. This is a candidate heuristic,
    not a handwriting classifier: the model reports whether handwriting is present.
    Ignore isolated speckles, thin rules and the outer 12 points of a scan."""
    ink = image.convert("L").point(lambda p: 255 if p < 100 else 0)
    total = ink.histogram()[255]
    draw = ImageDraw.Draw(ink)
    for x0, y0, x1, y1 in rects:
        draw.rectangle(((x0 - 2) * SCALE, (y0 - 2) * SCALE,
                        (x1 + 2) * SCALE, (y1 + 2) * SCALE), fill=0)
    border = round(12 * SCALE)
    ink = ink.crop((border, border, ink.width - border, ink.height - border))
    if ink.histogram()[255] < max(100, total * 0.06):
        return False
    run = 0
    for y in range(ink.height):
        row = ink.crop((0, y, ink.width, y + 1))
        count = row.histogram()[255]
        run = run + 1 if 8 <= count <= ink.width * 0.65 else 0
        if run >= 6 * SCALE:
            return True
    return False


def regions(doc: Document, working: Path) -> list[tuple[Region, bytes]]:
    """Read OCR's text layer first; rasterize only scans or explicit handwriting regions.
    Caller holds the pdfium lock. All returned coordinates use the model's top-left origin."""
    flagged: dict[int, list[Region]] = {}
    for node in doc.root.walk():
        if node.source != Source.LLM and node.page and node.bbox and (
                node.attrs.get("handwritten") is True or _handwritten(node.facts)):
            flagged.setdefault(node.page, []).append(
                Region(node.page, node.bbox, "ocr-handwriting", True))
    out = []
    pdf = pdfium.PdfDocument(working)
    try:
        for info in doc.pages:
            scan = (info.kind == PageKind.SCANNED or info.image_coverage >= 0.5 or
                    any(f.code in ("ocr-page", "ocr-missing") for f in info.facts))
            if not scan and info.number not in flagged and not _handwritten(info.facts):
                continue
            page = pdf[info.number - 1]
            try:
                height = page.get_height()
                textpage = page.get_textpage()
                try:
                    text = textpage.get_text_range()
                    count = textpage.count_rects()
                    rects = []
                    poor_regions = False
                    for i in range(count):
                        left, bottom, right, top = textpage.get_rect(i)
                        rects.append((left, height - top, right, height - bottom))
                        region_text = textpage.get_text_bounded(left, bottom, right, top)
                        if (len(region_text.strip()) >= 12 and
                                any(c.isalpha() for c in region_text) and
                                _letter_share(region_text) < MIN_LETTER_SHARE):
                            poor_regions = True
                finally:
                    textpage.close()
                image = page.render(scale=SCALE).to_pil()
                full = (0.0, 0.0, page.get_width(), height)
                if scan and _letter_share(text) < MIN_LETTER_SHARE:
                    targets = [Region(info.number, full, "ocr-empty" if not text.strip()
                                      else "ocr-low-letter-share")]
                elif scan and poor_regions:
                    targets = [Region(info.number, full, "ocr-low-letter-share-region")]
                elif _handwritten(info.facts):
                    targets = [Region(info.number, full, "ocr-handwriting", True)]
                elif flagged.get(info.number):
                    targets = flagged[info.number]
                elif scan and _unread_ink(image, rects):
                    targets = [Region(info.number, full, "unrecognized-ink")]
                else:
                    targets = []
                if flagged.get(info.number) or _handwritten(info.facts):
                    targets = [Region(t.page, t.bbox, t.reason, True) for t in targets]
                for target in dict.fromkeys(targets):
                    crop = image.crop(tuple(round(v * SCALE) for v in target.bbox))
                    buf = io.BytesIO()
                    crop.save(buf, "PNG")
                    out.append((target, buf.getvalue()))
            finally:
                page.close()
    finally:
        pdf.close()
    return out


def draft(doc: Document, candidates: list[tuple[Region, bytes]], provider: Transcriber,
          cache_path: Path,
          on_progress: Callable[[int, int], None] | None = None) -> dict[str, int]:
    """Apply successful drafts and review facts; failed/empty replies never replace OCR."""
    cache = {}
    if cache_path.exists():
        try:
            value = json.loads(cache_path.read_text(encoding="utf-8"))
            cache = value if isinstance(value, dict) else {}
        except (ValueError, OSError):
            pass
    stats = {"drafted": 0, "cached": 0, "failed": 0}
    pages = {p.number: p for p in doc.pages}
    for i, (region, image) in enumerate(candidates):
        key = cache_key(image, provider)
        try:
            cached = key in cache
            if cached:
                try:
                    result = parse_transcription(json.dumps(cache[key]))
                except ProviderError:
                    cached = False
            if not cached:
                result = provider.transcribe(image, "image/png")
                cache[key] = asdict(result)
            stats["cached" if cached else "drafted"] += 1
            # Empty is a valid result for drawings without text and is cached as well.
            for j, paragraph in enumerate(result.text.split("\n\n")):
                if not paragraph.strip():
                    continue
                node = Node(Role.P, page=region.page, bbox=region.bbox, text=paragraph,
                            id=f"{make_id(region.page, region.bbox, key)}:ai-{j}", source=Source.LLM,
                            confidence=0.5,
                            attrs={"provenance": "ai-drafted", "reviewed": False,
                                   "handwritten": result.handwritten or region.handwritten,
                                   "format": "markdown", "lines": paragraph.splitlines(),
                                   "assist_reason": region.reason})
                node.fact("ai-drafted", Source.LLM, "AI-drafted, not reviewed",
                          model=provider.cache_id, image_sha256=hashlib.sha256(image).hexdigest())
                if not any(n.id == node.id for n in doc.root.walk()):
                    # Keep the engine's baseline intact and put the draft on its source page.
                    at = next((k for k, n in enumerate(doc.root.children)
                               if n.page is not None and n.page > region.page),
                              len(doc.root.children))
                    doc.root.children.insert(at, node)
        except ProviderError as error:
            stats["failed"] += 1
            pages[region.page].facts.append(Fact("ai-assist-failed", Source.LLM, str(error)))
        if on_progress:
            on_progress(i + 1, len(candidates))
    cache_path.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")
    return stats


def transcribe(run: Run, provider: Transcriber) -> None:
    from reflow.output import ASSIST_CACHE

    with run.step("assist"):
        with run.workers.pdfium:
            candidates = regions(run.doc, run.working)
        stats = draft(run.doc, candidates, provider, run.stage / ASSIST_CACHE,
                      lambda d, n: run.progress("AI transcription (local)", d, n))
        run.doc.meta["ai_assist"] = {"provider": "local", **stats}
