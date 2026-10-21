"""Read the pages the tag tree and the links need, on the pool, while layout is still running.

`shared_tags` (the tag tree) and `LinkWitness.open` (the links) both ask the conversion's
PageReader for pdfplumber's reading of the pages they touch, and the reader parses what it
has not parsed yet on the pool. That wait sits in the middle of the evidence pass, with the
pool idle for everything else. Nothing in layout changes what those pages hold, so a thread
asks the reader for them as soon as the page planning has been handed to the pool: the pool
parses them behind the planning, and the evidence pass finds them read.

The reader is not thread-safe: while the thread runs it is the only caller, and `finish`
(before the evidence pass) joins it.
"""

from __future__ import annotations

import threading

import pikepdf
from pikepdf import Name

from reflow.extract.pagecontent import reader_for
from reflow.extract.tags import MAX_TAG_PAGES
from reflow.run import Run

KEY = "prefetch"


def _link_pages(pdf) -> list[int]:
    """The pages with a link annotation (read_links keeps the usable ones; a few extra here
    cost one page's words)."""
    with pikepdf.open(pdf) as doc:
        return [number for number, page in enumerate(doc.pages, start=1)
                if any(isinstance(a, pikepdf.Dictionary) and a.get(Name.Subtype) == Name.Link
                       for a in page.obj.get(Name.Annots, []))]


def _tagged(pdf) -> bool:
    with pikepdf.open(pdf) as doc:
        root = doc.Root.get("/StructTreeRoot")
        return root is not None and root.get("/K") is not None


class _Thread(threading.Thread):
    def __init__(self, run: Run, links: list[int], tagged: bool) -> None:
        super().__init__(name="reflow-prefetch", daemon=True)
        self.run_, self.links, self.tagged = run, links, tagged
        self.error: BaseException | None = None

    def run(self) -> None:
        try:
            reader = reader_for(self.run_)
            if self.links:
                reader.get(self.links, words=True)   # the order evidence.witness asks in
            if self.tagged:
                reader.get(range(1, len(self.run_.doc.pages) + 1))
        except BaseException as error:  # noqa: BLE001 - handed to finish
            self.error = error


def start(run: Run) -> None:
    """Begin reading, if the run has a pool and the document has a tag tree or links."""
    if run.workers.pool is None or KEY in run.cache:
        return
    try:
        links = _link_pages(run.working)
        tagged = len(run.doc.pages) <= MAX_TAG_PAGES and _tagged(run.working)
    except pikepdf.PdfError:
        return
    if links or tagged:
        thread = run.cache[KEY] = _Thread(run, links, tagged)
        thread.start()


def finish(run: Run) -> None:
    """Wait for the read to end; a failure in it is raised here, as the read itself would."""
    thread = run.cache.pop(KEY, None)
    if thread is not None:
        thread.join()
        if thread.error is not None:
            raise thread.error


def abandon(run: Run) -> None:
    """Wait for the read to end after a failure elsewhere, so nothing is left running."""
    thread = run.cache.pop(KEY, None)
    if thread is not None:
        thread.join()
