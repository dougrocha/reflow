"""The source PDF as verify reads it: Poppler's text layer, page by page, with each line's place;
the AcroForm widgets; the document's language. The shell around the pure core; it runs `pdftotext`
and reads the file with pikepdf, never with the converter's readers.
"""

from __future__ import annotations

import html
import re
import shutil
import subprocess
from collections import Counter
from pathlib import Path

import pikepdf

from reflow.verify.model import Line, SourcePage

TIMEOUT = 600   # seconds pdftotext may take over a document

_PAGE = re.compile(r'<page width="([\d.]+)" height="([\d.]+)">(.*?)</page>', re.S)
_LINE = re.compile(r'<line xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">'
                   r"(.*?)</line>", re.S)
_WORD = re.compile(r"<word [^>]*>(.*?)</word>", re.S)
_XML_BAD = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f]")


class SourceError(Exception):
    """The source PDF cannot be read."""


def pdftotext_available() -> bool:
    return shutil.which("pdftotext") is not None


def tool_version(*cmd: str) -> str:
    try:
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=20, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return "unavailable"
    text = (done.stdout + done.stderr).strip().splitlines()
    return text[0].strip() if text else "unknown"


def page_count(pdf: Path) -> int:
    try:
        with pikepdf.open(pdf) as doc:
            return len(doc.pages)
    except Exception as error:  # noqa: BLE001 - any parse failure is an unreadable source
        raise SourceError(f"{pdf}: {type(error).__name__}: {error}") from error


def language(pdf: Path) -> str:
    try:
        with pikepdf.open(pdf) as doc:
            return str(doc.Root.get("/Lang", "") or "")
    except Exception:  # noqa: BLE001
        return ""


def text_layer(pdf: Path, first: int, last: int) -> list[SourcePage]:
    """Pages first..last (1-based, inclusive) as `pdftotext -bbox-layout` reads them: each line in
    Poppler's reading order, with its box in points."""
    if not pdftotext_available():
        raise SourceError("pdftotext (Poppler) is not installed; `paru -S poppler`")
    done = subprocess.run(["pdftotext", "-bbox-layout", "-f", str(first), "-l", str(last),
                           str(pdf), "-"], capture_output=True, text=True, errors="replace",
                          timeout=TIMEOUT, check=False)
    if done.returncode != 0:
        raise SourceError(f"pdftotext failed on {pdf}: {done.stderr.strip()[:200]}")
    pages = []
    for number, found in enumerate(_PAGE.finditer(_XML_BAD.sub(" ", done.stdout)), start=first):
        width, height, body = float(found.group(1)), float(found.group(2)), found.group(3)
        lines = []
        for line in _LINE.finditer(body):
            words = [html.unescape(w).strip() for w in _WORD.findall(line.group(5))]
            text = " ".join(w for w in words if w)
            if text:
                lines.append(Line(text, (float(line.group(1)), float(line.group(2)),
                                         float(line.group(3)), float(line.group(4)))))
        pages.append(SourcePage(number, width, height, tuple(lines)))
    return pages


def _field_type(widget) -> tuple[str, int]:
    """(FT, Ff) of a widget annotation, inherited from its parents."""
    ft, ff, node, hops = "", 0, widget, 0
    while node is not None and hops < 32:
        if not ft and "/FT" in node:
            ft = str(node["/FT"])
        if not ff and "/Ff" in node:
            ff = int(node["/Ff"])
        node = node.get("/Parent")
        hops += 1
    return ft, ff


def widgets(pdf: Path) -> dict[int, int]:
    """The form fields a person can fill on each page: AcroForm widgets that are text fields,
    check boxes, radio buttons and choices. Not push buttons or signatures, and not widgets that
    are hidden (annotation flag 2) or not shown (32)."""
    counts: Counter[int] = Counter()
    try:
        with pikepdf.open(pdf) as doc:
            for number, page in enumerate(doc.pages, start=1):
                for annot in page.obj.get("/Annots") or []:
                    if str(annot.get("/Subtype", "")) != "/Widget":
                        continue
                    flags = int(annot.get("/F", 0))
                    if flags & 2 or flags & 32:
                        continue
                    ft, ff = _field_type(annot)
                    if ft == "/Btn" and ff & (1 << 16):   # push button
                        continue
                    if ft in ("/Tx", "/Btn", "/Ch"):
                        counts[number] += 1
    except Exception as error:  # noqa: BLE001
        raise SourceError(f"{pdf}: {type(error).__name__}: {error}") from error
    return dict(counts)
