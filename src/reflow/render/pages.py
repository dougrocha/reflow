"""Render page images ("view original") and figure crops as WebP, in parallel.

Encoding WebP costs ~10x more than rendering, so pages are spread over worker
processes. Each worker opens its own PdfDocument: pdfium isn't thread-safe.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from concurrent.futures import Executor, Future, as_completed, wait
from contextlib import AbstractContextManager, nullcontext
from pathlib import Path

import pypdfium2 as pdfium

from reflow.extract.parallel import make_pool
from reflow.model import BBox

# Page images: 800 px wide (about 94 dpi on letter) at WebP quality 60. Benchmarked on 60
# sampled pages: 1000 px was ~112 KB/page; 800 px is ~80 KB (about -29%), with 8 pt text
# still legible at native size. Quality 50 saves little more and costs visible text.
PAGE_WIDTH = 800  # px
# srcset: the viewer's page card is up to 1024 css px wide. 1200 px covers 1x fully and is
# visibly sharper at 2x, for 2.25x the pixels of 800 px (4x for 1600 px) on a secondary surface.
# Measured on a 142-page IRS publication: 17.5 MB at 800 px, 49.8 MB with 1200 px added (2.8x
# the bytes). See docs/handoff/design/next/design.md.
# The first width of a list keeps the plain name NNNN.webp, so older viewers and links still work.
PAGE_WIDTHS = (PAGE_WIDTH, 1200)
# Past this many pages only the first width is written: a long document would cost the large
# images hundreds of MB. `reflow convert --srcset-max-pages` overrides it (0 = no limit).
LARGE_WIDTH_MAX_PAGES = 300
FIGURE_SCALE = 2.0  # px per point, so figures stay sharp when zoomed
QUALITY = 60
BATCH = 16  # pages per task


def page_filename(number: int, width: int | None = None) -> str:
    """NNNN.webp for the base width (None), NNNN-<width>.webp for a larger one."""
    return f"{number:04d}.webp" if width is None else f"{number:04d}-{width}.webp"


def widths_for(widths: tuple[int, ...], page_count: int,
               max_pages: int | None = LARGE_WIDTH_MAX_PAGES) -> tuple[int, ...]:
    """The widths to write for a document of `page_count` pages: all of them, or only the first
    (the base) when the document has more than `max_pages` pages. None or 0 means no limit."""
    return widths[:1] if max_pages and page_count > max_pages else tuple(widths)


def _render_batch(pdf: str, numbers: list[int], out_dir: str, width: int,
                  quality: int, extra_widths: tuple[int, ...] = ()) -> list[int]:
    doc = pdfium.PdfDocument(pdf)
    try:
        for n in numbers:
            page = doc[n - 1]
            try:
                for w in (width, *extra_widths):
                    image = page.render(scale=w / page.get_width()).to_pil()
                    name = page_filename(n, None if w == width else w)
                    image.save(Path(out_dir) / name, "WEBP", quality=quality, method=4)
            finally:
                page.close()
    finally:
        doc.close()
    return numbers


class PageImages:
    """Page images being rendered on a pool: started with `start_page_images`, collected with
    `finish`. A conversion starts them as soon as the working PDF is final and collects them in
    publish, so the pool works while the parent does its serial passes."""

    def __init__(self, futures: list[Future], total: int) -> None:
        self.futures, self.total = futures, total

    def finish(self, on_done: Callable[[int], None] | None = None) -> None:
        try:
            for future in as_completed(self.futures):
                done = future.result()
                if on_done:
                    on_done(len(done))
        except BaseException:
            self.cancel()
            raise

    def cancel(self) -> None:
        """Drop what has not started and wait for what has, so nothing writes after the caller
        removes the folder."""
        for future in self.futures:
            future.cancel()
        wait(self.futures)


def _batches(page_count: int, workers: int | None) -> list[list[int]]:
    """Runs of pages for the pool: BATCH at most, smaller so that every worker gets about four
    (a 142-page document in runs of 16 leaves 9 runs for 8 workers: two rounds)."""
    size = BATCH if not workers else max(1, min(BATCH, -(-page_count // (workers * 4))))
    return [list(range(i, min(i + size, page_count + 1))) for i in range(1, page_count + 1, size)]


def start_page_images(pdf: Path, out_dir: Path, page_count: int, executor: Executor, *,
                      width: int = PAGE_WIDTH, quality: int = QUALITY,
                      extra_widths: tuple[int, ...] = (), workers: int | None = None
                      ) -> PageImages:
    """Submit the page-image batches to `executor` and return at once."""
    out_dir.mkdir(parents=True, exist_ok=True)
    return PageImages([executor.submit(_render_batch, str(pdf), b, str(out_dir), width, quality,
                                       extra_widths)
                       for b in _batches(page_count, workers)], page_count)


def render_pages(pdf: Path, out_dir: Path, page_count: int, *, width: int = PAGE_WIDTH,
                 quality: int = QUALITY, extra_widths: tuple[int, ...] = (),
                 workers: int | None = None, on_done: Callable[[int], None] | None = None,
                 executor: Executor | None = None) -> None:
    """Write out_dir/0001.webp... for every page, plus 0001-<w>.webp for each of `extra_widths`
    (the srcset candidates). `on_done(n)` reports pages finished.
    With `executor` (a shared process pool) the batches go there instead of to a pool made here.
    Each page is rendered and encoded on its own, so the files don't depend on the batching."""
    out_dir.mkdir(parents=True, exist_ok=True)
    if executor is not None:
        start_page_images(pdf, out_dir, page_count, executor, width=width, quality=quality,
                          extra_widths=extra_widths, workers=workers).finish(on_done)
        return
    batches = _batches(page_count, None)
    workers = workers or min(os.cpu_count() or 1, len(batches)) or 1
    if workers == 1:
        for b in batches:
            _render_batch(str(pdf), b, str(out_dir), width, quality, extra_widths)
            if on_done:
                on_done(len(b))
        return
    with make_pool(workers) as pool:
        futures = [pool.submit(_render_batch, str(pdf), b, str(out_dir), width, quality, extra_widths)
                   for b in batches]
        for f in as_completed(futures):
            done = f.result()
            if on_done:
                on_done(len(done))


