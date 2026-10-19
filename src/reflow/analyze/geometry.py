"""Box arithmetic, defined once (phase-next U1; closes the duplication named in #56).

Boxes are the model's BBox: PDF points, top-left origin, (x0, top, x1, bottom). Today the
same helpers live three times (`layout._area`, `tables._area`, `hybrid._area`; `_overlap`
twice; `_inside` and `_inside_box`). Those modules switch to these in the layout split (U40);
new code imports from here from the start.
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
    """Area shared by the two boxes."""
    return area(intersection(a, b))


def share(part: BBox, whole: BBox) -> float:
    """Share of `part`'s own area that lies inside `whole`, 0..1 (0 for an empty `part`)."""
    own = area(part)
    if not own:
        return 0.0
    return overlap(part, whole) / own


def iou(a: BBox, b: BBox) -> float:
    """Intersection over union, 0..1."""
    shared = overlap(a, b)
    union_area = area(a) + area(b) - shared
    if union_area <= 0:
        return 0.0
    return shared / union_area


def inside(inner: BBox, outer: BBox, slack: float = 2.0) -> bool:
    """Whether `inner` lies within `outer` grown by `slack` points on every side."""
    return (inner[0] >= outer[0] - slack and inner[1] >= outer[1] - slack
            and inner[2] <= outer[2] + slack and inner[3] <= outer[3] + slack)


def union(boxes: Iterable[BBox]) -> BBox | None:
    """The smallest box holding every box, or None for no boxes."""
    items = list(boxes)
    if not items:
        return None
    return (min(b[0] for b in items), min(b[1] for b in items),
            max(b[2] for b in items), max(b[3] for b in items))


def horizontal_overlap(a: BBox, b: BBox) -> float:
    """Length of the x-range the boxes share, 0 when they are side by side."""
    return max(min(a[2], b[2]) - max(a[0], b[0]), 0.0)


def vertical_gap(a: BBox, b: BBox) -> float:
    """Distance between the boxes along y, 0 when they overlap vertically."""
    return max(a[1] - b[3], b[1] - a[3], 0.0)
