"""Per-page layout sidecars (phase-next U12; #48, #63).

document.json is up to 109 MB (budget-appendix) and web/src/lib/docs-data.ts holds every
parsed one for the life of the server. The inspector and "Show on page" only ever need one
page. So the conversion writes `layout/0001.json` per page, a few KB each, and the web
reads those; document.json stays as the complete model but is no longer published (it is
an INTERNAL output name in reflow.output).

Sidecar shape (one file per page; keys short, like the manifest):

    {"n": 12, "w": 612, "h": 792,
     "nodes": [{"id", "role", "bbox", "source", "confidence", "text"(≤200 chars),
                "attrs": {only the keys the inspector shows: why, method, rows, columns,
                          header_rows, needs, warn, alt, label, marker, level},
                "facts": [...]}],                       # every node with a bbox on the page
     "sections": [{"id": <section heading id>, "level": 2, "bbox": [...]}],  # U21
     "review": [item ids on the page]}

The trace (`trace/NNNN.json`) stays separate: it is the heuristic engine's own record and
is written only by that engine; the sidecar is engine-neutral.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from reflow.model import Document

SIDECAR_DIR = "layout"
TEXT_LIMIT = 200
INSPECTOR_ATTRS = ("why", "method", "rows", "columns", "header_rows", "needs", "warn",
                   "alt", "label", "marker", "level", "scope")


def sidecar_name(page: int) -> str:
    return f"{SIDECAR_DIR}/{page:04d}.json"


def page_sidecar(doc: Document, page: int) -> dict[str, Any]:
    """The sidecar for one page (see the module docstring)."""
    raise NotImplementedError("phase-next U12: sidecars.page_sidecar")


def write_page_layouts(doc: Document, out_dir: Path) -> int:
    """Write every page's sidecar under out_dir/layout/. Returns the count written."""
    raise NotImplementedError("phase-next U12: sidecars.write_page_layouts")