def _crop_figures(pdf: str, by_page: dict[int, list[tuple[BBox, str]]], out_dir: str,
                  quality: int) -> dict[str, tuple[int, int]]:
    """Render the pages in `by_page` and crop each page's figures to out_dir (one worker's batch)."""
    sizes: dict[str, tuple[int, int]] = {}
    doc = pdfium.PdfDocument(pdf)
    try:
        for number, items in by_page.items():
            page = doc[number - 1]
            try:
                image = page.render(scale=FIGURE_SCALE).to_pil()
            finally:
                page.close()
            for (x0, top, x1, bottom), name in items:
                box = tuple(max(0, round(v * FIGURE_SCALE)) for v in (x0, top, x1, bottom))
                crop = image.crop(box)
                crop.save(Path(out_dir) / name, "WEBP", quality=quality, method=4)
                sizes[name] = crop.size
    finally:
        doc.close()
    return sizes


def render_figures(pdf: Path, figures: list[tuple[int, BBox, str]], out_dir: Path,
                   quality: int = 80, *, executor: Executor | None = None, jobs: int = 1,
                   lock: AbstractContextManager | None = None) -> dict[str, tuple[int, int]]:
    """Crop figures from their pages. `figures` is (page, bbox, filename); returns the
    pixel size of each file, for width/height attributes (no layout shift). With an `executor`
    the pages are cut into runs that go to it; each file is cropped from its own page, so the
    files do not depend on the batching. Cropping in this process holds `lock` (pdfium's)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    by_page: dict[int, list[tuple[BBox, str]]] = {}
    for number, bbox, name in figures:
        by_page.setdefault(number, []).append((bbox, name))
    if executor is None or jobs <= 1 or len(by_page) < 2:
        with lock or nullcontext():
            return _crop_figures(str(pdf), by_page, str(out_dir), quality)
    numbers = list(by_page)
    size = max(1, -(-len(numbers) // (jobs * 2)))
    futures = [executor.submit(_crop_figures, str(pdf),
                               {n: by_page[n] for n in numbers[i:i + size]}, str(out_dir), quality)
               for i in range(0, len(numbers), size)]
    sizes: dict[str, tuple[int, int]] = {}
    try:
        for future in futures:
            sizes.update(future.result())
    except BaseException:
        for f in futures:
            f.cancel()
        raise
    return sizes
