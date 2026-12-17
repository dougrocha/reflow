"""pdfium's process-wide font state, and keeping it out of what a page's text measures.

A font that is not embedded and has no stock name is drawn by pdfium with one of two generic
multiple-master faces (a serif and a sans) that every document of the process shares. Rendering
a page sets that face's design coordinates (weight and width) for each glyph it draws and leaves
them at the last glyph's. A glyph's advance is read from the face with whatever coordinates it
has at that moment, once per character code, when a page's content is parsed (`doc[i]`), and kept
for as long as the document is open. So the advance, and with it the right edge of every box the
text layer gives, depends on whether this process had rendered a page before the font's character
was first met: 716, 713, 717 or 715 thousandths of an em for the same "A", by the pages rendered
before. It showed as boxes that moved by up to a point from one `--jobs 3` run to the next, since
which worker takes which chunk, and what it has rendered since it started, is a race.

Two steps make it the same everywhere (extract_pages takes both):

 * `fresh_start` starts pdfium over, which gives the face the coordinates a new process has. It
   is done only when nothing can be using the library: no pypdfium2 object is open and this is
   the only thread. Anywhere else the state is left as it is.
 * `read_fonts` parses every page of the run once before any is read or rendered. The advances
   it loads stay with the open document, so a render of page 5 cannot change what page 6 reads.

A run on a fresh process then gives the advances it always gave, the ones of a fresh process,
with no render before them: output that did not depend on the state is the same as before."""

from __future__ import annotations

import gc
import logging
import threading
from collections.abc import Iterable
from contextlib import AbstractContextManager, nullcontext

import pypdfium2 as pdfium  # type: ignore[import-untyped]

log = logging.getLogger(__name__)


def fresh_start(lock: AbstractContextManager | None = None) -> bool:
    """Start pdfium over so its fonts are as in a new process; whether it did.

    Not done (and nothing is changed) while any pypdfium2 object is open, or when other threads
    may be using the library: the library would be closed under them. `lock` is what every
    thread of the process holds around its pdfium calls (run.PDFIUM_LOCK); holding it here,
    with no object open, leaves nobody in the library. Without one, a lone thread is the only
    case that is safe, as in a pool worker. Call it before opening the document, with nothing
    of the caller's open."""
    if lock is None and threading.active_count() > 1:
        return False
    with lock if lock is not None else nullcontext():
        try:
            import pypdfium2._library_scope as scope  # type: ignore[import-untyped]
            import pypdfium2.internal as internal  # type: ignore[import-untyped]
            if any(refs for refs in internal.ObjectTracker.values()):
                gc.collect()   # an object nobody holds still counts until its finalizer has run
                if any(refs for refs in internal.ObjectTracker.values()):
                    return False
            scope.destroy_lib()
            scope.init_lib()
        except Exception:  # noqa: BLE001 - another pypdfium2 may lack this: no start-over, the output of before
            log.debug("pdfium could not be started over", exc_info=True)
            return False
    return True


def read_fonts(doc: pdfium.PdfDocument, indexes: Iterable[int]) -> None:
    """Parse the pages at these (0-based) indexes of `doc` and let them go. The fonts' advances
    are loaded by the parse and stay with the open document (see the module)."""
    for i in indexes:
        doc[i].close()
