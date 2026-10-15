"""`reflow doctor`: what this machine can run (phase-next U13; #64, SPEC §10 risk 5)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class Probe:
    name: str          # "tesseract", "ocrmypdf", "docling", "cuda", "qpdf", "chromium"
    needed_for: str    # "OCR of scanned pages (--ocr)"
    status: Literal["ok", "missing", "broken"]
    detail: str = ""   # version, path, or the import error


def probes() -> list[Probe]:
    """Every probe, each one isolated: a broken import never stops the others."""
    # TODO(U13): shutil.which for binaries; importlib for ocrmypdf/docling/torch; torch
    # cuda.is_available() for cuda; pikepdf always ok (hard dependency) with its qpdf version.
    raise NotImplementedError("phase-next U13: doctor.probes")
