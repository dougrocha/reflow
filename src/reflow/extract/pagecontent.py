"""What pdfplumber reads from a page for the tag tree and the link annotations.

Parsing a page with pdfplumber costs about 0.3 s of CPU on a dense page (p17: 142 pages), and
both the tag tree (chars and graphics grouped by marked-content id) and the link annotations
(the words under each rectangle) need it. `PageReader` parses a page once for both, on the
conversion's pool when it has one, and, when the page-check harness opted into the stage cache
(`Options.stage_cache`), keeps the result on disk keyed by the source PDF and this module's code
(reflow.stagecache). This module imports nothing from the analysis, so editing the analysis
leaves the saved pages valid.
"""

from __future__ import annotations

import multiprocessing
import os
from collections import defaultdict
from collections.abc import Iterable
from concurrent.futures import Executor, ProcessPoolExecutor
from pathlib import Path

import pdfplumber

from reflow.analyze import geometry
from reflow.model import BBox

# The saved pages depend on this module and what it imports, nothing else.
CACHE_ENTRIES = ("reflow.extract.pagecontent",)
PAGES_PER_WORKER = 12        # a pool made here costs a process start per worker
PAGES_PER_POOL_WORKER = 4    # the conversion's pool is running already
MAX_WORKERS = 8

type Word = tuple[str, float, float, float, float]   # text, x0, x1, top, bottom


class PageContent:
    """The chars and graphics of one page, grouped by marked-content id, as plain tuples
    (so a worker process can return them): chars are (text, x0, top, x1, bottom, size).
    `words` is the page's words when they were asked for, else None."""

    def __init__(self, total: int, chars: dict[int, list[tuple]],
                 graphics: dict[int, list[BBox]], words: list[Word] | None = None):
        self.total = total
        self.chars = chars
        self.graphics = graphics
        self.words = words
        self._memo: dict[tuple[int, ...], tuple[BBox | None, str]] = {}

    @classmethod
    def from_page(cls, page, *, words: bool = False) -> PageContent:
        chars: dict[int, list[tuple]] = defaultdict(list)
        graphics: dict[int, list[BBox]] = defaultdict(list)
        for char in page.chars:
            if char.get("mcid") is not None:
                chars[char["mcid"]].append((char["text"], char["x0"], char["top"],
                                            char["x1"], char["bottom"], char["size"] or 0.0))
        for kind in ("image", "rect", "curve", "line"):
            for obj in page.objects.get(kind, ()):
                if obj.get("mcid") is not None:
                    graphics[obj["mcid"]].append(
                        (obj["x0"], obj["top"], obj["x1"], obj["bottom"]))
        found = ([(w["text"], w["x0"], w["x1"], w["top"], w["bottom"])
                  for w in page.extract_words(keep_blank_chars=False)] if words else None)
        return cls(len(page.chars), dict(chars), dict(graphics), found)

    def summary(self, mcids: list[int]) -> tuple[BBox | None, str]:
        """The box and text of the content under these MCIDs (chars first, graphics when
        there are no chars). Chains of single-child wrappers share their MCIDs: memoized."""
        key = tuple(mcids)
        found = self._memo.get(key)
        if found is None:
            chars = [c for m in mcids for c in self.chars.get(m, ())]
            boxes = [(c[1], c[2], c[3], c[4]) for c in chars]
            if not boxes:
                boxes = [b for m in mcids for b in self.graphics.get(m, ())]
            found = self._memo[key] = (geometry.union(boxes), _join(chars))
        return found


def _join(chars: list[tuple]) -> str:
    """The chars in content order as text: a space where a char starts more than a third
    of its size after the previous one ends, or on another line."""
    out: list[str] = []
    prev = None
    for char in chars:
        text, x0, _, _, bottom, size = char
        if prev is not None and text.strip() and not out[-1].isspace():
            if abs(bottom - prev[4]) > size / 2 or x0 - prev[3] > size / 3:
                out.append(" ")
        out.append(text)
        prev = char
    return " ".join("".join(out).split())


