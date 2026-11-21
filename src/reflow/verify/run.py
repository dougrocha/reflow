"""The shell of verify: read the source and the candidate, run OCR where it is wanted, and hand
everything to the pure core (reflow.verify.core).

`--ocr` says where OCR runs:
- never: nowhere. A page with no text layer is not checked.
- always: on every checked page.
- auto: on pages with no text layer, on a few sampled pages (a cheap check that the text layer
  and OCR agree; if a sampled page disagrees, on every page), and then on the pages where the
  text layer's alignment left words unmatched, since those are the findings that OCR's reading
  decides (at most MAX_FOLLOW_UP pages).
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from threading import Lock

import pypdfium2 as pdfium  # type: ignore[import-untyped]

from reflow import budget, tessdata
from reflow.ingest import witness
from reflow.verify import candidate as candidate_mod
from reflow.verify import core, source
from reflow.verify.htmltext import VENDORS
from reflow.verify.model import OcrPage, Report, SourcePage
from reflow.verify.text import tokens

OCR_MODES = ("auto", "always", "never")
SAMPLE = 3                 # pages `auto` samples for the agreement check
SAMPLE_MIN_WORDS = 30      # a sampled page has at least this many words in its text layer
MAX_FOLLOW_UP = 150        # pages `auto` reads after the alignment
# The render OCR reads: 300 dpi. At the converter's witness scale (150 dpi) Tesseract skips small
# print altogether (96 of 234 words on a page of a member guide), and a witness that misses the
# page's fine print cannot confirm a drop there.
OCR_SCALE = 300 / 72
_PDFIUM = Lock()   # pdfium is not thread-safe: one render at a time in this process


class UsageError(Exception):
    """The request cannot be done as asked (a bad page list, no OCR for --ocr always)."""


@dataclass(frozen=True)
class Options:
    pages: frozenset[int] | None = None
    ocr: str = "auto"
    vendor: str | None = None
    content_selector: str | None = None


def parse_pages(spec: str, count: int) -> frozenset[int]:
    """"3", "1-5,9" as the set of pages; a page past the document's end is an error."""
    out: set[int] = set()
    for part in (p.strip() for p in spec.split(",") if p.strip()):
        try:
            lo, _, hi = part.partition("-")
            first, last = int(lo), int(hi or lo)
        except ValueError:
            raise UsageError(f"--pages {spec!r}: expected numbers like 3 or 1-5,9") from None
        if first < 1 or last < first or last > count:
            raise UsageError(f"--pages {spec!r}: the PDF has {count} page(s)")
        out.update(range(first, last + 1))
    if not out:
        raise UsageError("--pages names no page")
    return frozenset(out)


def ocr_languages(lang: str) -> tuple[str, ...] | None:
    wanted = ("spa", "eng") if lang.split("-")[0].lower() == "es" else ("eng",)
    return tessdata.installed(wanted) or None


def read_ocr(pdf: Path, numbers: Iterable[int], langs: tuple[str, ...],
             on_page: Callable[[int], None] | None = None) -> dict[int, OcrPage]:
    """Tesseract's reading of each page: rendered here (one render at a time, since pdfium is not
    thread-safe), read by `witness.read_image` on a pool within the machine's worker budget."""
    wanted = sorted(set(numbers))
    if not wanted:
        return {}

    def one(number: int) -> OcrPage:
        try:
            with _PDFIUM:
                doc = pdfium.PdfDocument(pdf)
                try:
                    page = doc[number - 1]
                    try:
                        bitmap = page.render(scale=OCR_SCALE)
                        try:
                            image = bitmap.to_pil().convert("L")
                        finally:
                            bitmap.close()
                    finally:
                        page.close()
                finally:
                    doc.close()
            words = witness.read_image(image, langs, OCR_SCALE)
            return OcrPage(number, tuple(w.text for w in words))
        except Exception as error:  # noqa: BLE001 - an unread page is recorded, never fatal
            return OcrPage(number, error=f"{type(error).__name__}: {error}")
        finally:
            if on_page is not None:
                on_page(number)

    with budget.lease() as lease:
        workers = lease.cap(budget.cpu_slots())
        with lease.meter(ThreadPoolExecutor(max_workers=max(1, workers))) as pool:
            return dict(zip(wanted, pool.map(one, wanted), strict=True))


def _sample(pages: list[SourcePage]) -> list[int]:
    ready = [p.number for p in pages
             if sum(len(tokens(line.text)) for line in p.lines) >= SAMPLE_MIN_WORDS]
    if len(ready) <= SAMPLE:
        return ready
    step = (len(ready) - 1) / (SAMPLE - 1)
    return sorted({ready[round(i * step)] for i in range(SAMPLE)})


