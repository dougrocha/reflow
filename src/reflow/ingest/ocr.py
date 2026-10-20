"""OCR as a stage of ingest (phase-next U6; #41).

Today an image-only PDF converts to blank pages and an empty review queue. After U6:

  1. `needs_ocr(doc, working)` lists the SCANNED pages (and MIXED ones whose text layer is
     poor: an alphabetic share under MIN_LETTER_SHARE, measured from the working copy).
  2. `ocr_pages(working, pages, runner)` adds a text layer to those pages of the working
     copy, in place, through a Runner (OCRmyPDF by default; a FakeRunner in tests). Every
     later stage reads the working copy, so extraction sees the new text with no change.
  3. Each page OCR'd gets PageInfo.facts += Fact("ocr-page", Source.OCR); nodes on such a
     page get source=Source.OCR in confidence.apply (page facts apply to the page's nodes).
  4. A SCANNED page that was not OCR'd (no runner, runner failed, --no-ocr) gets
     Fact("ocr-missing", ...) with severity error, and the document Fact("ocr-doc").

The binary is optional: `reflow doctor` (reflow.checks.doctor) reports whether it is there.
Page numbers are 1-based, as in PageInfo.number. `needs_ocr` opens the working copy with
pdfium, so a caller that shares pdfium across threads holds its lock around the call.
"""

from __future__ import annotations

import importlib
import os
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c

from reflow.extract.objects import iter_objects
from reflow.model import Document, Fact, PageKind, Source

OCR_MODES = ("auto", "none", "ocrmypdf")  # the --ocr values; reflow.run.Options validates against it
MIN_LETTER_SHARE = 0.6  # a MIXED page's text layer with fewer letters than this is redone
LANGS_DEFAULT = ("eng",)


class Runner(Protocol):
    """Runs OCR on the given pages of `src` and writes the result to `dst` (same page
    count, new text layer on those pages). Raises OcrUnavailable when it can't run at all."""
    name: str

    def run(self, src: Path, dst: Path, pages: list[int], langs: tuple[str, ...]) -> None: ...


class OcrUnavailable(Exception):
    """No OCR engine is installed: conversion continues, the pages are flagged."""


@dataclass
class OcrResult:
    attempted: list[int] = field(default_factory=list)
    done: list[int] = field(default_factory=list)
    failed: dict[int, str] = field(default_factory=dict)   # page → error
    runner: str = "none"
    seconds: float = 0.0


def _letter_share(text: str) -> float:
    """Letters ÷ non-space characters; 0.0 when the text has no non-space character."""
    chars = [c for c in text if not c.isspace()]
    return sum(c.isalpha() for c in chars) / len(chars) if chars else 0.0


def needs_ocr(doc: Document, working: Path) -> list[int]:
    """Pages to OCR: every SCANNED page, and MIXED pages whose text layer has fewer letters
    than MIN_LETTER_SHARE of its non-space characters. Sparse pages with many vector
    path segments also need OCR: their words may be outlines, leaving only a page number.
    `working` is the path the text is
    read from (the working copy); the result is a sorted list of 1-based page numbers."""
    wanted = {p.number for p in doc.pages if p.kind is PageKind.SCANNED}
    mixed = [p.number for p in doc.pages if p.kind is PageKind.MIXED]
    sparse = [p.number for p in doc.pages
              if p.char_count < 20 and p.kind in (PageKind.BORN_DIGITAL, PageKind.EMPTY)]
    if mixed or sparse:
        pdf = pdfium.PdfDocument(working)
        try:
            for number in sorted(set(mixed + sparse)):
                page = pdf[number - 1]
                try:
                    if number in sparse:
                        segments = sum(pdfium_c.FPDFPath_CountSegments(obj.raw)
                                       for obj, _ in iter_objects(
                                           page, {pdfium_c.FPDF_PAGEOBJ_PATH}))
                        if segments >= 100:
                            wanted.add(number)
                        continue
                    textpage = page.get_textpage()
                    try:
                        text = textpage.get_text_range()
                    finally:
                        textpage.close()
                finally:
                    page.close()
                if _letter_share(text) < MIN_LETTER_SHARE:
                    wanted.add(number)
        finally:
            pdf.close()
    return sorted(wanted)


