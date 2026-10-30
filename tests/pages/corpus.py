"""Sample documents, conversions cached by code, packages, PDF and OCR availability, and page-check
specs.

A conversion is reused while src/reflow, the conversion's package versions, the PDF and OCR
availability are unchanged. The cache lives under .pytest_cache/reflow-page-checks/<slug>/<hash>/
in the main checkout, shared by every worktree.

Quick mode (`pytest -m pages --quick`, or REFLOW_PAGE_CHECKS_QUICK=1) converts only the pages the
selected tests need, with QUICK_CONTEXT pages either side plus a spread of pages for the font
statistics, cut from a copy of each document longer than QUICK_FULL_PAGES. Whole-document
heuristics (running headers, the title, chunking) see that excerpt instead of the whole document.
Use quick mode on branches; run the full suite once on main after merging.
"""

from __future__ import annotations

import atexit
import hashlib
import json
import os
import shutil
import subprocess
import sys
from collections.abc import Iterable
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

import pikepdf
import pypdfium2 as pdfium

from reflow.ingest.ocr import make_runner
from reflow.stagecache import tool_versions

from checks import Assertion, Node, parse_html

REPO = Path(__file__).resolve().parents[2]
SPEC_DIR = Path(__file__).resolve().parent / "specs"


def _main_checkout() -> Path:
    """The main checkout, which every git worktree of the repository shares."""
    try:
        common = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
                                cwd=REPO, capture_output=True, text=True, check=True).stdout.strip()
        return Path(common).parent
    except (OSError, subprocess.CalledProcessError):
        return REPO


MAIN = _main_checkout()


def _shared_root() -> Path:
    """The main checkout's .pytest_cache, so one warm cache serves every worktree.
    REFLOW_PAGE_CHECKS_CACHE overrides the directory."""
    if override := (os.environ.get("REFLOW_PAGE_CHECKS_CACHE") or os.environ.get("REFLOW_GOLDEN_CACHE")):
        return Path(override)
    return MAIN / ".pytest_cache"


def source(slug: str) -> Path:
    """The document's PDF. Some samples are gitignored and live only in the main checkout, so a
    fresh worktree reads them from there."""
    here = REPO / DOCUMENTS[slug]
    return here if here.exists() else MAIN / DOCUMENTS[slug]


# Entries are keyed by the code's hash, so branches with different code can share the cache.
CACHE_ROOT = _shared_root() / "reflow-page-checks"
QUICK_CACHE_ROOT = _shared_root() / "reflow-page-checks-quick"
STAGE_ROOT = _shared_root() / "reflow-page-checks-stages"   # OCR and extraction, see reflow.stagecache
KEEP_VERSIONS = 8  # conversions kept per document (the most recently used), across branches
QUICK_FULL_PAGES = 20  # documents up to this long are converted whole even in quick mode
QUICK_CONTEXT = 2  # pages kept either side of a tested page, so running headers still repeat
# Heading levels rank font sizes over the whole document, so an excerpt also keeps the front
# matter and pages spread evenly through the rest, to see every heading size.
QUICK_FRONT = 6
QUICK_SPREAD = 40


def quick_mode() -> bool:
    return (os.environ.get("REFLOW_PAGE_CHECKS_QUICK") or os.environ.get("REFLOW_GOLDEN_QUICK") or "") not in ("", "0")


def converted_whole(slug: str) -> bool:
    """True when quick mode converts the document whole, so its output matches a full run."""
    with pikepdf.open(source(slug)) as pdf:
        return len(pdf.pages) <= QUICK_FULL_PAGES

