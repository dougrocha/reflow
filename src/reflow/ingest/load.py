"""Open a PDF with pikepdf and read document-level facts (metadata, tagging, security)."""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path
from typing import Any

import pikepdf

# Policy for a PDF whose owner forbids text extraction (design open question 1, issue #44).
# True: refuse unless the caller passes --allow-restricted; with the flag, convert and record a
# fact. False: convert every such PDF and record the fact. This is the one place to flip it.
REFUSE_RESTRICTED = True


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _str(value: Any) -> str | None:
    if value is None:
        return None
    s = str(value).strip()
    return s or None


def read_meta(pdf: pikepdf.Pdf) -> dict[str, Any]:
    root = pdf.Root
    docinfo = pdf.docinfo

    # XMP dc:title wins over the legacy Info dictionary, as PDF/UA requires XMP.
    # Not used as a context manager: exiting one writes XMP back into docinfo, which
    # would clobber /Title when there is no XMP title.
    title = None
    try:
        xmp = pdf.open_metadata(set_pikepdf_as_editor=False, update_docinfo=False)
        title = _str(xmp.get("dc:title"))
    except Exception:
        pass  # malformed XMP is common; fall back to docinfo
    title = title or _str(docinfo.get("/Title"))

    mark_info = root.get("/MarkInfo")
    viewer_prefs = root.get("/ViewerPreferences")

    return {
        "title": title,
        "lang": _str(root.get("/Lang")),
        "author": _str(docinfo.get("/Author")),
        "producer": _str(docinfo.get("/Producer")),
        "creator": _str(docinfo.get("/Creator")),
        "pdf_version": pdf.pdf_version,
        "page_count": len(pdf.pages),
        "tagged": bool(mark_info is not None and mark_info.get("/Marked")),
        "has_struct_tree": "/StructTreeRoot" in root,
        "display_doc_title": bool(viewer_prefs is not None
                                  and viewer_prefs.get("/DisplayDocTitle")),
        "encrypted": pdf.is_encrypted,
        "allows_accessibility": pdf.allow.accessibility,
        "allows_extract": pdf.allow.extract,
        "repair_warnings": len(pdf.get_warnings()),
    }


def open_pdf(path: Path, password: str = "") -> pikepdf.Pdf:
    """Open (and implicitly repair) a PDF. Raises pikepdf.PasswordError if locked, and
    pikepdf.PdfError with a plain message if the file is not a PDF or cannot be repaired."""
    try:
        return pikepdf.open(path, password=password)
    except pikepdf.PasswordError:
        raise
    except pikepdf.PdfError as e:
        raise pikepdf.PdfError("not a PDF, or too damaged to repair") from e


def extraction_allowed(pdf: pikepdf.Pdf) -> bool:
    """False when the PDF's owner has set the permission that forbids text extraction."""
    return bool(pdf.allow.extract)


def restricted_action(allows_extract: bool, allow_restricted: bool) -> str:
    """Decide what to do with a PDF, using REFUSE_RESTRICTED for a restricted one.

    Returns "proceed" (extraction permitted), "flag" (convert and record an
    extract-forbidden fact) or "refuse" (stop before extracting)."""
    if allows_extract:
        return "proceed"
    if allow_restricted or not REFUSE_RESTRICTED:
        return "flag"
    return "refuse"


def publish_original(src: Path, dst: Path) -> None:
    """Copy the input to `dst` byte for byte: the reader's copy of the document as supplied."""
    shutil.copyfile(src, dst)


def normalize(src: Path, dst: Path, password: str = "") -> None:
    """Write the canonical working copy: repaired by qpdf, decrypted, and linearized.

    Every stage after ingest reads this copy, never the original. qpdf tolerates damage
    that other readers don't (e.g. pdfplumber sees 0 pages when junk precedes `%PDF-`),
    and linearizing makes the same file servable with HTTP range requests. The copy is the
    same bytes each time it is made (its /ID is derived from its content, not the clock), so a
    stage keyed on those bytes (reflow.stagecache) still hits after the copy is made again.
    """
    with open_pdf(src, password) as pdf:
        pdf.save(dst, linearize=True, deterministic_id=True)