def read_pages(pdf: Path, numbers: list[int], words: bool = False) -> dict[int, PageContent]:
    """Parse these 1-based pages of `pdf` (pages beyond its end are left out)."""
    with pdfplumber.open(pdf) as plumber:
        return {n: PageContent.from_page(plumber.pages[n - 1], words=words)
                for n in numbers if 1 <= n <= len(plumber.pages)}


def read_contents(pdf: Path, numbers: list[int], jobs: int | None,
                  executor: Executor | None = None, words: bool = False):
    """(page, content) for each page in `numbers`, in order: parsed serially, on the caller's
    `executor`, or on a spawn pool made here when there is none."""
    per_worker = min(PAGES_PER_WORKER, PAGES_PER_POOL_WORKER) if executor is not None \
        else PAGES_PER_WORKER
    workers = min(jobs if jobs else MAX_WORKERS, MAX_WORKERS, os.cpu_count() or 1,
                  -(-len(numbers) // per_worker))
    if workers <= 1:
        yield from read_pages(pdf, numbers, words).items()
        return
    size = -(-len(numbers) // workers)
    runs = [numbers[i:i + size] for i in range(0, len(numbers), size)]
    if executor is not None:
        for part in executor.map(read_pages, [pdf] * len(runs), runs, [words] * len(runs)):
            yield from part.items()
        return
    context = multiprocessing.get_context("spawn")
    with ProcessPoolExecutor(max_workers=len(runs), mp_context=context) as pool:
        for part in pool.map(read_pages, [pdf] * len(runs), runs, [words] * len(runs)):
            yield from part.items()


class PageReader:
    """Pages parsed once and kept: `get` parses only the pages not read yet (and, when words
    are asked for, those read without them). A page is marked tried only once the read has
    returned, so a parse that raises leaves the pages unread and the next `get` parses them
    and raises again. `stage` is (stage cache root, the source PDF, OCR
    runner name, OCR'd pages) when the stage cache is on; the working copy is a function of
    those, so they key the saved pages."""

    def __init__(self, pdf: Path, *, jobs: int | None = None, executor: Executor | None = None,
                 stage: tuple[Path, Path, str, list[int]] | None = None):
        self.pdf, self.jobs, self.executor, self.stage = pdf, jobs, executor, stage
        self._pages: dict[int, PageContent] = {}
        self._tried: set[tuple[int, bool]] = set()

    def get(self, numbers: Iterable[int], words: bool = False) -> dict[int, PageContent]:
        wanted = list(dict.fromkeys(numbers))
        missing = [n for n in wanted if (n, words) not in self._tried
                   and (n not in self._pages or (words and self._pages[n].words is None))]
        if missing:
            self._pages.update(self._load_or_read(missing, words))
            self._tried.update((n, words) for n in missing)
        return {n: self._pages[n] for n in wanted if n in self._pages}

    def seed(self, contents: dict[int, PageContent]) -> None:
        """Keep pages parsed elsewhere (the table finder's parse of a page), so `get` does not
        parse them again. A page seeded without words is read again if words are asked for."""
        for n, content in contents.items():
            self._pages.setdefault(n, content)

    def _load_or_read(self, numbers: list[int], words: bool) -> dict[int, PageContent]:
        if self.stage is None:
            return dict(read_contents(self.pdf, numbers, self.jobs, self.executor, words))
        from reflow import stagecache
        root, source, runner, done = self.stage
        kind = "pages-words" if words else "pages"
        parts = (runner, tuple(done), tuple(numbers), words)
        if (hit := stagecache.load(root, kind, CACHE_ENTRIES, source, *parts)) is not None:
            return hit
        found = dict(read_contents(self.pdf, numbers, self.jobs, self.executor, words))
        stagecache.save(root, kind, CACHE_ENTRIES, source, found, *parts)
        return found


def reader_for(run) -> PageReader:
    """The conversion's one PageReader (kept in `run.cache`), so the tag tree and the links
    share the pages they both need."""
    if "pages" not in run.cache:
        options = run.options
        stage = ((options.stage_cache, run.pdf, run.ocr.runner, run.ocr.done)
                 if options.stage_cache is not None else None)
        run.cache["pages"] = PageReader(run.working, jobs=run.workers.jobs,
                                        executor=run.workers.pool, stage=stage)
    return run.cache["pages"]
