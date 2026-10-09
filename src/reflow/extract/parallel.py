"""Page-level parallel extraction: text, drawings and ruled tables on chunks of pages.

Extraction and table finding read each page on its own (no state crosses pages: the font
cache is built per page, table finding only needs the page's own drawings), so a document
can be cut into runs of pages and each run handled by a worker process. pdfium objects can't
be pickled and pdfium isn't thread-safe, so a worker opens the PDF itself and returns plain
dataclasses. The parent concatenates the chunks in page order; every cross-page step stays
serial in the parent.

Workers are started with "spawn": pdfium keeps process-wide state (library init, font
caches) that is not safe to inherit across fork.
"""

from __future__ import annotations

import multiprocessing
from collections.abc import Callable
from concurrent.futures import Executor, ProcessPoolExecutor
from pathlib import Path

from reflow.extract import PageContent, extract_pages
from reflow.extract.forms import read_widgets
from reflow.extract.tables import TableData, candidate_pages, find_tables

CHUNK_PAGES = 20  # pages per task: big enough to amortize opening the PDF, small enough to balance


def chunk_ranges(page_count: int, size: int = CHUNK_PAGES) -> list[tuple[int, int]]:
    """1-based inclusive (first, last) runs covering 1..page_count in order."""
    return [(first, min(first + size - 1, page_count)) for first in range(1, page_count + 1, size)]


def extract_chunk(path: Path, first: int, last: int
                  ) -> tuple[list[PageContent], dict[int, list[TableData]]]:
    """Extract pages first..last and find the ruled tables on those that have rules."""
    pages = list(extract_pages(path, first, last))
    # Form widgets are read in a pass of their own, so a document with no form is untouched.
    widgets = read_widgets(path, first, last)
    for p in pages:
        p.widgets = widgets.get(p.number, [])
    candidates = candidate_pages({p.number: p.drawings for p in pages})
    # find_tables opens the whole PDF in pdfplumber: skip that for a run with no ruled pages.
    return pages, (find_tables(path, candidates) if candidates else {})


def make_pool(jobs: int) -> ProcessPoolExecutor:
    return ProcessPoolExecutor(max_workers=jobs, mp_context=multiprocessing.get_context("spawn"))


def extract_document(path: Path, page_count: int, *, jobs: int = 1,
                     chunk_pages: int = CHUNK_PAGES,
                     executor: Executor | None = None,
                     on_pages: Callable[[int], None] | None = None
                     ) -> tuple[list[PageContent], dict[int, list[TableData]]]:
    """All pages' content and ruled tables, in page order.

    jobs == 1, or a document of a single chunk (with no executor), is the serial path: one run
    over the whole document, in this process. Otherwise chunks go to `executor`, or to a pool
    made here for the call (no larger than the number of chunks).
    `on_pages(n)` is called with the page count of each chunk as it is collected."""
    ranges = chunk_ranges(page_count, chunk_pages)
    if executor is None and (jobs <= 1 or len(ranges) <= 1):
        pages, tables = extract_chunk(path, 1, page_count)
        if on_pages:
            on_pages(len(pages))
        return pages, tables

    own = executor is None
    pool = executor or make_pool(min(jobs, len(ranges)))
    futures = []
    try:
        futures = [pool.submit(extract_chunk, path, a, b) for a, b in ranges]
        pages: list[PageContent] = []
        tables: dict[int, list[TableData]] = {}
        for future in futures:  # in submission order, so pages come back in page order
            chunk_pages, chunk_tables = future.result()
            pages.extend(chunk_pages)
            tables.update(chunk_tables)
            if on_pages:
                on_pages(len(chunk_pages))
        return pages, tables
    except BaseException:
        for f in futures:
            f.cancel()
        raise
    finally:
        if own:
            pool.shutdown(wait=True, cancel_futures=True)
