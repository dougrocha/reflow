"""Sample documents, conversions cached by code, PDF and OCR availability, and golden specs.

A conversion is reused while src/reflow, the PDF and OCR availability are unchanged. The cache lives
under .pytest_cache/reflow-golden/<slug>/<hash>/ in the repository root.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from collections.abc import Iterable
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

import pypdfium2 as pdfium

from reflow.ingest.ocr import make_runner

from checks import Assertion, Node, parse_html

REPO = Path(__file__).resolve().parents[2]
SPEC_DIR = Path(__file__).resolve().parent / "pages"
CACHE_ROOT = REPO / ".pytest_cache" / "reflow-golden"

# Slugs match web/src/docs.ts, so a golden page can be looked up on the test page.
DOCUMENTS = {
    "resnet": "samples/resnet.pdf",
    "fw9": "samples/fw9.pdf",
    "uscis-i9": "samples/corpus/uscis-i9.pdf",
    "p17": "samples/p17.pdf",
    "naca": "samples/naca-ocr.pdf",
    "pima-directory": "samples/azblue/ma-provider-directory-pima.pdf",
    "maricopa-directory": "samples/azblue/ma-provider-directory-maricopa-pinal.pdf",
    "budget-appendix": "samples/budget-app.pdf",
    "nchs-bar-chart": "samples/corpus/nchs-bar-chart.pdf",
    "census-p60-273": "samples/corpus/census-p60-273.pdf",
    "cdc-firstline-slides-es": "samples/corpus/cdc-firstline-slides-es.pdf",
    "irs-w4-2026": "samples/corpus/irs-w4-2026.pdf",
    "cdc-hepb-arabic": "samples/corpus/cdc-hepb-arabic.pdf",
    "scotus-mahmoud-v-taylor": "samples/corpus/scotus-mahmoud-v-taylor.pdf",
    "frcp-2025": "samples/corpus/frcp-2025.pdf",
    "nasa-se-handbook": "samples/corpus/nasa-se-handbook.pdf",
    "epa-ghg-inventory-2024": "samples/corpus/epa-ghg-inventory-2024.pdf",
    "cdc-antibiotics-trifold": "samples/corpus/cdc-antibiotics-trifold.pdf",
    "cdc-antibiotics-korean": "samples/corpus/cdc-antibiotics-korean.pdf",
    "scan": "samples/scan.pdf",
    "arxiv": "samples/arxiv.pdf",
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
    has_ocr = make_runner("auto") is not None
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
            check = next(k for k in raw if k not in ("xfail", "xfail_without_ocr", "why"))
            if check == "min_recall" and isinstance(raw[check], dict):
                value = raw[check]
                if type(value["floor"]) not in (int, float):
                    raise ValueError(f"{path.name}: min_recall floor must be a number")
                ref = value["reference"]
                if ref["doc"] not in DOCUMENTS:
                    raise ValueError(f"{path.name}: unknown reference doc {ref['doc']!r}")
                if type(ref["page"]) is not int or ref["page"] < 1:
                    raise ValueError(f"{path.name}: reference page must be a positive integer")
            xfail = raw.get("xfail") or (raw.get("xfail_without_ocr") if not has_ocr else None)
            asserts.append(Assertion(check=check, value=raw[check], xfail=xfail,
                                     why=raw.get("why"), index=i, spec_id=spec_id))
        specs.append(PageSpec(spec_id, doc, page, data.get("description", ""), asserts))
    return specs


def source_text(slug: str, page: int) -> str:
    """Read a 1-based source PDF page's text layer without converting the document."""
    with pdfium.PdfDocument(str(REPO / DOCUMENTS[slug])) as pdf:
        with closing(pdf[page - 1]) as pdf_page:
            with closing(pdf_page.get_textpage()) as textpage:
                return textpage.get_text_range()


_code_hash: str | None = None


def code_hash() -> str:
    """Hash of every file under src/reflow (code, rendering templates and viewer assets),
    computed once per process. Bytecode caches are skipped: they change on every run."""
    global _code_hash
    if _code_hash is None:
        h = hashlib.sha256()
        files = (p for p in (REPO / "src" / "reflow").rglob("*")
                 if p.is_file() and "__pycache__" not in p.parts)
        for path in sorted(files):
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
        self._shell: Node | None = None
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

    def shell(self) -> Node:
        """The document shell (index.html): the header, and the first chunk's pages."""
        if self._shell is None:
            self._shell = parse_html((self.out_dir / "index.html").read_text(encoding="utf-8"))
        return self._shell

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
    """Converts documents (all the ones a run needs at once, in `prepare`) and keeps the
    results for the session."""

    def __init__(self) -> None:
        self._docs: dict[str, DocOutput] = {}
        self._errors: dict[str, BaseException] = {}

    def doc(self, slug: str) -> DocOutput:
        if slug not in self._docs:
            if slug not in self._errors and not self._cached(slug):
                self.prepare([slug])
            if slug in self._errors:
                raise RuntimeError(f"{slug}: conversion failed") from self._errors[slug]
            self._docs[slug] = DocOutput(slug, self._path(slug))
        return self._docs[slug]

    @staticmethod
    def _key(slug: str) -> str:
        h = hashlib.sha256(code_hash().encode())
        h.update((REPO / DOCUMENTS[slug]).read_bytes())
        h.update(b"ocr" if make_runner("auto") is not None else b"no-ocr")
        return h.hexdigest()[:16]

    def _path(self, slug: str) -> Path:
        return CACHE_ROOT / slug / self._key(slug)

    def _cached(self, slug: str) -> bool:
        return (self._path(slug) / "manifest.json").exists()

    def prepare(self, slugs: Iterable[str], *, jobs: int | None = None, max_docs: int = 2) -> None:
        """Convert every document in `slugs` that is not cached (keyed by code, PDF and OCR
        availability), `max_docs` at a time on one shared process pool. A document that fails is
        remembered and raised when its tests ask for it, so the others still run."""
        from reflow.convert import convert_many, default_jobs

        todo = [s for s in dict.fromkeys(slugs) if s not in self._errors and not self._cached(s)]
        if not todo:
            return
        # Biggest first, so the long documents don't start last and run alone at the end.
        todo.sort(key=lambda s: (REPO / DOCUMENTS[s]).stat().st_size, reverse=True)
        tmps = {}
        for slug in todo:
            slug_dir = CACHE_ROOT / slug
            slug_dir.mkdir(parents=True, exist_ok=True)
            tmps[slug] = slug_dir / f".{self._key(slug)}.tmp-{os.getpid()}"
            shutil.rmtree(tmps[slug], ignore_errors=True)
        results = convert_many([(REPO / DOCUMENTS[s], tmps[s]) for s in todo],
                               jobs=jobs or default_jobs(), max_docs=max_docs, page_images=False)
        for slug, result in zip(todo, results):
            if not result.ok:
                self._errors[slug] = result.error
                shutil.rmtree(tmps[slug], ignore_errors=True)
                continue
            key = self._key(slug)
            slug_dir = CACHE_ROOT / slug
            out = slug_dir / key
            shutil.rmtree(out, ignore_errors=True)
            tmps[slug].rename(out)
            for old in slug_dir.iterdir():
                if old.is_dir() and old.name != key and not old.name.startswith("."):
                    shutil.rmtree(old, ignore_errors=True)