def ocr_pages(working: Path, pages: list[int], runner: Runner | None,
              langs: tuple[str, ...] = LANGS_DEFAULT) -> OcrResult:
    """Add a text layer to `pages` of the working copy, replacing the file atomically.
    With runner None, or OcrUnavailable, nothing is written and `done` is empty.

    OCRmyPDF reports no per-page failures, so a run is all-or-nothing: on any other error
    nothing is written, `done` is empty and the message is in `failed[0]`."""
    result = OcrResult(attempted=list(pages))
    if runner is None:
        return result
    result.runner = runner.name
    if not pages:
        return result
    tmp = working.with_suffix(".ocr.tmp")
    start = time.monotonic()
    try:
        runner.run(working, tmp, list(pages), langs)
        os.replace(tmp, working)
        result.done = list(pages)
    except OcrUnavailable:
        result.runner = "unavailable"
    except Exception as error:  # any engine failure leaves the copy untouched
        result.failed[0] = f"{type(error).__name__}: {error}"
    finally:
        tmp.unlink(missing_ok=True)
        result.seconds = round(time.monotonic() - start, 3)
    return result


def record(doc: Document, result: OcrResult, scanned: list[int]) -> None:
    """Write the OCR facts onto the pages and the document (see the module docstring)."""
    by_number = {p.number: p for p in doc.pages}
    for n in result.done:
        page = by_number.get(n)
        if page is not None:
            page.facts.append(Fact("ocr-page", Source.OCR,
                                   f"text recognized by {result.runner}"))
    done = set(result.done)
    missing = 0
    for n in scanned:
        page = by_number.get(n)
        if page is not None and n not in done:
            page.facts.append(Fact("ocr-missing", Source.HEURISTIC,
                                   "image-only page, no text layer"))
            missing += 1
    if missing:
        doc.root.facts.append(Fact("ocr-doc", Source.HEURISTIC,
                                   f"{missing} image-only pages without text"))


def _page_ranges(pages: list[int]) -> str:
    """[1, 3, 4, 5] → "1,3-5" (the OCRmyPDF page syntax, 1-based)."""
    parts: list[str] = []
    ordered = sorted(set(pages))
    i = 0
    while i < len(ordered):
        j = i
        while j + 1 < len(ordered) and ordered[j + 1] == ordered[j] + 1:
            j += 1
        parts.append(str(ordered[i]) if i == j else f"{ordered[i]}-{ordered[j]}")
        i = j + 1
    return ",".join(parts)


def _import_ocrmypdf():
    try:
        return importlib.import_module("ocrmypdf")
    except ImportError:
        return None


class OcrmypdfRunner:
    """`ocrmypdf --pages a,b-c --force-ocr --output-type pdf -l eng src dst`, through the
    ocrmypdf Python API when importable, else the binary on PATH."""
    name = "ocrmypdf"

    @staticmethod
    def available() -> bool:
        return _import_ocrmypdf() is not None or shutil.which("ocrmypdf") is not None

    def run(self, src: Path, dst: Path, pages: list[int], langs: tuple[str, ...]) -> None:
        spec = _page_ranges(pages)
        language = "+".join(langs)
        module = _import_ocrmypdf()
        if module is not None:
            try:
                module.ocr(src, dst, pages=spec, force_ocr=True, output_type="pdf",
                           language=language, progress_bar=False)
            except Exception as error:
                if type(error).__name__ == "MissingDependencyError":  # no tesseract
                    raise OcrUnavailable(str(error)) from error
                raise
            return
        binary = shutil.which("ocrmypdf")
        if binary is None:
            raise OcrUnavailable("neither the ocrmypdf module nor the binary is installed")
        command = [binary, "--pages", spec, "--force-ocr", "--output-type", "pdf",
                   "-l", language, str(src), str(dst)]
        try:
            subprocess.run(command, check=True, capture_output=True, text=True)
        except subprocess.CalledProcessError as error:
            tail = (error.stderr or "").strip().splitlines()[-3:]
            raise RuntimeError(f"ocrmypdf exited {error.returncode}: {' | '.join(tail)}") \
                from error


def make_runner(name: str) -> Runner | None:
    """"auto" → OcrmypdfRunner when available else None; "none" → None; "ocrmypdf" →
    OcrmypdfRunner or OcrUnavailable."""
    if name == "none":
        return None
    if name == "auto":
        return OcrmypdfRunner() if OcrmypdfRunner.available() else None
    if name == "ocrmypdf":
        if not OcrmypdfRunner.available():
            raise OcrUnavailable("ocrmypdf is not installed")
        return OcrmypdfRunner()
    raise ValueError(f"unknown OCR runner {name!r}: use {', '.join(OCR_MODES)}")
