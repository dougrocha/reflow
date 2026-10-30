"""Box arithmetic, defined once for every analysis and extraction module (#56).

Boxes are the model's BBox: PDF points, top-left origin, (x0, top, x1, bottom).
"""

from __future__ import annotations

from collections.abc import Iterable

from reflow.model import BBox


def area(b: BBox) -> float:
    """Width × height, 0 for an inverted box."""
    return max(b[2] - b[0], 0) * max(b[3] - b[1], 0)


def intersection(a: BBox, b: BBox) -> BBox:
    """The overlapping box (may be inverted when they don't meet; `area` of it is then 0)."""
    return (max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3]))


def overlap(a: BBox, b: BBox) -> float:
    """Area shared by the two boxes (`area(intersection(a, b))`, without the temporary box)."""
    return (max(min(a[2], b[2]) - max(a[0], b[0]), 0)
            * max(min(a[3], b[3]) - max(a[1], b[1]), 0))


def share(part: BBox, whole: BBox) -> float:
    """Share of `part`'s own area that lies inside `whole`, 0..1 (0 for an empty `part`)."""
    own = max(part[2] - part[0], 0) * max(part[3] - part[1], 0)
    if not own:
        return 0.0
    return overlap(part, whole) / own


def iou(a: BBox, b: BBox) -> float:
    """Intersection over union, 0..1."""
    shared = overlap(a, b)
    union_area = (max(a[2] - a[0], 0) * max(a[3] - a[1], 0)
                  + max(b[2] - b[0], 0) * max(b[3] - b[1], 0) - shared)
    if union_area <= 0:
        return 0.0
    return shared / union_area


def inside(inner: BBox, outer: BBox, slack: float = 2.0) -> bool:
    """Whether `inner` lies within `outer` grown by `slack` points on every side."""
    return (inner[0] >= outer[0] - slack and inner[1] >= outer[1] - slack
            and inner[2] <= outer[2] + slack and inner[3] <= outer[3] + slack)


def core(box: BBox) -> BBox:
    """The middle half of a line's box, by height: its glyphs without the font's ascent and
    descent, which can overhang the rules of a thin table row."""
    quarter = (box[3] - box[1]) / 4
    return (box[0], box[1] + quarter, box[2], box[3] - quarter)


def union(boxes: Iterable[BBox]) -> BBox | None:
    """The smallest box holding every box, or None for no boxes."""
    it = iter(boxes)
    first = next(it, None)
    if first is None:
        return None
    x0, top, x1, bottom = first[0], first[1], first[2], first[3]
    for b in it:
        if b[0] < x0: x0 = b[0]
        if b[1] < top: top = b[1]
        if b[2] > x1: x1 = b[2]
        if b[3] > bottom: bottom = b[3]
    return (x0, top, x1, bottom)


def horizontal_overlap(a: BBox, b: BBox) -> float:
    """Length of the x-range the boxes share, 0 when they are side by side."""
    return max(min(a[2], b[2]) - max(a[0], b[0]), 0.0)


def vertical_gap(a: BBox, b: BBox) -> float:
    """Distance between the boxes along y, 0 when they overlap vertically."""
    return max(a[1] - b[3], b[1] - a[3], 0.0)
