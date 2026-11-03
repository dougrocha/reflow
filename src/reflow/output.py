"""Publishing a conversion: the one writer of the files the renderer derives from the model,
and the staging folder that is swapped in for the output (the names are reflow.names).

A conversion never writes into the output directory itself. A failed run leaves the previous
output as it was, and a successful one replaces it whole, so no page image, figure or chunk
of an earlier document stays reachable beside the new one."""

from __future__ import annotations

import hashlib
import json
import shutil
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from reflow.names import (
    ASSETS_DIR,
    CARRIED,
    CHUNKS_DIR,
    DECISIONS_LEDGER,
    FIGURES_DIR,
    INDEX_HTML,
    MANIFEST_JSON,
    ORIGINAL_PDF,
    OUTPUT_NAMES,
    PAGES_DIR,
    TOC_JSON,
)
from reflow.run import PAGES_CARRIED
from reflow.render.pages import render_pages, widths_for
from reflow.render.passages import write_passages
from reflow.render.sidecars import write_page_layouts
from reflow.render.site import render_html

if TYPE_CHECKING:
    from reflow.pipeline import Model
    from reflow.run import Run

def check_replaceable(out_dir: Path) -> None:
    """Raise ValueError if `out_dir` holds anything a conversion didn't write. Publishing
    replaces the whole directory, so a folder of someone's own files must not be the output."""
    if not out_dir.exists():
        return
    if not out_dir.is_dir():
        raise ValueError(f"output {out_dir} is not a directory")
    foreign = sorted(p.name for p in out_dir.iterdir() if p.name not in OUTPUT_NAMES)
    if foreign:
        shown = ", ".join(foreign[:5]) + (", ..." if len(foreign) > 5 else "")
        raise ValueError(f"output {out_dir} holds files a conversion didn't write ({shown}); "
                         "choose an empty or new directory")


@contextmanager
def staged(out_dir: Path) -> Iterator[Path]:
    """Yield an empty folder beside `out_dir` to write the conversion into. On a clean exit it
    replaces `out_dir`; on an exception it is deleted and `out_dir` is left as it was. The
    folder's name is unique, so several conversions can run at once."""
    out_dir.parent.mkdir(parents=True, exist_ok=True)
    stage = out_dir.with_name(f".{out_dir.name}.tmp-{uuid.uuid4().hex[:12]}")
    stage.mkdir()
    try:
        for name in CARRIED:
            if (out_dir / name).is_file():
                shutil.copyfile(out_dir / name, stage / name)
        yield stage
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        raise
    _swap(stage, out_dir)


def _swap(stage: Path, out_dir: Path) -> None:
    """Put `stage` in place of `out_dir`. A rename can't replace a non-empty directory, so the
    old output moves aside first and comes back if the new one can't be moved in."""
    if not out_dir.exists():
        stage.rename(out_dir)
        return
    old = out_dir.with_name(f"{stage.name}.old")
    out_dir.rename(old)
    try:
        stage.rename(out_dir)
    except BaseException:
        old.rename(out_dir)
        shutil.rmtree(stage, ignore_errors=True)
        raise
    shutil.rmtree(old, ignore_errors=True)


@dataclass(frozen=True)
class SiteStats:
    """What the renderer measured: the chunk count, the contents length and the two sizes
    the first-load budget watches."""
    chunks: int
    headings: int
    index_bytes: int
    largest_chunk_bytes: int


def page_widths(run: Run, page_count: int) -> tuple[int, ...]:
    """The page image widths this run writes: options.page_widths, less the large ones for a
    document past options.srcset_max_pages."""
    return widths_for(run.options.page_widths, page_count, run.options.srcset_max_pages)


def start_page_images(run: Run) -> None:
    """Start the page images on the run's pool, if it has one; `publish` collects them. They
    need only the working PDF, so the pool renders them while the parent does its serial passes."""
    if not run.options.page_images or run.workers.pool is None or run.cache.get(PAGES_CARRIED):
        return
    from reflow.render.pages import start_page_images as start
    widths = page_widths(run, len(run.doc.pages))
    run.cache["page_images"] = start(
        run.working, run.stage / PAGES_DIR, len(run.doc.pages), run.workers.pool,
        width=widths[0], extra_widths=widths[1:], workers=run.workers.jobs)


