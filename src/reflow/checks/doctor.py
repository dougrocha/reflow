"""`reflow doctor`: what this machine can run (phase-next U13; #64, SPEC §10 risk 5)."""

from __future__ import annotations

import importlib
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

import pikepdf


@dataclass(frozen=True)
class Probe:
    name: str          # "tesseract", "ocrmypdf", "docling", "cuda", "qpdf", "chromium"
    needed_for: str    # "OCR of scanned pages (--ocr)"
    status: Literal["ok", "missing", "broken"]
    detail: str = ""   # version, path, or the import error


_CHROMIUM = ("chromium", "chromium-browser", "google-chrome", "google-chrome-stable", "chrome")


def _version(module) -> str:
    return str(getattr(module, "__version__", "") or "installed")


def _qpdf() -> Probe:
    return Probe("qpdf", "repairing and normalizing the working copy", "ok",
                 f"libqpdf {pikepdf.__libqpdf_version__} via pikepdf {pikepdf.__version__}")


def _tesseract() -> Probe:
    path = shutil.which("tesseract")
    if path:
        return Probe("tesseract", "OCR of scanned pages (--ocr)", "ok", path)
    return Probe("tesseract", "OCR of scanned pages (--ocr)", "missing",
                 "not on PATH; install the tesseract package")


def _ocrmypdf() -> Probe:
    needed = "OCR of scanned pages (--ocr ocrmypdf)"
    try:
        module = importlib.import_module("ocrmypdf")
    except ImportError as e:
        return Probe("ocrmypdf", needed, "missing", f"not installed ({e})")
    return Probe("ocrmypdf", needed, "ok", _version(module))


def _docling() -> Probe:
    needed = "ML layout (--engine docling|hybrid) and local alt text"
    try:
        module = importlib.import_module("docling")
    except ImportError as e:
        return Probe("docling", needed, "missing", f"not installed ({e}); pip extra 'docling'")
    return Probe("docling", needed, "ok", _version(module))


def _cuda() -> Probe:
    needed = "optional GPU to speed up docling and local alt text (they run on the CPU without one)"
    try:
        torch = importlib.import_module("torch")
    except ImportError as e:
        return Probe("cuda", needed, "missing", f"torch not installed ({e})")
    if torch.cuda.is_available():
        name = torch.cuda.get_device_name(0)
        return Probe("cuda", needed, "ok", f"{name} (torch {_version(torch)})")
    return Probe("cuda", needed, "missing", f"torch {_version(torch)} sees no CUDA device")


def _chromium() -> Probe:
    needed = "PDF/UA export and the web a11y checks"
    for name in _CHROMIUM:
        path = shutil.which(name)
        if path:
            return Probe("chromium", needed, "ok", path)
    return Probe("chromium", needed, "missing", "no chromium or google-chrome on PATH")


PROBES: tuple[tuple[str, str, Callable[[], Probe]], ...] = (
    ("qpdf", "repairing and normalizing the working copy", _qpdf),
    ("tesseract", "OCR of scanned pages (--ocr)", _tesseract),
    ("ocrmypdf", "OCR of scanned pages (--ocr ocrmypdf)", _ocrmypdf),
    ("docling", "ML layout (--engine docling|hybrid) and local alt text", _docling),
    ("cuda", "optional GPU to speed up docling and local alt text (they run on the CPU without one)", _cuda),
    ("chromium", "PDF/UA export and the web a11y checks", _chromium),
)


def probes() -> list[Probe]:
    """Every probe, each one isolated: a broken import never stops the others."""
    out = []
    for name, needed, fn in PROBES:
        try:
            out.append(fn())
        except Exception as e:  # noqa: BLE001 - a probe that raises is itself the finding
            out.append(Probe(name, needed, "broken", f"{type(e).__name__}: {e}"))
    return out
