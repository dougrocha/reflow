"""Read a candidate, an accessible version of the PDF from any vendor, into pieces of text and a
count of form controls. The shell around reflow.verify.htmltext.

A candidate is
- an HTML file: any vendor's page, or DocAccess's saved transcript DOM;
- a folder: a reflow published folder or a `reflow convert` output (`chunks/*.html`), else the
  folder's `*.html`;
- a tagged PDF: the text of its structure tree in reading order (Figure `/Alt` is a description);
  a PDF with no tags is read page by page as plain text;
- a `.txt` file; a form feed (\\f) ends a page.

A PDF candidate is read with pdfplumber, not Poppler, so a candidate that is the source itself is
still read by a second reader.
"""

from __future__ import annotations

from pathlib import Path

import pikepdf

from reflow.verify.htmltext import read_html, vendor_of
from reflow.verify.model import Candidate, Piece
from reflow.verify.source import widgets


class CandidateError(Exception):
    """The candidate cannot be read."""


def _text(path: Path) -> str:
    return path.read_bytes().decode("utf-8", errors="replace")


def read(path: Path, vendor: str | None = None, content_selector: str | None = None) -> Candidate:
    if path.is_dir():
        return _folder(path, vendor, content_selector)
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return _pdf(path)
    if suffix == ".txt":
        return _txt(path)
    if suffix in (".html", ".htm", ".xhtml"):
        return _html([path], vendor, content_selector, "html")
    # No telling suffix: read it as HTML when it looks like markup, else as text.
    head = _text(path)[:2000].lstrip().lower()
    if head.startswith(("<!doctype", "<html", "<")):
        return _html([path], vendor, content_selector, "html")
    return _txt(path)


def _folder(path: Path, vendor: str | None, content_selector: str | None) -> Candidate:
    files = sorted((path / "chunks").glob("*.html")) if (path / "chunks").is_dir() else []
    if not files:
        files = sorted(p for p in path.glob("*.html") if p.name != "index.html") \
            or sorted(path.glob("*.html"))
    if not files:
        raise CandidateError(f"{path}: no chunks/*.html or *.html in this folder")
    return _html(files, vendor, content_selector, "folder")


def _html(files: list[Path], vendor: str | None, content_selector: str | None, fmt: str
          ) -> Candidate:
    texts = [_text(f) for f in files]
    chosen = vendor or vendor_of(texts[0])
    pieces: list[Piece] = []
    controls: dict[int | None, int] = {}
    paged = False
    for text in texts:
        try:
            got, counted, was_paged, _ = read_html(text, chosen, content_selector)
        except ValueError as error:
            raise CandidateError(str(error)) from error
        pieces += got
        paged = paged or was_paged
        for page, count in counted.items():
            controls[page] = controls.get(page, 0) + count
    return Candidate(tuple(pieces), tuple(sorted(controls.items(), key=_order)), chosen, fmt, paged)


def _order(item: tuple[int | None, int]) -> tuple[int, int]:
    return (10**9 if item[0] is None else item[0], item[1])


def _txt(path: Path) -> Candidate:
    parts = _text(path).split("\f")
    if parts and not parts[-1].strip():
        parts.pop()
    paged = len(parts) > 1
    pieces = tuple(Piece("content", part, n if paged else None)
                   for n, part in enumerate(parts, start=1) if part.strip())
    return Candidate(pieces, (), "text", "txt", paged)


# ---- a PDF as candidate ---------------------------------------------------------------------------

def _pdf(path: Path) -> Candidate:
    import pdfplumber  # a second reader of text; the converter's use of it is not imported

    try:
        doc = pikepdf.open(path)
    except Exception as error:  # noqa: BLE001
        raise CandidateError(f"{path}: {type(error).__name__}: {error}") from error
    with doc, pdfplumber.open(path) as plumber:
        index = {page.objgen: n for n, page in enumerate(doc.pages, start=1)}
        controls = tuple(sorted(widgets(path).items()))
        root = doc.Root.get("/StructTreeRoot")
        tagged = root is not None and "/K" in root
        pieces = _tagged(doc, plumber, root, index) if tagged else []
        if not any(p.kind == "content" for p in pieces):
            pieces = [Piece("content", page.extract_text() or "", n)
                      for n, page in enumerate(plumber.pages, start=1)]
            pieces = [p for p in pieces if p.text.strip()]
    return Candidate(tuple(pieces), controls, "tagged-pdf" if tagged else "pdf", "pdf", True)


def _tagged(doc, plumber, root, index: dict) -> list[Piece]:
    """The structure tree's marked content, in tree order, as pieces of text."""
    from pdfplumber.utils import extract_text

    by_page: dict[int, dict[int, list]] = {}

    def chars_of(page: int) -> dict[int, list]:
        if page not in by_page:
            groups: dict[int, list] = {}
            for char in plumber.pages[page - 1].chars:
                if char.get("mcid") is not None:
                    groups.setdefault(char["mcid"], []).append(char)
            by_page[page] = groups
        return by_page[page]

    def page_of(node, inherited: int | None) -> int | None:
        pg = node.get("/Pg") if isinstance(node, pikepdf.Dictionary) else None
        return index.get(pg.objgen) if pg is not None else inherited

    out: list[Piece] = []
    seen: set[tuple[int, int]] = set()
    stack: list[tuple[object, int | None]] = [(root, None)]
    while stack:
        node, inherited = stack.pop()
        if isinstance(node, int):
            if inherited is not None and 0 < inherited <= len(plumber.pages):
                chars = chars_of(inherited).get(node)
                if chars:
                    out.append(Piece("content", extract_text(chars), inherited))
            continue
        if isinstance(node, pikepdf.Array):
            stack.extend((kid, inherited) for kid in reversed(list(node)))
            continue
        if not isinstance(node, pikepdf.Dictionary):
            continue
        key = node.objgen
        if key != (0, 0):
            if key in seen:
                continue
            seen.add(key)
        kind = str(node.get("/Type", ""))
        page = page_of(node, inherited)
        if kind == "/MCR":
            if "/MCID" in node:
                stack.append((int(node["/MCID"]), page_of(node, inherited)))
            continue
        if kind == "/OBJR":
            continue
        if "/ActualText" in node:
            out.append(Piece("content", str(node["/ActualText"]), page))
            continue
        if str(node.get("/S", "")) == "/Figure" and str(node.get("/Alt", "")).strip():
            out.append(Piece("description", str(node["/Alt"]), page, "alt"))
        if "/K" in node:
            stack.append((node["/K"], page))
    return out
