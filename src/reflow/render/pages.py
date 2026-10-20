"""Render page images ("view original") and figure crops as WebP, in parallel.

Encoding WebP costs ~10x more than rendering, so pages are spread over worker
processes. Each worker opens its own PdfDocument: pdfium isn't thread-safe.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from concurrent.futures import Executor, as_completed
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


def render_pages(pdf: Path, out_dir: Path, page_count: int, *, width: int = PAGE_WIDTH,
                 quality: int = QUALITY, extra_widths: tuple[int, ...] = (),
                 workers: int | None = None, on_done: Callable[[int], None] | None = None,
                 executor: Executor | None = None) -> None:
    """Write out_dir/0001.webp... for every page, plus 0001-<w>.webp for each of `extra_widths`
    (the srcset candidates). `on_done(n)` reports pages finished.
    With `executor` (a shared process pool) the batches go there instead of to a pool made here.
    Each page is rendered and encoded on its own, so the files don't depend on the batching."""
    out_dir.mkdir(parents=True, exist_ok=True)
    batches = [list(range(i, min(i + BATCH, page_count + 1)))
               for i in range(1, page_count + 1, BATCH)]
    workers = workers or min(os.cpu_count() or 1, len(batches)) or 1
    if executor is not None:
        futures = [executor.submit(_render_batch, str(pdf), b, str(out_dir), width, quality, extra_widths)
                   for b in batches]
        try:
            for f in as_completed(futures):
                done = f.result()
                if on_done:
                    on_done(len(done))
        except BaseException:
            for f in futures:
                f.cancel()
            raise
        return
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


def render_figures(pdf: Path, figures: list[tuple[int, BBox, str]], out_dir: Path,
                   quality: int = 80) -> dict[str, tuple[int, int]]:
    """Crop figures from their pages. `figures` is (page, bbox, filename); returns the
    pixel size of each file, for width/height attributes (no layout shift)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    sizes: dict[str, tuple[int, int]] = {}
    doc = pdfium.PdfDocument(pdf)
    try:
        by_page: dict[int, list[tuple[BBox, str]]] = {}
        for number, bbox, name in figures:
            by_page.setdefault(number, []).append((bbox, name))
        for number, items in by_page.items():
            page = doc[number - 1]
            try:
                image = page.render(scale=FIGURE_SCALE).to_pil()
            finally:
                page.close()
            for (x0, top, x1, bottom), name in items:
                box = tuple(max(0, round(v * FIGURE_SCALE)) for v in (x0, top, x1, bottom))
                crop = image.crop(box)
                crop.save(out_dir / name, "WEBP", quality=quality, method=4)
                sizes[name] = crop.size
    finally:
        doc.close()
    return sizes