# Slugs match web/src/docs.ts, so a page check can be looked up on the test page.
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
    "az-privacy-release-spanish": "samples/azblue/site/privacy-release-spanish.pdf",
    "az-deceased-member-affidavit": "samples/azblue/site/deceased-member-affidavit.pdf",
    "az-medical-claim-es": "samples/azblue/site/medical-claim-es.pdf",
    "az-group-contract-form": "samples/azblue/site/group-contract-form.pdf",
    "az-dental-claim-form": "samples/azblue/site/dental-claim-form.pdf",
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
    # Not on the site (web/src/docs.ts): kept as page checks only.
    "bluejourney-directory": "samples/azblue/ma-provider-directory-bluejourney-sp.pdf",
    # samples/docaccess (gitignored): the DocAccess comparison, docs/research/docaccess-comparison.md.
    "docaccess-chem-math": "samples/docaccess/01-chem-math.pdf",
    "docaccess-permit": "samples/docaccess/02-building-permit-applications.pdf",
    "docaccess-assessment-appeal": "samples/docaccess/03-assessment-appeal-application.pdf",
    "docaccess-calendar": "samples/docaccess/04-school-district-calendar.pdf",
    "docaccess-legislation": "samples/docaccess/05-legislation-tracked-changes.pdf",
    "docaccess-rfp": "samples/docaccess/06-complex-rfp-diagrams.pdf",
    "docaccess-audit": "samples/docaccess/07-financial-audit-comprehensive.pdf",
    "docaccess-brochure": "samples/docaccess/08-multi-column-brochure.pdf",
    "docaccess-budget": "samples/docaccess/09-scanned-budget-handwriting.pdf",
    "docaccess-directory": "samples/docaccess/10-directory-providers.pdf",
    "docaccess-carmel": "samples/docaccess/11-timelines-difficult-graphics.pdf",
    "practitioner-data-form": "samples/azblue/practitioner-data-form.pdf",
    "provider-guide-05-admin": "samples/azblue/provider-guide-05-admin.pdf",
    # More of samples/azblue/site (gitignored, like the three az-* forms above).
    "az-medsup-application": "samples/azblue/site/medsup-application.pdf",
    "az-hca-nondiscrim-multilang": "samples/azblue/site/hca-nondiscrim-multilang.pdf",
    "az-tsmc-hsa-mandarin": "samples/azblue/site/tsmc-hsa-mandarin-2024.pdf",
    "az-medsup-outline": "samples/azblue/site/medsup-outline-coverage.pdf",
    "az-aca-guide-es": "samples/azblue/site/aca-shoppers-guide-es.pdf",
    "az-tucson-employee-booklet": "samples/azblue/site/tucson-employee-booklet.pdf",
    "az-remittance-advice-scan": "samples/azblue/site/remittance-advice-medical.pdf",
    "az-tucson-member-guide": "samples/azblue/site/tucson-member-guide.pdf",
    "az-ma-formulary-es": "samples/azblue/site/ma-formulary-es.pdf",
    "az-bluedental-manual": "samples/azblue/site/bluedental-provider-manual.pdf",
    "az-advance-directive-bilingual": "samples/azblue/site/advance-directive-notice-bilingual.pdf",
    "az-checkup-checklist": "samples/azblue/site/checkup-checklist.pdf",
    "az-medsup-rate-sheet": "samples/azblue/site/medsup-rate-sheet.pdf",
    "az-accident-insurance-flyer": "samples/azblue/site/accident-insurance-flyer.pdf",
    # The covers whose title #160 published as a fragment or the wrong block.
    "az-bluecard-provider-guide": "samples/azblue/site/bluecard-provider-guide.pdf",
    "az-appt-representative-bilingual": "samples/azblue/site/appt-representative-bilingual.pdf",
    "az-ma-vision-flyer-bilingual": "samples/azblue/site/ma-vision-flyer-bilingual.pdf",
    "az-large-group-member-guide-with-rx":
        "samples/azblue/site/large-group-member-guide-with-rx.pdf",
    "az-ma-sob-classic-maricopa-en": "samples/azblue/site/ma-sob-classic-maricopa-en.pdf",
    "az-claim-form-instruction-booklet": "samples/azblue/site/claim-form-instruction-booklet.pdf",
    "az-nurse-on-call-flyer": "samples/azblue/site/nurse-on-call-flyer.pdf",
    "az-bluehpn-benefits": "samples/azblue/site/bluehpn-benefits.pdf",
    "az-claim-submission-guide":
        "samples/azblue/site/19-claim-submission-provider-operating-guide.pdf",
    "az-audit-compliance-and-risk-committee-charter":
        "samples/azblue/site/audit-compliance-and-risk-committee-charter.pdf",
    "az-hca-member-handbook": "samples/azblue/site/hca-member-handbook-2026.pdf",
    "az-assistant-surgeon-codes": "samples/azblue/site/assistant-surgeon-codes-2026-01.pdf",
    "az-ma-appeals-form": "samples/azblue/site/ma-appeals-form-2026.pdf",
    "az-psych-pa-form": "samples/azblue/site/psych-pa-form.pdf",
    "az-group-ppo-sob": "samples/azblue/site/group-ppo-sob.pdf",
    "az-sbc-p7950": "samples/azblue/site/sbc-2026-p7950.pdf",
    "az-stigma-media-kit": "samples/azblue/site/stigma-free-az-media-kit.pdf",
    "az-ms-dental-claim-form": "samples/azblue/site/ms-dental-claim-form.pdf",
}


