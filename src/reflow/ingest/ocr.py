"""OCR as a stage of ingest (phase-next U6; #41).

Today an image-only PDF converts to blank pages and an empty review queue. After U6:

  1. `needs_ocr(doc)` lists the SCANNED pages (and MIXED ones whose text layer is poor:
     unicode errors or an alphabetic share under MIN_LETTER_SHARE).
  2. `ocr_pages(working, pages, runner)` adds a text layer to those pages of the working
     copy, in place, through a Runner (OCRmyPDF by default; a FakeRunner in tests). Every
     later stage reads the working copy, so extraction sees the new text with no change.
  3. Each page OCR'd gets PageInfo.facts += Fact("ocr-page", Source.OCR); nodes on such a
     page get source=Source.OCR in confidence.apply (page facts apply to the page's nodes).
  4. A SCANNED page that was not OCR'd (no runner, runner failed, --no-ocr) gets
     Fact("ocr-missing", ...) with severity error, and the document Fact("ocr-doc").

The binary is optional: `reflow doctor` (reflow.checks.doctor) reports whether it is there.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from reflow.model import Document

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


def needs_ocr(doc: Document) -> list[int]:
    """Pages to OCR: every SCANNED page, and MIXED pages with a poor text layer."""
    # TODO(U6): SCANNED → yes; MIXED → yes when the page's char letter share (needs the
    # extracted lines; pass them in or compute from pdfium text) < MIN_LETTER_SHARE.
    raise NotImplementedError("phase-next U6: ocr.needs_ocr")


def ocr_pages(working: Path, pages: list[int], runner: Runner | None,
              langs: tuple[str, ...] = LANGS_DEFAULT) -> OcrResult:
    """Add a text layer to `pages` of the working copy, replacing the file atomically.
    With runner None, or OcrUnavailable, nothing is written and `done` is empty."""
    # TODO(U6): runner.run(working, tmp, pages, langs); on success os.replace(tmp, working).
    raise NotImplementedError("phase-next U6: ocr.ocr_pages")


def record(doc: Document, result: OcrResult, scanned: list[int]) -> None:
    """Write the OCR facts onto the pages and the document (see the module docstring)."""
    raise NotImplementedError("phase-next U6: ocr.record")


class OcrmypdfRunner:
    """`ocrmypdf --pages a,b-c --skip-text --output-type pdf -l eng src dst`, through the
    ocrmypdf Python API when importable, else the binary on PATH."""
    name = "ocrmypdf"

    def run(self, src: Path, dst: Path, pages: list[int], langs: tuple[str, ...]) -> None:
        raise NotImplementedError("phase-next U6: OcrmypdfRunner.run")


def make_runner(name: str) -> Runner | None:
    """"auto" → OcrmypdfRunner when available else None; "none" → None; "ocrmypdf" →
    OcrmypdfRunner or OcrUnavailable."""
    raise NotImplementedError("phase-next U6: ocr.make_runner")
