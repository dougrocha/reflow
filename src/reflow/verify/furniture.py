"""Running furniture, decided from the source's text layer alone: the lines that repeat at the same
place on many pages (headers, footers, a form number in the corner) and the page numbers. A
candidate may drop them. Pure; reflow's own decisions are never read.

A line is furniture when
- it is a page number (a line of only a number, "Page 3", "3 of 10", "- 3 -") in the top or
  bottom 12% of its page; or
- it sits in that top or bottom band and the same words, digits aside, stand at the same height
  (within 2% of the page) on at least 3 pages (on every page of a document of 2 or 3 pages); or
- it sits anywhere else and the same words stand at the same height on at least 4 pages and at
  least 40% of them.
"""

from __future__ import annotations

import math
import re
from collections import defaultdict
from collections.abc import Sequence

from reflow.verify.model import SourcePage
from reflow.verify.text import has_alnum, normalize

BAND = 0.12            # the top and bottom share of a page that holds headers and footers
BUCKETS = 50           # heights are compared in 2% steps
_PAGE_NUMBER = re.compile(
    r"^(?:[-–—\s]*(?:page|pg\.?|p\.)?\s*#(?:\s*(?:of|/)\s*#)?[-–—\s]*)$")


_NUMBERING = re.compile(r"(?:\bpage\s*#(?:\s*(?:of|/)\s*#)?|(?<!\w)#\s*(?:of|/)\s*#(?!\w))")


def _key(text: str) -> str:
    """A line with its digits as `#` and its own page numbering ("Page 3", "3 of 10") removed, so
    "Page 2 Form W-9" and "Form W-9" are one running line."""
    key = re.sub(r"\d+", "#", normalize(text).casefold())
    stripped = " ".join(_NUMBERING.sub(" ", key).split())
    return stripped if stripped.replace("#", "").strip() else key


def in_band(page: SourcePage, top: float, bottom: float) -> bool:
    return top < BAND * page.height or bottom > (1 - BAND) * page.height


def detect(pages: Sequence[SourcePage]) -> set[tuple[int, int]]:
    """The (page number, line index) of every furniture line."""
    seen: dict[tuple[str, int], set[int]] = defaultdict(set)
    placed: list[tuple[int, int, str, int, bool]] = []
    text_pages = [p for p in pages if p.lines]
    for page in text_pages:
        for i, line in enumerate(page.lines):
            key = _key(line.text)
            if not has_alnum(key.replace("#", "")) and "#" not in key:
                continue
            bucket = int(line.box[1] / max(page.height, 1) * BUCKETS)
            seen[(key, bucket)].add(page.number)
            placed.append((page.number, i, key, bucket, in_band(page, line.box[1], line.box[3])))
    count = len(text_pages)
    band_min = 2 if count <= 3 else 3
    body_min = max(4, math.ceil(0.4 * count))
    found: set[tuple[int, int]] = set()
    for number, i, key, bucket, band in placed:
        if band and _PAGE_NUMBER.match(key):
            found.add((number, i))
            continue
        spread = len(seen[(key, bucket)] | seen.get((key, bucket - 1), set())
                     | seen.get((key, bucket + 1), set()))
        if (band and count >= 2 and spread >= band_min) or spread >= body_min:
            found.add((number, i))
    return found