@dataclass
class PageSpec:
    id: str  # e.g. "fw9-1"; the file is tests/pages/specs/<id>.json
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
        checks = {a.check for a in asserts}
        if "alt_not" in checks and not checks & {"figures", "min_figures"}:
            # A page that lost every picture has no alt to match: it would pass alt_not.
            raise ValueError(f"{path.name}: alt_not needs a figures or min_figures check")
        specs.append(PageSpec(spec_id, doc, page, data.get("description", ""), asserts))
    return specs


def source_text(slug: str, page: int) -> str:
    """Read a 1-based source PDF page's text layer without converting the document."""
    with pdfium.PdfDocument(str(source(slug))) as pdf:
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


TIMING_FILE = "page-checks-timing.json"


def ocr_failed(summary) -> bool:
    """An OCR runner was available but failed on some pages: the output is incomplete."""
    return summary.ocr.runner != "none" and bool(summary.ocr.failed)


def publish(tmp: Path, out: Path, *, replace: bool = False) -> None:
    """Move a finished conversion into the shared cache without a window in which `out` holds
    partial content. An existing complete entry is kept (another worktree published first)
    unless `replace`; then it is renamed aside, ours renamed in, and the old one removed."""
    if (out / "manifest.json").exists() and not replace:
        shutil.rmtree(tmp, ignore_errors=True)
        return
    aside = None
    if out.exists():
        aside = out.with_name(f".{out.name}.old-{os.getpid()}")
        shutil.rmtree(aside, ignore_errors=True)
        try:
            out.rename(aside)
        except OSError:  # another process moved it first
            aside = None
    try:
        tmp.rename(out)
    except OSError:  # another process published in the gap: keep theirs, discard ours
        shutil.rmtree(tmp, ignore_errors=True)
    if aside is not None:
        shutil.rmtree(aside, ignore_errors=True)


def _write_timing(out_dir: Path, summary) -> None:
    """Keep the conversion's stage seconds and page count next to its output, for the scorecard
    (tests/pages/report.py --scorecard). Entries converted before this existed have no file."""
    seconds = {k: round(float(v), 3) for k, v in dict(summary.seconds).items()}
    (out_dir / TIMING_FILE).write_text(
        json.dumps({"pages": summary.pages, "seconds": seconds}), encoding="utf-8")


class DocOutput:
    """A converted document: the page transcript and the PDF's text layer."""

    def __init__(self, slug: str, out_dir: Path, page_map: dict[int, int] | None = None):
        self.slug = slug
        self.out_dir = out_dir
        self.page_map = page_map  # source page → excerpt page, for a quick-mode excerpt
        self.manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
        self._chunks: dict[str, dict[int, Node]] = {}
        self._shell: Node | None = None
        self._document: dict | None = None
        self._review: list[dict] | None = None
        self._pdf = None

    def review(self) -> list[dict]:
        """The parsed review.json: one item per node or page in the review queue."""
        if self._review is None:
            self._review = json.loads((self.out_dir / "review.json").read_text(encoding="utf-8"))
        return self._review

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

    def excerpt_page(self, number: int) -> int:
        """The page's number in the converted output: the same in a whole conversion, the
        excerpt's own in quick mode. KeyError for a page outside the excerpt."""
        if self.page_map is None:
            return number
        if number not in self.page_map:
            raise KeyError(f"{self.slug}: page {number} is not in the quick excerpt")
        return self.page_map[number]

    def document(self) -> dict:
        """The parsed document.json: the node tree with every node's facts (the ledger)."""
        if self._document is None:
            self._document = json.loads((self.out_dir / "document.json").read_text(encoding="utf-8"))
        return self._document

    def page(self, number: int) -> Node:
        number = self.excerpt_page(number)
        for c in self.manifest["chunks"]:
            if c["first"] <= number <= c["last"]:
                pages = self._chunk_pages(c["href"])
                if number in pages:
                    return pages[number]
        raise KeyError(f"{self.slug}: page {number} is not in the converted output")

    def pdf_text(self, number: int) -> str:
        if self._pdf is None:
            self._pdf = pdfium.PdfDocument(str(source(self.slug)))
        page = self._pdf[number - 1]
        textpage = page.get_textpage()
        try:
            return textpage.get_text_range()
        finally:
            textpage.close()
            page.close()