def publish(run: Run, model: Model) -> SiteStats:
    """Write every file the renderer derives from the finished `model` into run.stage, in one
    place (the model's own files, names.MODEL_NAMES, are already there: pipeline.Model.write):
      1. page images when options.page_images (on the run's workers); none are rendered when
         saved.Reuse.restore carried the previous output's, which a render could not change
      2. LAYOUT_DIR/NNNN.json, the per-page sidecars, and DECISIONS_LEDGER when the model has one
      3. the site: index.html, chunks/, toc.json, manifest.json, assets/, with the version
         (manifest.json["v"], see `stamp_version`) stamped in once it is all written
      4. PASSAGES_JSONL, whose header carries the same version
    The swap into out_dir stays in `staged`."""
    doc, stage = model.doc, run.stage
    with run.step("publish"):
        widths = page_widths(run, len(doc.pages))
        if run.options.page_images and not run.cache.get(PAGES_CARRIED):
            done = 0

            def page_done(k: int) -> None:
                nonlocal done
                done += k
                run.progress("Rendering page images", done, len(doc.pages))

            started = run.cache.pop("page_images", None)
            if started is not None:   # begun by start_page_images, on the pool
                started.finish(page_done)
            else:   # no pool (jobs=1) renders in this process, as the CLI's --jobs help promises
                render_pages(run.working, stage / PAGES_DIR, len(doc.pages), width=widths[0],
                             extra_widths=widths[1:], on_done=page_done,
                             executor=run.workers.pool, workers=run.workers.jobs)
        write_page_layouts(doc, stage)
        if (ledger := (doc.meta.get("decisions") or {}).get("ledger")) is not None:
            (stage / DECISIONS_LEDGER).write_text(
                json.dumps(ledger, ensure_ascii=False, indent=1), encoding="utf-8")
        run.progress("Writing HTML", 0, None)
        site = render_html(doc, doc.root.attrs["title"], stage, figures=model.figures,
                           labels={p.number: p.label for p in doc.pages},
                           has_page_images=run.options.page_images,
                           page_widths=widths,
                           original_pdf=ORIGINAL_PDF, version=VERSION_SLOT)
        digest = stamp_version(stage, model.body)
        write_passages(doc, stage, digest)
    return SiteStats(**site)


# What the renderer writes in place of the version, before the version is known. It is not
# hex, so it is never a digest, and it has the digest's length, so the sizes render_html
# measures are those of the stamped files.
VERSION_SLOT = "reflow-vslot"
# The files that carry the version, and the ones served immutable at a versioned URL
# (web/next.config.ts): together, everything the version must change with.
VERSIONED = (INDEX_HTML, MANIFEST_JSON, TOC_JSON)
IMMUTABLE_DIRS = (ASSETS_DIR, CHUNKS_DIR, FIGURES_DIR, PAGES_DIR)


def stamp_version(stage: Path, body: str) -> str:
    """Digest the document JSON `body` and the published site in `stage` (the files in
    VERSIONED and IMMUTABLE_DIRS, as rendered with VERSION_SLOT), then write the digest over
    every VERSION_SLOT. Returns the digest (sha256, first 12 hex digits).

    The viewer appends it to every page, figure, chunk and asset URL, which are cached for a
    year. A change to the renderer, the stylesheet or an image changes it, so a warm browser
    fetches the new files; a rebuild that writes the same bytes keeps it, and the cache."""
    files = [stage / name for name in VERSIONED if (stage / name).is_file()]
    for name in IMMUTABLE_DIRS:
        if (stage / name).is_dir():
            files.extend(p for p in (stage / name).rglob("*") if p.is_file())
    files.sort(key=lambda p: p.relative_to(stage).as_posix())
    h = hashlib.sha256(body.encode("utf-8"))
    slot = VERSION_SLOT.encode()
    stamped = []
    for path in files:
        data = path.read_bytes()
        rel = path.relative_to(stage).as_posix().encode()
        h.update(b"\0%s\0%d\0" % (rel, len(data)))
        h.update(data)
        if slot in data:
            stamped.append((path, data))
    digest = h.hexdigest()[:12]
    for path, data in stamped:
        path.write_bytes(data.replace(slot, digest.encode()))
    return digest
