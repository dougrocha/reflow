"""Retrievable passages of a Document, for "Ask this document".

One owner of the answer to "what is a passage": a block the reader could be pointed at (a
paragraph, note, caption, list item, or a group of table rows), with its page, its box and the
headings it sits under. The web server reads passages.jsonl and retrieves from it; it does not
look at document.json or at the HTML.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from reflow.model import BBox, Document, Node

PASSAGES_JSONL = "passages.jsonl"
PASSAGES_SCHEMA = 1
TABLE_GROUP_CHARS = 900
TRAIL_CHARS = 160
LEAD_CHARS = 200

type PassageKind = Literal["p", "li", "cap", "tbl", "fig"]


@dataclass(frozen=True)
class Passage:
    id: str
    """Node id (the transcript's data-node); a table row group adds "#r<k>"."""
    page: int
    bbox: BBox
    kind: PassageKind
    text: str
    """The full text, the only quotable field."""
    trail: str
    """Enclosing headings joined by " > ", innermost last, at most TRAIL_CHARS."""
    lead: str
    """Lead-in sentence or table caption, at most LEAD_CHARS, "" if none."""

    def to_line(self) -> str:
        """One JSON line, keys id n b k t h c in that order, ensure_ascii=False, no spaces."""
        raise NotImplementedError


def passages(doc: Document) -> Iterator[Passage]:
    """Every passage in reading order (doc.flow()): P/NOTE/CAPTION/LI (nested lists included),
    TABLE row groups (the TABLE's bbox and id), and FIGURE alt text that is not AI-drafted, with
    the heading trail from enclosing SECTION nodes. Skips artifacts, headings, form controls, nodes
    without a page or bbox, and text with no letter or digit. Pure and deterministic."""
    raise NotImplementedError


def table_groups(table: Node) -> Iterator[tuple[int, str]]:
    """(k, text) per row group of a TABLE node. Leading TH-only rows (render.html._table's rule)
    repeat at the top of every group. Cells joined by " | ", rows by "\\n", up to
    TABLE_GROUP_CHARS per group; a single longer row is its own group, never cut."""
    raise NotImplementedError


def write_passages(doc: Document, out_dir: Path, version: str) -> int:
    """Write out_dir/PASSAGES_JSONL: the header {"schema", "v": version, "pages": [[w, h], ...]},
    then one line per passage. `version` is the manifest's "v". Returns the passage count."""
    raise NotImplementedError