class Corpus:
    """Converts documents (all the ones a run needs at once, in `prepare`) and keeps the
    results for the session. In quick mode `prepare` also takes the pages each document needs."""

    def __init__(self, quick: bool | None = None) -> None:
        self.quick = quick_mode() if quick is None else quick
        self._docs: dict[str, DocOutput] = {}
        self._errors: dict[str, BaseException] = {}
        self._pages: dict[str, tuple[int, ...]] = {}  # quick mode: the excerpt's source pages
        self._unpublished: dict[str, Path] = {}  # conversions kept for this run only, not cached

    def doc(self, slug: str) -> DocOutput:
        if slug not in self._docs:
            if slug not in self._errors and not self._cached(slug):
                self.prepare([slug])
            if slug in self._errors:
                raise RuntimeError(f"{slug}: conversion failed") from self._errors[slug]
            pages = self._pages.get(slug)
            page_map = {p: i for i, p in enumerate(pages, 1)} if pages else None
            out = self._out(slug)
            if slug not in self._unpublished:
                os.utime(out)  # most recently used: kept when older entries are pruned
            self._docs[slug] = DocOutput(slug, out, page_map)
        return self._docs[slug]

    def _key(self, slug: str) -> str:
        h = hashlib.sha256(code_hash().encode())
        h.update(tool_versions().encode())
        h.update(source(slug).read_bytes())
        h.update(b"ocr" if make_runner("auto") is not None else b"no-ocr")
        if pages := self._pages.get(slug):
            h.update(b"pages:" + ",".join(map(str, pages)).encode())
        return h.hexdigest()[:16]

    def _path(self, slug: str) -> Path:
        return (QUICK_CACHE_ROOT if self._pages.get(slug) else CACHE_ROOT) / slug / self._key(slug)

    def _out(self, slug: str) -> Path:
        """Where this run reads the document's conversion from: the cache, or the private copy
        of one that was not published."""
        return self._unpublished.get(slug) or self._path(slug)

    def _cached(self, slug: str) -> bool:
        return (self._out(slug) / "manifest.json").exists()

    def _excerpt_pages(self, slug: str, wanted: Iterable[int]) -> tuple[int, ...] | None:
        """The source pages of a quick excerpt, or None to convert the whole document."""
        with pikepdf.open(source(slug)) as pdf:
            count = len(pdf.pages)
        if count <= QUICK_FULL_PAGES:
            return None
        keep = {p for w in wanted for p in range(w - QUICK_CONTEXT, w + QUICK_CONTEXT + 1)}
        keep |= set(range(1, QUICK_FRONT + 1))
        keep |= {1 + i * (count - 1) // (QUICK_SPREAD - 1) for i in range(QUICK_SPREAD)}
        return tuple(sorted(p for p in keep if 1 <= p <= count))

    @staticmethod
    def _write_excerpt(slug: str, pages: tuple[int, ...], dest: Path) -> Path:
        """A copy of the document with only `pages`. Deleting the other pages keeps the
        catalog: the tag tree, the form fields and the outline stay for the pages kept."""
        with pikepdf.open(source(slug)) as pdf:
            keep = set(pages)
            for i in reversed(range(len(pdf.pages))):
                if i + 1 not in keep:
                    del pdf.pages[i]
            if "/PageLabels" in pdf.Root:
                del pdf.Root.PageLabels  # labels number the original pages
            pdf.save(dest, static_id=True)  # same bytes each run, so stage caches can key on them
        return dest

    def prepare(self, slugs: Iterable[str], *, pages: dict[str, set[int]] | None = None,
                jobs: int | None = None, max_docs: int | None = None, fresh: bool = False) -> None:
        """Convert every document in `slugs` that is not cached (keyed by code, PDF, OCR
        availability and, in quick mode, the excerpt's pages), `max_docs` at a time, each in
        a process of its own (documents of more than 200 pages also get `jobs` page workers).
        The PDF reading (OCR, extraction) is kept in STAGE_ROOT, keyed by the PDF and only the
        code it runs (reflow.stagecache), so an edit to analysis or rendering code redoes
        only the later stages. A document that fails is remembered and raised when its tests ask
        for it, so the others still run. In quick mode `pages` names the pages each document's
        tests need; a document missing from it is converted whole. `fresh` converts even a cached
        document, to record its conversion timing again."""
        from reflow.convert import convert_many, default_jobs

        slugs = list(dict.fromkeys(slugs))
        if self.quick and pages:
            for slug in slugs:
                if slug in pages and slug not in self._pages:
                    if excerpt := self._excerpt_pages(slug, pages[slug]):
                        self._pages[slug] = excerpt
        todo = [s for s in slugs if s not in self._errors and (fresh or not self._cached(s))]
        if not todo:
            return
        # Biggest first, so the long documents don't start last and run alone at the end.
        todo.sort(key=lambda s: len(self._pages.get(s, ())) or source(s).stat().st_size,
                  reverse=True)
        tmps, sources = {}, {}
        for slug in todo:
            slug_dir = self._path(slug).parent
            slug_dir.mkdir(parents=True, exist_ok=True)
            tmps[slug] = slug_dir / f".{self._key(slug)}.tmp-{os.getpid()}"
            shutil.rmtree(tmps[slug], ignore_errors=True)
            sources[slug] = source(slug)
            if excerpt := self._pages.get(slug):
                # Keep the document's file name: the filename-fallback title depends on it.
                src_dir = slug_dir / f".{self._key(slug)}.src-{os.getpid()}"
                shutil.rmtree(src_dir, ignore_errors=True)
                src_dir.mkdir()
                sources[slug] = self._write_excerpt(slug, excerpt, src_dir / sources[slug].name)
        results = convert_many([(sources[s], tmps[s]) for s in todo], isolate=True,
                               jobs=jobs or min(4, default_jobs()),
                               max_docs=max_docs or max(2, (os.cpu_count() or 1) // 2),
                               page_images=False, stage_cache=STAGE_ROOT)
        for slug, result in zip(todo, results):
            if sources[slug].parent.name.startswith("."):
                shutil.rmtree(sources[slug].parent, ignore_errors=True)
            if not result.ok:
                self._errors[slug] = result.error
                shutil.rmtree(tmps[slug], ignore_errors=True)
                continue
            key = self._key(slug)
            slug_dir = self._path(slug).parent
            out = slug_dir / key
            _write_timing(tmps[slug], result.summary)
            if ocr_failed(result.summary):
                # Tests read this run's output, but a conversion that lost pages to an OCR
                # failure (a timeout under load) must not satisfy later runs.
                print(f"warning: {slug}: OCR failed on pages "
                      f"{sorted(result.summary.ocr.failed)}; the conversion is not cached",
                      file=sys.stderr)
                private = slug_dir / f".{key}.unpublished-{os.getpid()}"
                shutil.rmtree(private, ignore_errors=True)
                tmps[slug].rename(private)
                atexit.register(shutil.rmtree, private, ignore_errors=True)
                self._unpublished[slug] = private
                continue
            publish(tmps[slug], out, replace=fresh)
            entries = sorted((d for d in slug_dir.iterdir()
                              if d.is_dir() and d.name != key and not d.name.startswith(".")),
                             key=lambda d: d.stat().st_mtime, reverse=True)
            for old in entries[KEEP_VERSIONS - 1:]:
                shutil.rmtree(old, ignore_errors=True)
