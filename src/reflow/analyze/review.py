"""The review queue, read from the ledger (phase-next U3). Replaces render.html.review_items.

An item is produced for:
  * every node whose ledger holds a fact with a severity (CODES[code].severity);
  * every node whose score is below its role's threshold (confidence.Score.below);
  * every page fact with a severity (role "page", id "page:N", bbox None);
  * every document fact with a severity (role "doc", the root's id).

The item shape is review.json's, kept compatible with web/src/lib/review.ts, plus `label`
and `reasons` so the web no longer maps codes to labels itself:

    {"id", "severity", "role", "page", "confidence", "source",
     "needs": <error code or None>, "warn": <warning code or None>,   # compatibility
     "label": CODES[code].label, "reasons": [labels...], "text", "bbox", "pageSize",
     "alt", "description"}                                             # figures only

`needs`/`warn` stay for one phase so the existing web and tests keep working; the web
switches to `label` in U31 and the two fields go in the phase after.
"""

from __future__ import annotations

from typing import Any

from reflow.model import Document, Fact, Node

ReviewItem = dict[str, Any]


def items(doc: Document) -> list[ReviewItem]:
    """Every review item of the document, in document order: document items first, then
    pages and nodes in page order. Requires confidence.apply to have run (every node has a
    "prior" fact); raises RuntimeError otherwise, so the two can't drift apart."""
    # TODO(U3): doc facts → items; for page in doc.pages: page facts → items; for node in
    # doc.root.walk(): skip ARTIFACT; severities = [CODES[f.code] for f in node.facts];
    # worst = error > warning; include when worst or score(...).below(node.role).
    raise NotImplementedError("phase-next U3: review.items")


def item_for(node: Node, page_size: list[float] | None, worst: Fact | None,
             reasons: list[str]) -> ReviewItem:
    """One node's item (see the module docstring for the shape)."""
    raise NotImplementedError("phase-next U3: review.item_for")


def summary(review: list[ReviewItem]) -> dict[str, int]:
    """{"errors": n, "warnings": n, "pages": distinct pages with an item} for the CLI and
    the conversion summary."""
    raise NotImplementedError("phase-next U3: review.summary")
