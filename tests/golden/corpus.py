"""Sample documents, their conversions (cached by code and PDF hash), and golden specs.

A conversion is reused while src/reflow/**/*.py and the PDF are unchanged. The cache lives
under .pytest_cache/reflow-golden/<slug>/<hash>/ in the repository root.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from dataclasses import dataclass
from pathlib import Path

import pypdfium2 as pdfium

from checks import Assertion, Node, parse_html

REPO = Path(__file__).resolve().parents[2]
SPEC_DIR = Path(__file__).resolve().parent / "pages"
CACHE_ROOT = REPO / ".pytest_cache" / "reflow-golden"

# Slugs match web/src/docs.ts, so a golden page can be looked up on the test page.
DOCUMENTS = {
    "resnet": "samples/resnet.pdf",
    "fw9": "samples/fw9.pdf",
    "p17": "samples/p17.pdf",
    "naca": "samples/naca-ocr.pdf",
    "pima-directory": "samples/azblue/ma-provider-directory-pima.pdf",
    "maricopa-directory": "samples/azblue/ma-provider-directory-maricopa-pinal.pdf",
    "budget-appendix": "samples/budget-app.pdf",
}


@dataclass
class PageSpec:
    id: str  # e.g. "fw9-1"; the file is tests/golden/pages/<id>.json
    doc: str
    page: int
    description: str
    assertions: list[Assertion]


def load_specs(only: str | None = None) -> list[PageSpec]:
    """All page specs, sorted; `only` keeps the ids that contain the substring."""
    specs = []
    for path in sorted(SPEC_DIR.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        spec_id = path.stem
        if only and only not in spec_id:
            continue
        doc, page = data["doc"], int(data["page"])
        if doc not in DOCUMENTS:
            raise ValueError(f"{path.name}: unknown doc {doc!r}")
        asserts = []
        for i, raw in enumerate(data["assertions"]):
            check = next(k for k in raw if k not in ("xfail", "why"))
            asserts.append(Assertion(check=check, value=raw[check], xfail=raw.get("xfail"),
                                     why=raw.get("why"), index=i, spec_id=spec_id))
        specs.append(PageSpec(spec_id, doc, page, data.get("description", ""), asserts))
    return specs


_code_hash: str | None = None


def code_hash() -> str:
    """Hash of every Python file under src/reflow, computed once per process."""
    global _code_hash
    if _code_hash is None:
        h = hashlib.sha256()
        for path in sorted((REPO / "src" / "reflow").rglob("*.py")):
            h.update(str(path.relative_to(REPO)).encode())
            h.update(path.read_bytes())
        _code_hash = h.hexdigest()
    return _code_hash


class DocOutput:
    """A converted document: the page transcript and the PDF's text layer."""

    def __init__(self, slug: str, out_dir: Path):
        self.slug = slug
        self.out_dir = out_dir
        self.manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
        self._chunks: dict[str, dict[int, Node]] = {}
        self._pdf = None

    def _chunk_pages(self, href: str) -> dict[int, Node]:
        if href not in self._chunks:
            html = (self.out_dir / href).read_text(encoding="utf-8")
            root = parse_html(html)
            pages = {}
            for n in root.walk():
                if n.tag == "div" and n.attrs.get("class", "") == "pg" and "data-page" in n.attrs:
                    pages[int(n.attrs["data-page"])] = n
            self._chunks[href] = pages
        return self._chunks[href]

    def page(self, number: int) -> Node:
        for c in self.manifest["chunks"]:
            if c["first"] <= number <= c["last"]:
                pages = self._chunk_pages(c["href"])
                if number in pages:
                    return pages[number]
        raise KeyError(f"{self.slug}: page {number} is not in the converted output")

    def pdf_text(self, number: int) -> str:
        if self._pdf is None:
            self._pdf = pdfium.PdfDocument(str(REPO / DOCUMENTS[self.slug]))
        page = self._pdf[number - 1]
        textpage = page.get_textpage()
        try:
            return textpage.get_text_range()
        finally:
            textpage.close()
            page.close()


class Corpus:
    """Converts documents on first use and keeps the results for the session."""

    def __init__(self) -> None:
        self._docs: dict[str, DocOutput] = {}

    def doc(self, slug: str) -> DocOutput:
        if slug not in self._docs:
            self._docs[slug] = DocOutput(slug, self.convert(slug))
        return self._docs[slug]

    def convert(self, slug: str) -> Path:
        """Return the cached conversion of `slug`, converting it first if the code or the
        PDF has changed since it was made."""
        from reflow.convert import convert as run_convert

        pdf = REPO / DOCUMENTS[slug]
        h = hashlib.sha256(code_hash().encode())
        h.update(pdf.read_bytes())
        key = h.hexdigest()[:16]
        slug_dir = CACHE_ROOT / slug
        out = slug_dir / key
        if (out / "manifest.json").exists():
            return out
        tmp = slug_dir / f".{key}.tmp-{os.getpid()}"
        shutil.rmtree(tmp, ignore_errors=True)
        run_convert(pdf, tmp, page_images=False)
        shutil.rmtree(out, ignore_errors=True)
        tmp.rename(out)
        for old in slug_dir.iterdir():
            if old.is_dir() and old.name != key and not old.name.startswith("."):
                shutil.rmtree(old, ignore_errors=True)
        return out