def verify(pdf: Path, candidate: Path, options: Options | None = None,
           say: Callable[[str], None] | None = None) -> Report:
    """Check `candidate` against `pdf`. Raises SourceError, CandidateError or UsageError."""
    options = options or Options()
    say = say or (lambda _: None)
    if options.ocr not in OCR_MODES:
        raise UsageError(f"--ocr {options.ocr!r}: expected one of {', '.join(OCR_MODES)}")
    if options.vendor is not None and options.vendor not in VENDORS:
        raise UsageError(f"--vendor {options.vendor!r}: expected one of {', '.join(VENDORS)}")
    count = source.page_count(pdf)
    chosen = sorted(options.pages) if options.pages is not None else list(range(1, count + 1))
    if options.pages is not None and max(options.pages) > count:
        raise UsageError(f"--pages names page {max(options.pages)}; the PDF has {count}")
    say(f"reading the text layer of {len(chosen)} page(s)")
    layer = source.text_layer(pdf, chosen[0], chosen[-1])
    fields = source.widgets(pdf)
    pages = [SourcePage(p.number, p.width, p.height, p.lines, fields.get(p.number, 0))
             for p in layer]
    cand = candidate_mod.read(candidate, options.vendor, options.content_selector)
    if options.pages is not None and not cand.paged:
        raise UsageError("--pages needs a candidate that says which page its text is on; this "
                         "one does not (it has no page markers)")

    notes: list[str] = []
    selected = options.pages
    langs = ocr_languages(source.language(pdf)) or ()
    can_ocr = witness.available() and bool(langs)
    if options.ocr != "never" and not can_ocr:
        why = "tesseract is not installed" if not witness.available() else \
            "no tesseract language data for this document"
        if options.ocr == "always":
            raise UsageError(f"--ocr always: {why}")
        notes.append(f"OCR was not run: {why}; pages with no text layer are not checked")
    ocr: dict[int, OcrPage] = {}
    if can_ocr and options.ocr != "never":
        in_scope = [p for p in pages if p.number in set(chosen)]
        if options.ocr == "always":
            first = [p.number for p in in_scope]
        else:
            textless = [p.number for p in in_scope
                        if sum(len(tokens(line.text)) for line in p.lines) < core.MIN_LAYER]
            first = sorted(set(textless) | set(_sample(in_scope)))
        say(f"OCR on {len(first)} page(s)")
        ocr.update(read_ocr(pdf, first, langs))
    aligned = core.prepare(pages, cand, ocr, selected)
    if can_ocr and options.ocr == "auto":
        sampled = [n for n in _sample([p for p in pages if p.number in set(chosen)])
                   if n in aligned.info]
        bad = [n for n in sampled if aligned.info[n].disagree]
        if bad:
            rest = [n for n in aligned.pages if n not in ocr]
            notes.append(f"the text layer and OCR disagree on sampled page(s) "
                         f"{', '.join(map(str, bad))}: OCR was run on every page")
            say(f"sampled page(s) {bad} disagree; OCR on {len(rest)} more page(s)")
            ocr.update(read_ocr(pdf, rest, langs))
        else:
            todo = [n for n in core.implicated_pages(aligned) if n not in ocr]
            if len(todo) > MAX_FOLLOW_UP:
                notes.append(f"OCR read {MAX_FOLLOW_UP} of the {len(todo)} pages with unmatched "
                             "words; findings on the others have one witness")
                todo = todo[:MAX_FOLLOW_UP]
            if todo:
                say(f"OCR on {len(todo)} page(s) with unmatched words")
                ocr.update(read_ocr(pdf, todo, langs))
        aligned = core.prepare(pages, cand, ocr, selected)
    for n, page in sorted(ocr.items()):
        if page.error:
            notes.append(f"page {n}: OCR failed ({page.error})")
    read = sum(1 for p in ocr.values() if not p.error)
    witnesses = {
        "pdftotext": source.tool_version("pdftotext", "-v"),
        "tesseract": (f"{source.tool_version('tesseract', '--version')}, languages "
                      f"{'+'.join(langs)}, read {read} page(s), --ocr {options.ocr}"
                      if read else f"not used (--ocr {options.ocr})"),
    }
    return core.judge(aligned, ocr, source=str(pdf), candidate=str(candidate),
                      witnesses=witnesses, notes=notes)
